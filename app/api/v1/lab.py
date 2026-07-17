import os
import asyncio
from datetime import datetime
from fastapi import APIRouter, Depends, Form, UploadFile, File, HTTPException
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.device import Device
from app.infrastructure.mqtt_client import mqtt_manager

router = APIRouter()

@router.post("/hardware-simulator")
async def simulate_hardware_cycle(
    id_device: str = Form(..., description="Mã thiết bị (VD: VA_ONION_01)"),
    soil_moisture: float = Form(45.0, description="Giả lập độ ẩm đất từ ESP32-DEV (%)"),
    image: UploadFile = File(..., description="Bức ảnh thực tế tải lên thay cho ESP32-CAM"),
    db: Session = Depends(get_db)
):
    """
    Giả lập 100% quá trình phần cứng gửi dữ liệu.
    Dữ liệu sẽ đi qua toàn bộ Pipeline, AI Engine và Orchestrator.
    """
    device = db.query(Device).filter(Device.id_device == id_device).first()
    if not device:
        raise HTTPException(404, "Không tìm thấy thiết bị")

    # 1. Tạo ID Log chuẩn như mạch thật
    log_id = f"{id_device}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"

    # 2. GIẢ LẬP ESP32-DEV: Bắn dữ liệu độ ẩm lên Broker MQTT
    # Điều này sẽ kích hoạt hàm save_telemetry trong mqtt_service.py y hệt như thật
    mqtt_manager.publish(f"iot/device/{id_device}/telemetry", {
        "id_device": id_device,
        "id_log": log_id,
        "soil_moisture": soil_moisture,
        "trigger_source": "auto"
    })

    # Đợi 1.5 giây để giả lập độ trễ mạng thực tế giữa ESP-DEV và ESP-CAM
    await asyncio.sleep(1.5)

    # 3. GIẢ LẬP ESP32-CAM: Đẩy ảnh thẳng vào API Upload chính thức
    from app.api.v1.diagnosis import receive_image_from_esp32cam
    try:
        # Hàm này sẽ gộp ảnh vào Log và gọi try_process_log (Trạm thu phí Pipeline)
        await receive_image_from_esp32cam(id_device=id_device, id_log=log_id, image=image, db=db)
    except Exception as e:
        raise HTTPException(500, f"Lỗi khi xử lý ảnh qua pipeline thật: {str(e)}")

    return {
        "status": "success",
        "message": "Phần cứng (ảo) đã gửi dữ liệu lên thành công! Hãy kiểm tra màn hình Frontend.",
        "log_id": log_id
    }