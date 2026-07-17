import paho.mqtt.client as mqtt
import requests
import json
import time
from datetime import datetime
import os

# ==========================================
# ⚙️ CẤU HÌNH KẾT NỐI (Hãy sửa lại cho đúng với server của bạn)
# ==========================================
DEVICE_ID = "VA_ONION_01"
MQTT_BROKER = "broker.hivemq.com"  # IP của MQTT Broker (Mosquitto)
MQTT_PORT = 1883
MQTT_TOPIC = f"iot/device/{DEVICE_ID}/telemetry"  # Sửa lại topic nếu backend của bạn dùng topic khác

API_URL = "https://northern-distributions-tent-cleaners.trycloudflare.com/api/v1/diagnosis/upload"

# ==========================================
# 🧪 DỮ LIỆU MÔ PHỎNG KỊCH BẢN TƯỚI
# ==========================================
MOISTURE_BEFORE = 35.0  # Độ ẩm lúc đất khô (kích hoạt tưới)
MOISTURE_AFTER = 82.0  # Độ ẩm sau khi đã tưới xong (kích hoạt học E)


def create_dummy_image():
    """Tạo một file ảnh giả để upload"""
    filename = "dummy_plant.jpg"
    with open(filename, "wb") as f:
        # Ghi một ít byte rác để giả làm file ảnh
        f.write(
            b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x01\x00H\x00H\x00\x00\xff\xdb\x00C\x00\x08\x06\x06\x07\x06\x05\x08\x07\x07\x07\t\t\x08\n\x0c\x14\r\x0c\x0b\x0b\x0c\x19\x12\x13\x0f\x14\x1d\x1a\x1f\x1e\x1d\x1a\x1c\x1c $.' \",#\x1c\x1c(7),01444\x1f'9=82<.342\xff\xd9")
    return filename


def on_connect(client, userdata, flags, rc):
    print(f"🔌 Kết nối MQTT Broker thành công (Mã: {rc})")


def main():
    # 1. Tạo ID Log duy nhất cho chu kỳ này
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    id_log = f"{DEVICE_ID}_{timestamp}"

    print(f"🚀 BẮT ĐẦU CHU KỲ MÔ PHỎNG VỚI LOG_ID: {id_log}")
    print("-" * 50)

    # Khởi tạo MQTT Client
    client = mqtt.Client(client_id=f"sim_{DEVICE_ID}")
    client.on_connect = on_connect
    client.connect(MQTT_BROKER, MQTT_PORT, 60)
    client.loop_start()
    time.sleep(1)  # Đợi kết nối

    # ---------------------------------------------------------
    # BƯỚC 1: GỬI DỮ LIỆU ĐẤT KHÔ (MQTT)
    # ---------------------------------------------------------
    payload_1 = {
        "id_device": DEVICE_ID,
        "id_log": id_log,
        "soil_moisture": MOISTURE_BEFORE,
        "trigger_source": "auto",
        "trigger_learning": ""
    }
    print(f"📡 [BƯỚC 1] Gửi MQTT (Ẩm độ: {MOISTURE_BEFORE}%) - Chờ quyết định tưới...")
    client.publish(MQTT_TOPIC, json.dumps(payload_1))

    time.sleep(2)  # Đợi backend lưu log

    # ---------------------------------------------------------
    # BƯỚC 2: GỬI ẢNH (HTTP API)
    # ---------------------------------------------------------
    img_path = create_dummy_image()
    print(f"📸 [BƯỚC 2] Gửi Ảnh qua API - Kích hoạt AI và Orchestrator...")

    try:
        with open(img_path, "rb") as f:
            files = {"image": (img_path, f, "image/jpeg")}
            data = {"id_device": DEVICE_ID, "id_log": id_log}
            response = requests.post(API_URL, data=data, files=files)

            if response.status_code == 200:
                print(f"✅ Upload thành công! Backend Response: {response.json()}")
            else:
                print(f"❌ Upload thất bại: {response.status_code} - {response.text}")
    except Exception as e:
        print(f"❌ Lỗi gọi API: {e}")

    # Xóa file ảnh giả sau khi gửi xong
    if os.path.exists(img_path):
        os.remove(img_path)

    # ---------------------------------------------------------
    # BƯỚC 3: MÔ PHỎNG BƠM ĐANG CHẠY (Chờ vài giây)
    # ---------------------------------------------------------
    print("\n⏳ Đang chờ bơm nước và nước ngấm xuống đất (giả lập 10 giây)...")
    for i in range(10, 0, -1):
        print(f"   Còn {i}s...")
        time.sleep(1)

    # ---------------------------------------------------------
    # BƯỚC 4: GỬI BÁO CÁO SAU TƯỚI (MQTT)
    # ---------------------------------------------------------
    payload_2 = {
        "id_device": DEVICE_ID,
        "id_log": id_log,
        "soil_moisture": MOISTURE_AFTER,
        "trigger_source": "auto",
        "trigger_learning": "post_irrigation"  # <-- Cờ quan trọng để hệ thống học
    }
    print(f"\n💧 [BƯỚC 4] Gửi MQTT (Báo cáo sau tưới - Ẩm độ: {MOISTURE_AFTER}%) - Kích hoạt học E...")
    client.publish(MQTT_TOPIC, json.dumps(payload_2))

    time.sleep(2)  # Chờ tin nhắn đi
    client.loop_stop()
    print("-" * 50)
    print("🎉 KẾT THÚC MÔ PHỎNG! Hãy kiểm tra terminal của Backend để xem Log.")


if __name__ == "__main__":
    main()