from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import desc
from datetime import datetime
import logging

from app.core.database import get_db
from app.api.deps import get_current_user
from app.models.user import User
from app.models.device import Device
from app.models.plant_log import LogsPlant
from app.models.device_knowledge import DeviceKnowledge
from app.models.enums import DeviceStatus, LogPlantStatus

router = APIRouter()
logger = logging.getLogger(__name__)


@router.get("/current")
def get_dashboard(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    # 0. Khởi tạo các biến để tránh lỗi UnboundLocalError
    current_action_state = "IDLE"
    is_locked = False
    active_manual_data = None
    display_log_data = None
    brain_data = None
    busy_detail = None

    # 1. PHÂN QUYỀN ADMIN
    if current_user.role == "admin":
        return {"current_action_state": "ADMIN_VIEW", "is_locked": False, "device": None, "latest_log": None,
                "brain": None}

    # 2. TÌM THIẾT BỊ ĐANG CHỌN (CHẶT CHẼ QUYỀN SỞ HỮU)
    device = None
    if current_user.current_device_id:
        device = db.query(Device).filter_by(id_device=current_user.current_device_id,
                                            id_user=current_user.id_user).first()
        if not device:
            current_user.current_device_id = None
            db.commit()

    # 3. XỬ LÝ TIMEOUT WAITING_WIFI & FACTORY
    if device and device.status == DeviceStatus.WAITING_WIFI:
        if device.claim_expires_at and datetime.now() > device.claim_expires_at:
            expired_id = device.id_device
            device.id_user = None
            device.status = DeviceStatus.FACTORY
            device.claim_expires_at = None
            db.commit()
            from app.infrastructure.mqtt_client import mqtt_manager
            mqtt_manager.publish(f"iot/device/{expired_id}/command", {"action": "reset_wifi"})
            device = None

    if device and device.status == DeviceStatus.FACTORY:
        device = None

    # 4. THUẬT TOÁN AUTO-SELECT
    if not device:
        # Bổ sung thêm điều kiện quét cả máy WAITING_WIFI
        device = db.query(Device).filter_by(id_user=current_user.id_user, status=DeviceStatus.ACTIVE).first() or \
                 db.query(Device).filter_by(id_user=current_user.id_user, status=DeviceStatus.WAITING_CONFIG).first() or \
                 db.query(Device).filter_by(id_user=current_user.id_user, status=DeviceStatus.WAITING_WIFI).first()
        if device:
            current_user.current_device_id = device.id_device
            db.commit()

    # 5. XỬ LÝ TRẠNG THÁI HỆ THỐNG & WATCHDOG
    if not device:
        current_action_state = "NO_DEVICE"
        is_locked = True
    elif device.status == DeviceStatus.WAITING_WIFI:
        current_action_state = "WAITING_WIFI"
        is_locked = True
    elif device.status == DeviceStatus.WAITING_CONFIG:
        current_action_state = "WAITING_CONFIG"
        is_locked = True
    else:
        # Kiểm tra trạng thái bận (Busy states)
        latest_log = db.query(LogsPlant).filter_by(id_device=device.id_device).order_by(
            desc(LogsPlant.created_at)).first()

        if latest_log:
            busy_states = [
                LogPlantStatus.WAITING_TELEMETRY, LogPlantStatus.WAITING_IMAGE,
                LogPlantStatus.AI_PROCESSING, LogPlantStatus.WAITING_POST_WATER,
                LogPlantStatus.WAITING_MOISTURE_AFTER
            ]

            # Tính thời gian trôi qua từ lúc tạo Log
            time_diff = (datetime.now() - latest_log.created_at).total_seconds()

            # BỌC LÓT 1: Quá 5 phút nhưng User không phản hồi (Và Task đếm ngầm trên RAM đã chết do Server restart)
            if latest_log.diagnosis_status == LogPlantStatus.USER_PENDING and time_diff > 300:
                logger.warning(f"🧹 Dọn rác: Log {latest_log.id_log} kẹt USER_PENDING quá 5p. Ép về USER_SKIP.")
                latest_log.diagnosis_status = LogPlantStatus.USER_SKIP
                latest_log.user_done = "Quá 5p không phản hồi (Bắt được bởi Dashboard)"
                latest_log.system_action_desc = "Người dùng không xác nhận bệnh. Tự động bỏ qua (Skip)."
                db.commit()
                current_action_state = "IDLE"
                is_locked = False

            # BỌC LÓT 2: Quá 5 phút mà hệ thống vẫn kẹt ở trạng thái bận (Lỗi mạch, lỗi server sập ngầm)
            elif latest_log.diagnosis_status in busy_states and time_diff > 300:
                logger.warning(
                    f"🧹 Dọn rác: Log {latest_log.id_log} kẹt {latest_log.diagnosis_status} quá 5p. Ép về FAILED.")
                latest_log.diagnosis_status = LogPlantStatus.FAILED
                latest_log.system_action_desc = (
                                                            latest_log.system_action_desc or "") + " | Lỗi: Hệ thống mất điện/sập ngầm trong lúc xử lý."
                db.commit()
                current_action_state = "IDLE"
                is_locked = False

            # NẾU MỌI THỨ VẪN NẰM TRONG KHOẢNG THỜI GIAN AN TOÀN: Hiển thị trạng thái bình thường
            else:
                if latest_log.diagnosis_status in busy_states:
                    current_action_state = "SYSTEM_BUSY"
                    busy_detail = latest_log.diagnosis_status
                    is_locked = True
                elif latest_log.diagnosis_status == LogPlantStatus.USER_PENDING:
                    current_action_state = "USER_PENDING"
                    is_locked = True

        # 6. DỮ LIỆU AUTO (Cách ly tuyệt đối)
        display_log = db.query(LogsPlant).filter(
            LogsPlant.id_device == device.id_device,
            LogsPlant.trigger_source == "auto",
            ~LogsPlant.diagnosis_status.in_([
                LogPlantStatus.WAITING_TELEMETRY,
                LogPlantStatus.WAITING_IMAGE,
                LogPlantStatus.AI_PROCESSING,
                LogPlantStatus.WAITING_POST_WATER,
                LogPlantStatus.WAITING_MOISTURE_AFTER
            ])
        ).order_by(desc(LogsPlant.created_at)).first()

        if display_log:
            display_log_data = {
                "id_log": display_log.id_log,
                "created_at": display_log.created_at,
                "moisture_before": display_log.moisture_before,
                "moisture_after": display_log.moisture_after,
                "water_amount": display_log.water_amount,
                "diagnosis_status": display_log.diagnosis_status,
                "ai_detected": display_log.ai_detected,
                "url_image": display_log.url_image,
                "system_action_desc": display_log.system_action_desc,
                "system_advice": display_log.system_advice,  # THÊM DÒNG NÀY VÀO
                "weather": {
                    "temp": display_log.weather.temperature if display_log.weather else None,
                    "hum": display_log.weather.humidity if display_log.weather else None,
                    "wind": display_log.weather.wind_speed if display_log.weather else None,
                    "uv": display_log.weather.uv_index if display_log.weather else None,
                    "pressure": display_log.weather.pressure if display_log.weather else None,
                    "rain_prob": display_log.weather.rain_probability if display_log.weather else None,
                } if display_log.weather else None
            }

        # 7. DỮ LIỆU MANUAL (Cách ly tuyệt đối)
        manual_log = db.query(LogsPlant).filter(
            LogsPlant.id_device == device.id_device,
            LogsPlant.trigger_source == "manual"
        ).order_by(desc(LogsPlant.created_at)).first()

        # CẬP NHẬT: Xóa các trạng thái thừa, CHỈ khóa UI nếu status đúng là USER_MANUAL_CARE
        if manual_log and manual_log.diagnosis_status == LogPlantStatus.USER_MANUAL_CARE:
            current_action_state = "MANUAL_MODE"
            is_locked = True
            active_manual_data = {
                "id_log": manual_log.id_log,
                "created_at": manual_log.created_at,
                "moisture_before": manual_log.moisture_before,
                "moisture_after": manual_log.moisture_after,
                "water_amount": manual_log.water_amount,
                "diagnosis_status": manual_log.diagnosis_status,
                "url_image": manual_log.url_image,
                "system_action_desc": manual_log.system_action_desc,
                "trigger_source": manual_log.trigger_source,
                "weather": {
                    "temp": manual_log.weather.temperature if manual_log.weather else None,
                    "hum": manual_log.weather.humidity if manual_log.weather else None
                } if manual_log.weather else None
            }

        # 8. DỮ LIỆU BRAIN (KHÔNG THAY ĐỔI)
        brain = db.query(DeviceKnowledge).filter_by(id_device=device.id_device).first()
        if brain:
            brain_data = {"learned_R_base": brain.learned_R_base, "learned_E": brain.learned_E}

    return {
        "current_action_state": current_action_state,
        "is_locked": is_locked,
        "busy_detail": busy_detail,
        "device": {
            "id": device.id_device,
            "name": device.name_user_device,
            "package_id": device.id_package,
            "status": device.status,
            "is_online": device.is_online
        } if device else None,
        "latest_log": display_log_data,
        "active_manual_data": active_manual_data,
        "brain": brain_data
    }