from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from sqlalchemy import desc
from typing import List

from app.core.database import get_db
from app.api.deps import get_current_admin
from app.models.user import User
from app.models.device import Device, DeviceStatus
from app.models.package import Package
from app.models.plant_log import LogsPlant
from app.models.weather import WeatherData

# Thêm Pydantic schemas để response đẹp hơn
from app.schemas.user import UserResponse
from app.schemas.device import DeviceResponse
from app.schemas.package import PackageResponse

router = APIRouter()


# ==========================================
# 1. QUẢN LÝ THIẾT BỊ (DEVICES)
# ==========================================

@router.get("/devices", response_model=List[DeviceResponse])
def admin_get_all_devices(skip: int = 0, limit: int = 100, db: Session = Depends(get_db),
                          admin: User = Depends(get_current_admin)):
    """Xem toàn bộ thiết bị trong hệ thống"""
    return db.query(Device).offset(skip).limit(limit).all()


@router.post("/devices/factory-init")
def admin_init_device(id_device: str, name_device: str, db: Session = Depends(get_db),
                      admin: User = Depends(get_current_admin)):
    """Nhập thiết bị mới vào kho (Trước khi bán cho khách)"""
    exists = db.query(Device).filter(Device.id_device == id_device).first()
    if exists:
        raise HTTPException(status_code=400, detail="ID thiết bị đã tồn tại")

    new_device = Device(id_device=id_device, name_device=name_device, status=DeviceStatus.FACTORY)
    db.add(new_device)
    db.commit()
    return {"message": "Thiết bị đã được khởi tạo trong kho."}


@router.delete("/devices/{id_device}")
def admin_delete_device(id_device: str, db: Session = Depends(get_db), admin: User = Depends(get_current_admin)):
    """Xóa hoàn toàn thiết bị khỏi hệ thống"""
    device = db.query(Device).filter(Device.id_device == id_device).first()
    if not device:
        raise HTTPException(status_code=404, detail="Không tìm thấy thiết bị")

    # Gửi lệnh reset xuống mạch (tùy chọn)
    from app.infrastructure.mqtt_client import mqtt_manager
    mqtt_manager.publish(f"iot/device/{id_device}/command", {"action": "reset_factory"})

    db.delete(device)
    db.commit()
    return {"message": "Đã xóa thiết bị thành công."}


# ==========================================
# 2. QUẢN LÝ NGƯỜI DÙNG (USERS)
# ==========================================

@router.get("/users", response_model=List[UserResponse])
def admin_get_all_users(skip: int = 0, limit: int = 100, db: Session = Depends(get_db),
                        admin: User = Depends(get_current_admin)):
    """Xem danh sách toàn bộ khách hàng"""
    return db.query(User).offset(skip).limit(limit).all()


@router.delete("/users/{id_user}")
def admin_delete_user(id_user: int, db: Session = Depends(get_db), admin: User = Depends(get_current_admin)):
    """Xóa người dùng, tự động nhả các thiết bị của họ về Factory"""
    user = db.query(User).filter(User.id_user == id_user).first()
    if not user:
        raise HTTPException(status_code=404, detail="Không tìm thấy user")

    # Giải phóng thiết bị của User này
    devices = db.query(Device).filter(Device.id_user == id_user).all()
    for dev in devices:
        dev.id_user = None
        dev.status = DeviceStatus.FACTORY
        dev.claim_expires_at = None

    db.delete(user)
    db.commit()
    return {"message": f"Đã xóa User {id_user} và giải phóng thiết bị của họ."}


# ==========================================
# 3. QUẢN LÝ GÓI CÂY TRỒNG (PACKAGES)
# ==========================================
# (Tính năng Thêm mới Gói đã có sẵn bên file packages.py)

@router.delete("/packages/{id_package}")
def admin_delete_package(id_package: str, db: Session = Depends(get_db), admin: User = Depends(get_current_admin)):
    """Xóa một gói cây trồng"""
    pkg = db.query(Package).filter(Package.id_package == id_package).first()
    if not pkg:
        raise HTTPException(status_code=404, detail="Không tìm thấy gói cây trồng này")

    import shutil
    import os
    from app.core.config import settings

    # Xóa folder vật lý chứa model và json
    pkg_path = os.path.join(settings.BASE_PATH_PACKAGE, id_package)
    if os.path.exists(pkg_path):
        shutil.rmtree(pkg_path)

    db.delete(pkg)
    db.commit()
    return {"message": "Đã xóa gói cây trồng và file hệ thống."}


# ==========================================
# 4. XEM TOÀN BỘ LOGS & WEATHER (READ-ONLY)
# ==========================================

@router.get("/logs")
def admin_get_all_logs(skip: int = 0, limit: int = 200, db: Session = Depends(get_db),
                       admin: User = Depends(get_current_admin)):
    """Admin xem toàn bộ Logs của tất cả các máy (Trực quan hóa)"""
    logs = db.query(LogsPlant).order_by(desc(LogsPlant.created_at)).offset(skip).limit(limit).all()
    return logs


@router.get("/weather")
def admin_get_all_weather(skip: int = 0, limit: int = 200, db: Session = Depends(get_db),
                          admin: User = Depends(get_current_admin)):
    """Admin xem toàn bộ Data Thời tiết API đã kéo về"""
    weather = db.query(WeatherData).order_by(desc(WeatherData.id_weather_data)).offset(skip).limit(limit).all()
    return weather