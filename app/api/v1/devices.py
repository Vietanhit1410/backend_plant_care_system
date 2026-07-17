import logging

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Request
from pydantic import BaseModel, Field
from sqlalchemy import desc
from sqlalchemy.orm import Session
from datetime import datetime, timedelta
from typing import List

from app.core.database import get_db, SessionLocal
from app.api.deps import get_current_user, get_current_active_device
from app.models import LogsPlant
from app.models.device import Device
from app.models.user import User
from app.models.enums import DeviceStatus, LogPlantStatus
from app.schemas.device import DeviceUpdate, DeviceResponse
from app.infrastructure.mqtt_client import mqtt_manager

from app.models.device_knowledge import DeviceKnowledge
from utils.package_loader import PackageLoader
from app.services.smart_engine.environmental import evaluate_environment
from app.services.smart_engine.planner import calc_water_ml
from app.services.weather_service import weather_service
import asyncio
from fastapi.responses import StreamingResponse
import httpx
router = APIRouter()
logger = logging.getLogger(__name__)

@router.get("/", response_model=List[DeviceResponse])
def get_my_devices(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Lấy danh sách thiết bị của người dùng"""
    return db.query(Device).filter(Device.id_user == current_user.id_user).all()


async def wifi_setup_watchdog(id_device: str, id_user: int, timeout: int = 300):
    import asyncio
    from app.core.logger_config import setup_logger
    from app.core.ws_manager import manager
    logger = setup_logger(__name__)

    logger.info(f"⏰ Kích hoạt Watchdog đếm ngược {timeout}s chờ Setup WiFi cho {id_device}...")
    await asyncio.sleep(timeout)

    db = SessionLocal()
    try:
        device = db.query(Device).filter(Device.id_device == id_device).first()
        # Nếu sau 5 phút mà thiết bị vẫn nằm kẹt ở trạng thái WAITING_WIFI
        if device and device.status == DeviceStatus.WAITING_WIFI:
            logger.warning(f"⏰ Hết 5 phút! Thiết bị {id_device} cấu hình WiFi thất bại. Hủy liên kết.")
            device.status = DeviceStatus.FACTORY
            device.id_user = None
            device.claim_expires_at = None
            db.commit()

            # Gửi lệnh reset xuống mạch phòng hờ
            from app.infrastructure.mqtt_client import mqtt_manager
            mqtt_manager.publish(f"iot/device/{id_device}/command", {"action": "reset_factory"})

            # Bắn WebSocket để đá văng màn hình chờ WiFi của người dùng về trạng thái NO_DEVICE
            await manager.send_personal_message({
                "type": "INITIAL_SYNC",  # Mượn event này để ép Frontend gọi lại Dashboard
                "message": "Hết thời gian 5 phút. Vui lòng thực hiện lại quy trình ghép nối."
            }, id_user)
    finally:
        db.close()


# SỬA HÀM CŨ: Thêm chữ 'async' và kích hoạt Watchdog
@router.post("/claim")
async def claim_device(id_device: str, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Bước 1: User nhập ID thiết bị để kết nối (Timeout 5 phút)"""
    device = db.query(Device).filter(Device.id_device == id_device.strip()).first()

    if not device:
        raise HTTPException(status_code=404, detail="ID thiết bị không hợp lệ.")

    now = datetime.now()

    # 1. KIỂM TRA QUYỀN SỞ HỮU & CƯỚP QUYỀN (TAKOVEOVER)
    if device.id_user:
        if device.id_user != current_user.id_user:
            is_abandoned = (device.status == DeviceStatus.WAITING_WIFI and
                            device.claim_expires_at and
                            now > device.claim_expires_at)
            if not is_abandoned:
                raise HTTPException(status_code=400,
                                    detail="Thiết bị này đã có chủ hoặc đang được người khác cấu hình.")

    # 2. CẤP QUYỀN VÀ BẬT ĐỒNG HỒ ĐẾM NGƯỢC
    device.id_user = current_user.id_user
    device.status = DeviceStatus.WAITING_WIFI
    device.claim_expires_at = now + timedelta(minutes=5)

    current_user.current_device_id = device.id_device
    db.commit()

    # 3. KÍCH HOẠT ĐỒNG HỒ CÁT CHẠY NGẦM BẢO VỆ 5 PHÚT
    import asyncio
    asyncio.create_task(wifi_setup_watchdog(device.id_device, current_user.id_user, 300))

    return {
        "status": "waiting_wifi",
        "ap_name": f"ONION_SETUP_{id_device[-4:]}",
        "expires_in": "5 phút",
        "message": "Vui lòng kết nối điện thoại vào WiFi của mạch để cấu hình mạng."
    }


@router.patch("/{id_device}/complete-setup")
def complete_setup(id_device: str, obj_in: DeviceUpdate, db: Session = Depends(get_db),
                   current_user: User = Depends(get_current_user)):
    """Bước 3: Hoàn tất điền thông số (Gói cây, ngoài trời, v.v.)"""
    device = db.query(Device).filter(Device.id_device == id_device, Device.id_user == current_user.id_user).first()
    if not device:
        raise HTTPException(status_code=404, detail="Không tìm thấy thiết bị")

    device.name_user_device = obj_in.name_user_device
    device.id_package = obj_in.id_package
    device.cycle_setting_time = obj_in.cycle_setting_time
    device.is_outside = obj_in.is_outside
    device.status = DeviceStatus.ACTIVE

    # Tự động set đây là thiết bị đang sử dụng chính của User
    current_user.current_device_id = device.id_device
    mqtt_manager.publish(f"iot/device/{id_device}/command", {
        "action": "set_cycle",
        "value": obj_in.cycle_setting_time
    })
    db.commit()
    return {"status": "success", "message": "Cấu hình thành công. Thiết bị đã sẵn sàng hoạt động!"}


@router.post("/set-active-device/{id_device}")
def set_active_device(id_device: str, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Chuyển đổi thiết bị đang xem trên màn hình chính"""
    device = db.query(Device).filter(Device.id_device == id_device, Device.id_user == current_user.id_user).first()
    if not device:
        raise HTTPException(status_code=403, detail="Bạn không sở hữu thiết bị này")

    current_user.current_device_id = id_device
    db.commit()

    setup_required = device.status == DeviceStatus.WAITING_CONFIG
    return {
        "status": "success",
        "active_device": id_device,
        "setup_required": setup_required,
        "message": "Cần hoàn tất cấu hình" if setup_required else "Đã chọn thiết bị mặc định"
    }


@router.post("/refresh-data")
async def manual_refresh(db: Session = Depends(get_db), active_device: Device = Depends(get_current_active_device)):
    """Hành động tức thời: Tạo Log ngay lập tức & Ra lệnh mạch gửi dữ liệu"""
    id_log = f"{active_device.id_device}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"

    # 1. TẠO LOG TRƯỚC ĐỂ KHÓA STATE HỆ THỐNG NGAY LẬP TỨC
    new_log = LogsPlant(
        id_log=id_log,
        id_device=active_device.id_device,
        trigger_source="manual",
        diagnosis_status=LogPlantStatus.WAITING_TELEMETRY,
        created_at=datetime.now()
    )
    db.add(new_log)
    db.commit()

    # 2. BẬT ĐỒNG HỒ CÁT BẢO VỆ 180s VÀ BÁO FRONTEND KHÓA UI QUA WEBSOCKET
    import asyncio
    from app.services.pipeline_service import cycle_watchdog
    from app.core.ws_manager import manager

    # Do hàm này đã là 'async def', việc gọi create_task giờ đây hoàn toàn an toàn
    asyncio.create_task(cycle_watchdog(id_log, active_device.id_device, 180))

    if active_device.id_user:
        asyncio.create_task(manager.send_personal_message({
            "type": "STATE_UPDATE",
            "current_action_state": "SYSTEM_BUSY",
            "busy_detail": "waiting_telemetry",
            "is_locked": True
        }, active_device.id_user))

    # 3. GỬI LỆNH MQTT XUỐNG ESP32
    from app.infrastructure.mqtt_client import mqtt_manager
    mqtt_manager.publish(f"iot/device/{active_device.id_device}/command", {
        "id_device": active_device.id_device,
        "action": "capture",
        "id_log": id_log,
        "trigger_source": "manual"
    })

    return {"message": "Yêu cầu lấy dữ liệu đã gửi", "id_log": id_log}


@router.get("/suggest-water")
async def suggest_water(current_moisture: float, db: Session = Depends(get_db),
                        active_device: Device = Depends(get_current_active_device)):
    """Hỏi AI: Tưới bao nhiêu thì hợp lý? (Không lưu vào DB, chỉ dùng hàm nguyên tử tính nháp)"""
    brain = db.query(DeviceKnowledge).filter_by(id_device=active_device.id_device).first()
    cfg = PackageLoader.get_package_params(active_device.id_package)
    weather_dict = await weather_service.fetch_openweather()

    if weather_dict and active_device.is_outside:
        mult, _ = evaluate_environment(
            temp=weather_dict["temperature"], hum=weather_dict["humidity"], uv=weather_dict["uv_index"],
            wind=weather_dict["wind_speed"], press=weather_dict["pressure"], rain_prob=weather_dict["rain_probability"],
            ideal_temp_max=cfg.biological_profile.ideal_range["temperature"]["max"],
            ideal_temp_min=cfg.biological_profile.ideal_range["temperature"]["min"],
            ideal_hum_max=cfg.biological_profile.ideal_range["humidity"]["max"],
            ideal_hum_min=cfg.biological_profile.ideal_range["humidity"]["min"],
            ideal_uv_max=cfg.biological_profile.ideal_range["uv_index"]["max"],
            ideal_wind_max=cfg.biological_profile.ideal_range["wind_speed"]["max"],
            w_vpd=brain.weight_vpd, w_uv=brain.weight_uv, w_wind=brain.weight_wind,
            vpd_h_slope=cfg.environmental_factors.vpd_high_slope, vpd_l_slope=cfg.environmental_factors.vpd_low_slope,
            f_max=cfg.environmental_factors.factor_max_limit, f_min=cfg.environmental_factors.factor_min_limit,
            uv_slope=cfg.environmental_factors.uv_slope, wind_slope=cfg.environmental_factors.wind_slope,
            rain_min_prob=cfg.rain_strategy.min_prob, rain_reduction=cfg.rain_strategy.reduction_factor,
            current_moisture=current_moisture,
            crit_moisture=cfg.biological_profile.ideal_range["soil_moisture"]["critical"]
        )
    else:
        mult = 1.0

    cycle_hours = (active_device.cycle_setting_time or 60) / 60.0

    suggested_ml = calc_water_ml(
        current_m=current_moisture, r_base=brain.learned_R_base, w_factor=mult,
        cycle_hours=cycle_hours,  # THÊM DÒNG NÀY
        target_m=cfg.biological_profile.ideal_range["soil_moisture"]["target"],
        max_m=cfg.biological_profile.ideal_range["soil_moisture"]["max"],
        learned_E=brain.learned_E, safety_margin=cfg.pump_hardware.safety_margin,
        min_ml=cfg.pump_hardware.min_ml, max_ml=cfg.pump_hardware.max_ml
    )

    return {
        "current_moisture": current_moisture,
        "suggested_ml": suggested_ml,
        "environment_multiplier": mult,
        "message": f"Dựa theo thời tiết và bài học hiện tại, AI khuyên bạn tưới {suggested_ml} ml."
    }


class ManualPumpRequest(BaseModel):
    ml: int = Field(..., gt=0, description="Số ml nước muốn bơm thủ công")


@router.post("/{id_device}/manual-pump")
def manual_pump(id_device: str, payload: ManualPumpRequest, db: Session = Depends(get_db)):
    """API Bơm cộng dồn cho luồng Manual (Người dùng điều khiển)"""

    # SỬA LỖI Ở ĐÂY: Thêm bộ lọc bắt buộc trigger_source == "manual"
    log = db.query(LogsPlant).filter(
        LogsPlant.id_device == id_device,
        LogsPlant.trigger_source == "manual"
    ).order_by(desc(LogsPlant.created_at)).first()

    if not log or log.diagnosis_status != LogPlantStatus.USER_MANUAL_CARE:
        raise HTTPException(status_code=400,
                            detail="Không có phiên thao tác thủ công nào đang mở. Hãy bấm 'Làm mới dữ liệu' trước.")

    # Cộng dồn số nước và cập nhật vết log
    log.water_amount = (log.water_amount or 0) + payload.ml
    log.system_action_desc = f"Người dùng đã bơm tay tổng cộng {log.water_amount}ml."
    db.commit()

    # Bắn lệnh xuống rơ-le
    mqtt_manager.publish(f"iot/device/{id_device}/command", {
        "action": "relay_on",
        "value": payload.ml,
        "id_log": log.id_log,
        "trigger_source": "manual"
    })

    return {"status": "success", "total_water": log.water_amount}


@router.post("/{id_device}/manual-finish")
def manual_finish(id_device: str, db: Session = Depends(get_db)):
    """API Đóng luồng Manual, hoàn tất bản ghi"""

    # SỬA LỖI Ở ĐÂY: Thêm bộ lọc bắt buộc trigger_source == "manual"
    log = db.query(LogsPlant).filter(
        LogsPlant.id_device == id_device,
        LogsPlant.trigger_source == "manual"
    ).order_by(desc(LogsPlant.created_at)).first()

    if log and log.diagnosis_status == LogPlantStatus.USER_MANUAL_CARE:
        log.diagnosis_status = LogPlantStatus.COMPLETED
        db.commit()

    return {"status": "success", "message": "Đã chốt sổ bản ghi thủ công."}

@router.delete("/{id_device}")
def delete_device(id_device: str, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Hủy liên kết thiết bị & Đưa về Factory"""
    device = db.query(Device).filter(Device.id_device == id_device, Device.id_user == current_user.id_user).first()
    if not device:
        raise HTTPException(status_code=404, detail="Không tìm thấy thiết bị")

    mqtt_manager.publish(f"iot/device/{id_device}/command", {
        "id_device": id_device,
        "action": "reset_factory"
    })

    device.id_user = None
    device.status = DeviceStatus.FACTORY
    device.claim_expires_at = None
    if current_user.current_device_id == id_device:
        current_user.current_device_id = None
    db.commit()
    return {"message": "Đã xóa liên kết thiết bị"}

class ServoMoveRequest(BaseModel):
    direction: str = Field(..., description="Lệnh điều khiển: up, down, left, right, center")

@router.post("/{id_device}/camera/move")
def move_camera_servo(
        id_device: str,
        payload: ServoMoveRequest,
        db: Session = Depends(get_db),
        current_user: User = Depends(get_current_user)
):
    """API điều khiển Camera: Mỗi lần nhích 5 độ"""
    # Lấy chính xác thiết bị người dùng đang bấm trong cài đặt
    active_device = db.query(Device).filter(Device.id_device == id_device, Device.id_user == current_user.id_user).first()
    if not active_device:
        raise HTTPException(status_code=404, detail="Thiết bị không tồn tại")

    pan = active_device.cam_pan_default if active_device.cam_pan_default is not None else 90
    tilt = active_device.cam_tilt_default if active_device.cam_tilt_default is not None else 45

    step = 5 # Giới hạn nhích 5 độ mỗi lần bấm

    if payload.direction == "left" : pan = min(180, pan + step)
    elif payload.direction == "right": pan = max(0, pan - step)
    elif payload.direction == "up": tilt = max(0, tilt - step)
    elif payload.direction == "down": tilt = min(180, tilt + step)
    elif payload.direction == "center": pan = 90; tilt = 45

    from app.infrastructure.mqtt_client import mqtt_manager
    mqtt_manager.publish(f"iot/device/{active_device.id_device}/command", {
        "action": "servo_move",
        "pan": pan,
        "tilt": tilt
    })

    active_device.cam_pan_default = pan
    active_device.cam_tilt_default = tilt
    db.commit()

    return {"status": "success", "pan": pan, "tilt": tilt}


device_frames = {}


@router.post("/{id_device}/stream/frame")
async def receive_stream_frame(id_device: str, frame: UploadFile = File(...)):
    """API NÀY DÀNH CHO MẠCH ESP32-CAM: Liên tục bắn ảnh lên đây (Push)"""
    device_frames[id_device] = await frame.read()
    return {"status": "ok"}


@router.get("/{id_device}/stream")
async def view_camera_stream(id_device: str, request: Request, db: Session = Depends(get_db)):
    """API NÀY DÀNH CHO ĐIỆN THOẠI: Lấy ảnh từ bộ đệm RAM để xem Video"""
    from app.infrastructure.mqtt_client import mqtt_manager

    # 1. ĐÁNH THỨC MẠCH: Ra lệnh cho mạch bắt đầu đẩy luồng Video lên
    logger.info(f"🟢 Gửi lệnh PUSH STREAM cho thiết bị {id_device}")
    mqtt_manager.publish(f"iot/device/{id_device}/command", {
        "id_device": id_device,
        "action": "stream_start"
    })

    async def frame_generator():
        last_frame = None
        try:
            # Đợi mạch 2 giây để bắt đầu gửi frame đầu tiên lên
            await asyncio.sleep(2.0)

            while True:
                # KIỂM TRA NGƯỜI DÙNG: Nếu điện thoại tắt màn hình hoặc chuyển tab -> Ngắt ngay!
                if await request.is_disconnected():
                    logger.info(f"🛑 Trình duyệt đã ngắt kết nối xem Stream - {id_device}")
                    break

                current_frame = device_frames.get(id_device)
                if current_frame and current_frame != last_frame:
                    yield (b'--frame\r\n'
                           b'Content-Type: image/jpeg\r\n\r\n' + current_frame + b'\r\n')
                    last_frame = current_frame

                await asyncio.sleep(0.05)  # Điều tiết ~20 FPS tối đa
        finally:
            # 2. RU NGỦ MẠCH: Yêu cầu mạch lập tức ngắt mạng, hạ nhiệt độ
            logger.info(f"😴 Yêu cầu TẮT PUSH STREAM cho thiết bị {id_device} để hạ nhiệt")
            mqtt_manager.publish(f"iot/device/{id_device}/command", {
                "id_device": id_device,
                "action": "stream_stop"
            })

            # Dọn dẹp RAM
            if id_device in device_frames:
                del device_frames[id_device]

    return StreamingResponse(
        frame_generator(),
        media_type="multipart/x-mixed-replace;boundary=frame"
    )