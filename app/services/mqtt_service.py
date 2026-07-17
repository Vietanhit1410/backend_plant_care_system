from datetime import datetime
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.logger_config import setup_logger
from app.core.ws_manager import manager
from app.models.device import Device
from app.models.plant_log import LogsPlant
from app.models.enums import DeviceStatus, LogPlantStatus
from app.services.pipeline_service import try_process_log
from app.services.weather_service import weather_service
logger = setup_logger(__name__)

async def give_domain_to_device():
    domain = settings.BACKEND_URL.replace(
        "https://", ""
    ).replace(
        "http://", ""
    )

    print(f"📡 Publish Domain: {domain}")
    from app.infrastructure.mqtt_client import mqtt_manager

    mqtt_manager.publish(
        "iot/device/lab",
        {
            "action": "update_server",
            "host": domain
        }
    )


async def process_status_message(id_device: str, payload: dict):
    """Xử lý bản tin status (online/setup)"""
    logger.info("Processing MQTT status message for device: %s", id_device)

    db = SessionLocal()
    try:
        ip_main = payload.get("ip_main")
        ip_cam = payload.get("ip_cam")

        device = db.query(Device).filter(Device.id_device == id_device).first()
        if not device:
            return

        # 1. CẬP NHẬT TRẠNG THÁI MẠNG CHUNG
        device.ip_main = ip_main
        device.ip_cam = ip_cam
        device.is_online = True

        now = datetime.now()

        # 2. XỬ LÝ THEO TRẠNG THÁI CỦA THIẾT BỊ
        if device.status == DeviceStatus.WAITING_WIFI:

            # Kịch bản 2A: Lên mạng KỊP thời gian 5 phút
            if device.claim_expires_at and now <= device.claim_expires_at:
                # KIỂM TRA KHẮT KHE: Bắt buộc phải có IP CAM thật thì mới tính là Setup thành công
                if ip_main and ip_cam and ip_main != "0.0.0.0":
                    logger.info(f"✅ Device {id_device} fully connected with both IPs (Main: {ip_main}, Cam: {ip_cam}).")
                    device.status = DeviceStatus.WAITING_CONFIG
                    db.commit()

                    if device.id_user:
                        notification = {
                            "type": "SETUP_WIFI_SUCCESS",
                            "id_device": id_device,
                            "message": "Thiết bị đã kết nối mạng! Hãy hoàn tất thông tin cây trồng."
                        }
                        await manager.send_personal_message(notification, device.id_user)
                else:
                    # Nếu DEV lên mạng nhưng CAM chưa lên, chỉ lưu IP vào DB và đợi tiếp
                    logger.info(f"⏳ Device {id_device} online but waiting for ESP-CAM IP (Current CAM IP: {ip_cam})...")
                    db.commit()

            # Kịch bản 2B: Lên mạng TRỄ (Quá 5 phút)
            else:
                logger.warning(f"Device {id_device} connected TOO LATE. Forcing factory reset.")
                from app.infrastructure.mqtt_client import mqtt_manager
                mqtt_manager.publish(f"iot/device/{id_device}/command", {"action": "reset_factory"})

                device.status = DeviceStatus.FACTORY
                device.id_user = None
                device.claim_expires_at = None
                device.ip_main = None
                device.ip_cam = None
                device.is_online = False
                db.commit()

        elif device.status == DeviceStatus.FACTORY:
            # Kịch bản 3: Ghost Device -> Reset
            logger.warning(f"👻 Ghost Device {id_device} is online. Forcing factory reset.")
            from app.infrastructure.mqtt_client import mqtt_manager
            mqtt_manager.publish(f"iot/device/{id_device}/command", {"action": "reset_factory"})

            device.ip_main = None
            device.ip_cam = None
            device.is_online = False
            db.commit()
        else:
            db.commit()

    except Exception as e:
        logger.exception("Error processing status message for device: %s", id_device)
        db.rollback()
    finally:
        db.close()


async def save_telemetry(data: dict):
    """Xử lý gói tin Dữ liệu Môi trường (Telemetry)"""
    logger.info("Processing incoming telemetry data.")

    db = SessionLocal()
    try:
        id_device = data.get("id_device")
        id_log = data.get("id_log")
        trigger = data.get("trigger_source", "auto")
        trigger_learning = data.get("trigger_learning", "")

        device = db.query(Device).filter(Device.id_device == id_device).first()

        if not device or device.status in [DeviceStatus.FACTORY, DeviceStatus.WAITING_WIFI,
                                           DeviceStatus.WAITING_CONFIG]:
            logger.warning("Telemetry ignored: Device %s is not active yet.", id_device)
            return

        soil_moisture = data.get("soil_moisture")

        # 1. Lấy dữ liệu thời tiết
        cycle_time = device.cycle_setting_time if device.cycle_setting_time else 60
        id_weather_data = await weather_service.get_or_create_weather_record(db, cycle_minutes=cycle_time)

        # 2. XỬ LÝ UPSERT BẢN GHI
        log = db.query(LogsPlant).filter(LogsPlant.id_log == id_log).first()

        if log:
            logger.info("Merging telemetry into existing log_id: %s", id_log)
            if trigger_learning not in ["post_irrigation", "pump_finished"]:
                log.moisture_before = soil_moisture
            log.trigger_source = trigger
            log.id_weather_data = id_weather_data
            db.commit()
            db.refresh(log)
        else:
            logger.info("Creating new log_id: %s from telemetry data", id_log)
            try:
                log = LogsPlant(
                    id_log=id_log,
                    id_device=id_device,
                    moisture_before=soil_moisture,
                    trigger_source=trigger,
                    id_weather_data=id_weather_data,
                    diagnosis_status=LogPlantStatus.WAITING_IMAGE,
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
                db.rollback()
                log = db.query(LogsPlant).filter(LogsPlant.id_log == id_log).first()
                if log:
                    if trigger_learning not in ["post_irrigation", "pump_finished"]:
                        log.moisture_before = soil_moisture
                    log.trigger_source = trigger
                    log.id_weather_data = id_weather_data
                    db.commit()
                    db.refresh(log)

        # ĐẢM BẢO LOG ĐÃ TỒN TẠI TRƯỚC KHI TRUY CẬP THUỘC TÍNH
        if not log:
            logger.error("Log %s could not be created or retrieved. Aborting.", id_log)
            return

        # 3. BẮN WEBSOCKET REALTIME NẾU LÀ MANUAL
        if log.trigger_source == "manual":
            from app.core.ws_manager import manager
            import asyncio
            ws_payload = {
                "type": "MANUAL_DATA_UPDATE",
                "log_id": id_log,
                "moisture": soil_moisture,
                "timestamp": datetime.now().isoformat()
            }
            from app.infrastructure.mqtt_client import mqtt_manager
            if mqtt_manager.loop and mqtt_manager.loop.is_running():
                asyncio.run_coroutine_threadsafe(manager.broadcast(ws_payload), mqtt_manager.loop)

        # 4. ĐIỀU HƯỚNG XỬ LÝ
        if trigger_learning == "pump_finished":

            # NẾU LÀ THỦ CÔNG: Bơm xong là cập nhật luôn độ ẩm lên UI (Không chuyển state)
            if log.trigger_source == "manual":
                log.moisture_after = soil_moisture
                db.commit()
                # Bắn WebSocket để thanh tiến trình độ ẩm trên điện thoại nhảy lên
                import asyncio
                from app.core.ws_manager import manager
                if device.id_user:
                    try:
                        loop = asyncio.get_running_loop()
                        loop.create_task(manager.send_personal_message({
                            "type": "MANUAL_DATA_UPDATE",
                            "log_id": id_log,
                            "moisture_after": soil_moisture
                        }, device.id_user))
                    except RuntimeError:
                        pass
                return

            # NẾU LÀ TỰ ĐỘNG: Khóa máy chờ quá trình dò đỉnh ngấm nước
            log.diagnosis_status = LogPlantStatus.WAITING_MOISTURE_AFTER
            db.commit()
            from app.services.smart_engine.orchestrator import wait_moisture_timeout
            import asyncio
            if device.id_user:
                asyncio.create_task(wait_moisture_timeout(log.id_log, device.id_user, timeout_seconds=300))
            return

        elif trigger_learning == "post_irrigation":
            # NẾU LÀ THỦ CÔNG: Chỉ lưu độ ẩm sau khi bơm, tuyệt đối không gọi học máy
            if log.trigger_source == "manual":
                log.moisture_after = soil_moisture
                db.commit()
                # Bắn websocket để Frontend cập nhật số liệu lập tức
                import asyncio
                from app.core.ws_manager import manager
                if device.id_user:
                    asyncio.create_task(manager.send_personal_message({
                        "type": "MANUAL_DATA_UPDATE",
                        "log_id": id_log,
                        "moisture_after": soil_moisture
                    }, device.id_user))
                return

            # NẾU LÀ AUTO: Gọi Orchestrator để học máy (Tiến hóa hệ số ngấm E)
            from app.services.smart_engine.orchestrator import smart_orchestrator
            await smart_orchestrator.process_telemetry(db, data, log)

        else:
            await try_process_log(db, log, device, trigger_learning)

    except Exception as e:
        db.rollback()
        logger.exception("CRITICAL ERROR in save_telemetry: %s", data)
    finally:
        db.close()