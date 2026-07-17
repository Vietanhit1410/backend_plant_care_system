import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from datetime import datetime, timedelta

from app.main import app
from app.core.database import Base, get_db
from app.models.user import User
from app.models.device import Device
from app.models.enums import DeviceStatus
from app.core.security import get_password_hash

# 1. Setup DB Memory
engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def override_get_db():
    try:
        db = TestingSessionLocal()
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_get_db
client = TestClient(app)


@pytest.fixture(autouse=True)
def setup_db():
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    # Seed 2 User
    db.add(User(id_user=1, phone_num="1111", password=get_password_hash("123"), role="user"))
    db.add(User(id_user=2, phone_num="2222", password=get_password_hash("123"), role="user"))
    # Seed Device
    db.add(Device(id_device="DEV_01", status=DeviceStatus.FACTORY))
    db.add(Device(
        id_device="DEV_TIMEOUT",
        id_user=1,
        status=DeviceStatus.WAITING_WIFI,
        claim_expires_at=datetime.now() - timedelta(minutes=10)  # Bị quá hạn 10 phút
    ))
    db.commit()
    yield
    Base.metadata.drop_all(bind=engine)


def get_token(phone):
    res = client.post("/api/v1/auth/login", data={"username": phone, "password": "123"})
    return res.json()["access_token"]


# ==========================================
# TEST CASES
# ==========================================
def test_claim_new_device_success():
    """Luồng chuẩn: Mạch mới tinh, user 1 claim thành công"""
    token = get_token("1111")
    res = client.post("/api/v1/devices/claim?id_device=DEV_01", headers={"Authorization": f"Bearer {token}"})

    assert res.status_code == 200
    assert res.json()["status"] == "waiting_wifi"

    # Kiểm tra DB xem đã gắn hạn 5 phút chưa
    db = TestingSessionLocal()
    dev = db.query(Device).filter_by(id_device="DEV_01").first()
    assert dev.id_user == 1
    assert dev.claim_expires_at > datetime.now()


def test_claim_device_steal_timeout():
    """Luồng Timeout: User 1 bỏ dở quá 5p, User 2 claim lại -> Phải cho phép"""
    token_user_2 = get_token("2222")
    res = client.post("/api/v1/devices/claim?id_device=DEV_TIMEOUT",
                      headers={"Authorization": f"Bearer {token_user_2}"})

    assert res.status_code == 200  # Cướp thành công

    db = TestingSessionLocal()
    dev = db.query(Device).filter_by(id_device="DEV_TIMEOUT").first()
    assert dev.id_user == 2  # Chủ đã đổi sang User 2