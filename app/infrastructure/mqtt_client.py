import paho.mqtt.client as mqtt
from sqlalchemy.orm import Session

from app.core.config import settings
import json
import asyncio

from app.core.database import SessionLocal
from app.core.logger_config import setup_logger
from app.core.ws_manager import manager
from app.models import Device
from app.services.mqtt_service import save_telemetry, process_status_message, give_domain_to_device

logger = setup_logger(__name__)

class MQTTManager:
    def __init__(self):
        self.client = mqtt.Client(client_id="onion_backend_service")
        self.client.on_connect = self.on_connect
        self.client.on_message = self.on_message
        self.is_connected = False
        self.loop = None
    def on_connect(self, client, userdata, flags, rc):
        if rc == 0:
            print("✅ MQTT Connected!")
            self.is_connected = True
            client.subscribe("iot/device/+/status")
            client.subscribe("iot/device/+/telemetry")
        else:
            print(f"❌ MQTT Connection failed: {rc}")

    def on_message(self, client, userdata, msg):
        topic = msg.topic

        try:
            payload = msg.payload.decode("utf-8")
            data = json.loads(payload)

            id_device = data.get("id_device")
            if not id_device:
                if topic.startswith("iot/device/"):
                    id_device = topic.split("/")[2]
                else:
                    return

            # ==========================================================
            # 1. XỬ LÝ CHUNG CHO TOPIC STATUS (LWT + IP + DOMAIN)
            # ==========================================================
            if topic.startswith("iot/device/") and topic.endswith("/status"):

                # --- A. XỬ LÝ LWT ONLINE / OFFLINE ---
                status_val = data.get("status")
                if status_val in ("online", "offline"):
                    db: Session = SessionLocal()
                    try:
                        device = db.query(Device).filter_by(id_device=id_device).first()
                        if device:
                            is_now_online = (status_val == "online")
                            # Chỉ cập nhật và bắn WS khi trạng thái thực sự thay đổi
                            if device.is_online != is_now_online:
                                device.is_online = is_now_online
                                db.commit()

                                logger.info("[MQTT] %s -> %s", id_device, status_val.upper())

                                ws_payload = {
                                    "type": "DEVICE_ONLINE" if is_now_online else "DEVICE_OFFLINE",
                                    "device_id": id_device,
                                }

                                # <--- THAY THẾ ĐOẠN GỌI WEBSOCKET CŨ BẰNG ĐOẠN NÀY --->
                                if self.loop and self.loop.is_running():
                                    asyncio.run_coroutine_threadsafe(
                                        manager.broadcast(ws_payload),  # Đã truyền thẳng dict, không cần json.dumps
                                        self.loop
                                    )
                                else:
                                    # Backup an toàn nếu loop chưa sẵn sàng
                                    asyncio.run(manager.broadcast(ws_payload))
                    finally:
                        db.close()

                # --- B. XỬ LÝ YÊU CẦU DOMAIN ---
                if data.get("url") == "?":
                    asyncio.run(give_domain_to_device())
                    logger.info("Domain Server đã được phát xuống: %s", settings.BACKEND_URL)

                # --- C. CẬP NHẬT IP VÀ DỮ LIỆU STATUS KHÁC ---
                asyncio.run(process_status_message(id_device, data))

                # Đã xử lý xong toàn bộ topic status thì thoát
                return

            # ==========================================================
            # 2. XỬ LÝ TOPIC TELEMETRY
            # ==========================================================
            if "telemetry" in topic:
                asyncio.run(save_telemetry(data))
                return

        except Exception as e:
            logger.exception("Lỗi trong MQTT on_message: %s", e)

    def publish(self, topic, data):
        if not self.is_connected: return False
        return self.client.publish(topic, json.dumps(data), qos=1)

    def start(self):
        # <--- THÊM KHỐI TRY-EXCEPT NÀY ĐỂ BẮT VÀ LƯU LOOP CHÍNH --->
        try:
            self.loop = asyncio.get_running_loop()
        except RuntimeError:
            self.loop = None

        self.client.connect(settings.MQTT_BROKER, settings.MQTT_PORT, 60)
        self.client.loop_start()


mqtt_manager = MQTTManager()