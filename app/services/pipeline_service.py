import os
import asyncio
from sqlalchemy.orm import Session
from app.core.logger_config import setup_logger
from app.models.plant_log import LogsPlant, LogPlantStatus
from app.models.device import Device
from app.infrastructure.ai_engine import AIEngine
from app.core.database import SessionLocal

logger = setup_logger(__name__)
ai_engine = AIEngine()


async def cycle_watchdog(id_log: str, id_device: str, timeout: int = 180):
    """Watchdog độc lập: Đếm ngược thời gian, nếu log bị kẹt quá thời gian -> Xóa sổ"""
    logger.info(f"⏰ Kích hoạt Watchdog bảo vệ chu kỳ {timeout}s cho Log {id_log}...")
    await asyncio.sleep(timeout)

    db = SessionLocal()
    try:
        log = db.query(LogsPlant).filter(LogsPlant.id_log == id_log).first()
        if not log: return

        stuck_states = [
            LogPlantStatus.WAITING_TELEMETRY,
            LogPlantStatus.WAITING_IMAGE,
            LogPlantStatus.AI_PROCESSING
        ]

        if log.diagnosis_status in stuck_states:
            logger.warning(f"⏰ Watchdog: Log {id_log} bị kẹt ở {log.diagnosis_status} quá {timeout}s -> ÉP VỀ FAILED.")
            log.diagnosis_status = LogPlantStatus.FAILED
            log.system_action_desc = "Lỗi: Quá thời gian chờ dữ liệu (Thiết bị mất mạng hoặc không gửi đủ Ảnh/Độ ẩm)."
            db.commit()

            # Giải phóng UI cho người dùng
            device = db.query(Device).filter(Device.id_device == id_device).first()
            if device and device.id_user:
                from app.core.ws_manager import manager
                await manager.send_personal_message({
                    "type": "CYCLE_TIMEOUT",
                    "new_state": "IDLE",
                    "message": "Quá thời gian thu thập. Mạch không gửi đủ dữ liệu, đã hủy lệnh.",
                    "log_id": id_log
                }, device.id_user)
    finally:
        db.close()


async def try_process_log(db: Session, log: LogsPlant, device: Device, trigger_learning: str = ""):
    logger.debug(f"🔍 Kiểm tra Trạm thu phí Pipeline cho Log: {log.id_log}")

    # 1. KẾT HỢP DỮ LIỆU CHẶT CHẼ: Phải có đủ Ảnh VÀ Độ ẩm mới đi tiếp
    if log.url_image is None or log.moisture_before is None:
        logger.info(
            f"⏳ Log {log.id_log} CHƯA ĐỦ dữ liệu (Ảnh: {bool(log.url_image)}, Ẩm: {bool(log.moisture_before)}). Nằm chờ...")
        return

    # 2. KHÓA TRẠNG THÁI: Tránh gọi AI 2 lần nếu MQTT và HTTP vô tình tới sát nút nhau
    if log.diagnosis_status not in [LogPlantStatus.WAITING_IMAGE, LogPlantStatus.WAITING_TELEMETRY]:
        logger.debug(f"⏭️ Log {log.id_log} đã đi qua Pipeline (Đang ở {log.diagnosis_status}). Bỏ qua.")
        return

    try:
        # Chuyển ngay sang AI_PROCESSING để chốt cửa
        log.diagnosis_status = LogPlantStatus.AI_PROCESSING
        db.commit()
        logger.info(f"🚀 Đã nhận ĐỦ 2 dữ liệu! Bắt đầu chẩn đoán AI cho Log {log.id_log}")

        filename = log.url_image.split("/")[-1]
        local_image_path = os.path.join("data", "uploads", filename)

        prediction_data = ai_engine.predict(device.id_package, local_image_path)
        final_diagnosis = prediction_data.get("diagnosis", "error")

        log.ai_detected = final_diagnosis
        db.commit()

        # Sang Nhạc trưởng Orchestrator để quyết định có bơm hay không
        from app.services.smart_engine.orchestrator import smart_orchestrator
        from app.infrastructure.mqtt_client import mqtt_manager

        payload = {
            "trigger_source": log.trigger_source,
            "id_device": log.id_device,
            "id_log": log.id_log,
            "trigger_learning": trigger_learning
        }

        command = await smart_orchestrator.process_telemetry(db, payload, log)

        if command:
            mqtt_manager.publish(f"iot/device/{log.id_device}/command", command)

        # BẮN SỰ KIỆN QUA WEBSOCKET ĐỂ FRONTEND UPDATE NGAY LẬP TỨC
        from app.core.ws_manager import manager
        if device.id_user:
            if log.diagnosis_status == LogPlantStatus.USER_PENDING:
                new_state = "USER_PENDING"
            elif log.diagnosis_status in [LogPlantStatus.WAITING_POST_WATER, LogPlantStatus.WAITING_MOISTURE_AFTER]:
                new_state = "SYSTEM_BUSY"
            else:
                new_state = "IDLE"

            await manager.send_personal_message({
                "type": "AI_DIAGNOSIS_COMPLETED",
                "new_state": new_state,
                "message": f"AI đã chẩn đoán: {final_diagnosis.upper()}",
                "log_id": log.id_log
            }, device.id_user)

    except Exception as e:
        db.rollback()
        logger.exception(f"💥 LỖI PIPELINE NGHIÊM TRỌNG tại Log {log.id_log}:")
        try:
            log.diagnosis_status = LogPlantStatus.FAILED
            log.system_action_desc = "Lỗi xử lý AI hoặc hệ thống kịch bản."
            db.commit()
        except Exception:
            pass