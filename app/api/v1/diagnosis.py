from datetime import datetime
from typing import Optional, List

from fastapi import APIRouter, Depends, HTTPException, Form, UploadFile, File
from sqlalchemy.orm import Session
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError
from app.core.logger_config import setup_logger
from app.infrastructure.storage import save_upload_file
from app.models.plant_log import LogsPlant
from app.models.device import Device
from app.models.device_knowledge import DeviceKnowledge
from app.models.enums import LogPlantStatus
from app.services.diagnosis_service import diagnosis_service
from app.services.pipeline_service import try_process_log
from utils.package_loader import PackageLoader
from app.infrastructure.mqtt_client import mqtt_manager

# Import các hàm nguyên tử và thời tiết
from app.services.smart_engine.environmental import evaluate_environment
from app.services.smart_engine.planner import calc_water_ml
from app.services.weather_service import weather_service

from app.core.database import get_db


router = APIRouter()

logger = setup_logger(__name__)

class DiagnosisAction(BaseModel):
    id_log: str
    action: str  # SKIP | MANUAL_CARE | SYSTEM_CARE
    selected_symptoms: Optional[List[str]] = [] # THÊM DÒNG NÀY: Mảng chứa các ID triệu chứng user đã tick



@router.post("/upload")
async def receive_image_from_esp32cam(
        id_device: str = Form(...),
        id_log: str = Form(...),
        image: UploadFile = File(...),
        db: Session = Depends(get_db)
):
    """Firmware ESP32-CAM gửi ảnh chụp lên đây"""
    logger.info("API Hit: /upload | Device: %s | Log ID: %s", id_device, id_log)

    try:
        # 1. Lưu ảnh vật lý
        image_url = save_upload_file(image)
        logger.debug("Image saved successfully at URL: %s", image_url)

        # 2. Kiểm tra thiết bị
        device = db.query(Device).filter(Device.id_device == id_device).first()
        if not device:
            logger.error("Upload rejected: Device %s not found.", id_device)
            raise HTTPException(status_code=404, detail="Device not found")

        if not device.id_package:
            logger.error("Upload rejected: Device %s has no linked package.", id_device)
            raise HTTPException(status_code=400, detail="Cần liên kết thiết bị với gói cây trồng trước.")

        # 3. Logic Upsert (Cập nhật hoặc tạo mới)
            # 3. Logic Upsert (Cập nhật hoặc tạo mới)
        log = db.query(LogsPlant).filter(LogsPlant.id_log == id_log).first()

        if log:
                logger.info("Merging image into existing log_id: %s (Telemetry arrived first)", id_log)
                log.url_image = image_url
                db.commit()
                db.refresh(log)
        else:
            logger.info("Creating new log_id: %s from HTTP Image (Arrived before Telemetry)", id_log)
            try:
                log = LogsPlant(
                    id_log=id_log,
                    id_device=id_device,
                    url_image=image_url,
                    diagnosis_status=LogPlantStatus.WAITING_TELEMETRY,
                    created_at=datetime.now()
                )
                db.add(log)
                db.commit()
                db.refresh(log)

                # THÊM MỚI: Bật đồng hồ cát bảo vệ luồng 180 giây
                import asyncio
                from app.services.pipeline_service import cycle_watchdog
                asyncio.create_task(cycle_watchdog(id_log, id_device, 10))

            except IntegrityError:
                    # Race Condition: Luồng MQTT (Data) đã kịp tạo bản ghi trong phần nghìn giây vừa qua!
                    db.rollback()
                    logger.info("Race condition detected! Recovering log_id: %s from DB to merge Image", id_log)
                    log = db.query(LogsPlant).filter(LogsPlant.id_log == id_log).first()
                    if log:
                        log.url_image = image_url
                        db.commit()
                        db.refresh(log)

        # 4. Đẩy qua trạm kiểm soát Pipeline (Để nó tự gọi AI và Orchestrator nếu đủ data)
        logger.debug("Passing HTTP log %s to pipeline checkpoint", id_log)
        await try_process_log(db, log, device)

        return {"status": "success", "id_log": id_log}

    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Unexpected error during image upload API for device %s, log %s", id_device, id_log)
        db.rollback()
        raise HTTPException(status_code=500, detail="Internal server error during upload process")

@router.get("/checklist/{id_log}")
def get_disease_checklist(id_log: str, db: Session = Depends(get_db)):
    """Đọc file checklist.json trả về giao diện câu hỏi"""
    log = db.query(LogsPlant).filter_by(id_log=id_log).first()
    if not log or log.diagnosis_status != LogPlantStatus.USER_PENDING:
        raise HTTPException(status_code=400, detail="Không có bệnh nào cần xác nhận.")

    device = db.query(Device).filter_by(id_device=log.id_device).first()
    checklist_cfg = PackageLoader.get_checklist(device.id_package)

    specific_checklist = checklist_cfg.get(log.ai_detected)
    if not specific_checklist:
        raise HTTPException(status_code=404, detail="Không tìm thấy danh sách câu hỏi cho triệu chứng này.")

    return {"data": specific_checklist}


@router.post("/submit-action")
async def submit_diagnosis_action(payload: DiagnosisAction, db: Session = Depends(get_db)):
    """User bấm nút quyết định phản hồi khi có bệnh"""
    log = db.query(LogsPlant).filter_by(id_log=payload.id_log).first()
    if not log or log.diagnosis_status != LogPlantStatus.USER_PENDING:
        raise HTTPException(status_code=400, detail="Mã Log không hợp lệ hoặc đã được xử lý.")

    device = db.query(Device).filter_by(id_device=log.id_device).first()

    if payload.action == "SKIP":
        # Gọi Service xử lý bỏ qua
        result = diagnosis_service.process_user_checklist(db, payload.id_log, [], "skip")

    elif payload.action == "SYSTEM_CARE":
        # THUẬT TOÁN TÍNH ĐIỂM: Gọi Service xử lý tính điểm và chăm sóc
        result = diagnosis_service.process_user_checklist(db, payload.id_log, payload.selected_symptoms, "system_care")

    elif payload.action == "MANUAL_CARE":
        # Treo máy để user tự bơm thủ công
        log.diagnosis_status = LogPlantStatus.USER_MANUAL_CARE
        log.user_done = "Người dùng tự tay chăm sóc"
        log.system_action_desc = "Đã chuyển sang chế độ thủ công. Treo hệ thống tự động ở chu kỳ này."
        db.commit()
        result = {"error": False, "message": log.system_action_desc}

    # Báo lỗi về Frontend nếu tính điểm không đủ chuẩn để kết luận bệnh
    if result.get("error"):
        raise HTTPException(status_code=400, detail=result.get("message"))

    return {"status": "success", "message": result.get("message")}