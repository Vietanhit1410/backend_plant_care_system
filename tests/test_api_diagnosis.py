import pytest
from unittest.mock import patch
from app.models.plant_log import LogsPlant
from app.models.device import Device
from app.models.package import Package
from app.models.device_knowledge import DeviceKnowledge
from app.models.enums import LogPlantStatus, DeviceStatus
from test_api_devices import engine, TestingSessionLocal, get_token, Base, client


@pytest.fixture(autouse=True)
def setup_diagnosis_db():
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    # Mock Config
    db.add(Package(id_package="onion", name_package="Hành"))
    # Mock Device
    db.add(Device(id_device="DEV_01", id_user=1, id_package="onion", status=DeviceStatus.ACTIVE))
    db.add(DeviceKnowledge(id_device="DEV_01", learned_E=20, learned_R_base=0.5))

    # Mock Log đang bị treo do bệnh
    db.add(LogsPlant(
        id_log="LOG_SICK",
        id_device="DEV_01",
        moisture_before=50.0,
        ai_detected="purple_blotch",
        diagnosis_status=LogPlantStatus.USER_PENDING
    ))
    db.commit()
    yield
    Base.metadata.drop_all(bind=engine)


def test_user_action_skip():
    """Kiểm tra: Khi AI báo bệnh, User bấm SKIP -> Trạng thái đổi thành SKIP và không bơm"""
    token = get_token("1111")
    payload = {"id_log": "LOG_SICK", "action": "SKIP"}

    res = client.post("/api/v1/diagnosis/submit-action", json=payload, headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 200

    db = TestingSessionLocal()
    log = db.query(LogsPlant).filter_by(id_log="LOG_SICK").first()
    assert log.diagnosis_status == LogPlantStatus.USER_SKIP
    assert log.water_amount == 0  # Không bơm gì cả


@patch("app.api.v1.diagnosis.mqtt_manager.publish")
@patch("app.api.v1.diagnosis.weather_service.fetch_openweather")
def test_user_action_system_care(mock_weather, mock_mqtt):
    """Kiểm tra: User chọn SYSTEM_CARE -> Tính nước nhân hệ số bệnh và gửi MQTT"""
    # Ép thời tiết trả về khô ráo
    mock_weather.return_value = {"temperature": 30, "humidity": 50, "uv_index": 5, "wind_speed": 1, "pressure": 1010,
                                 "rain_probability": 0}

    token = get_token("1111")
    payload = {"id_log": "LOG_SICK", "action": "SYSTEM_CARE"}

    res = client.post("/api/v1/diagnosis/submit-action", json=payload, headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 200

    db = TestingSessionLocal()
    log = db.query(LogsPlant).filter_by(id_log="LOG_SICK").first()
    assert log.diagnosis_status == LogPlantStatus.WAITING_POST_WATER  # Chờ mạch trả kết quả bơm
    assert log.water_amount > 0  # Chắc chắn có tính ra lượng nước

    # Đảm bảo MQTT đã được gọi để kích hoạt bơm
    mock_mqtt.assert_called_once()
    args, _ = mock_mqtt.call_args
    assert args[0] == "iot/device/DEV_01/command"