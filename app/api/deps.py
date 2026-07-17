from fastapi import Depends, HTTPException, status, Header
from fastapi.security import OAuth2PasswordBearer
from jose import jwt, JWTError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.models.device_knowledge import DeviceKnowledge
from app.models.user import User
from app.models.device import Device, DeviceStatus

# Định nghĩa đường dẫn lấy token cho Swagger UI
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="api/v1/auth/login")

def get_current_user(
    db: Session = Depends(get_db),
    token: str = Depends(oauth2_scheme)
) -> User:
    """
    Xác thực Token JWT từ Header Authorization.
    Trích xuất user_id từ trường 'sub' trong payload.
    """
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Phiên đăng nhập hết hạn hoặc không hợp lệ",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        # Giải mã token bằng Secret Key
        payload = jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=[settings.ALGORITHM]
        )
        user_id: str = payload.get("sub")
        if user_id is None:
            raise credentials_exception
    except JWTError:
        raise credentials_exception

    # Kiểm tra User trong Database
    user = db.query(User).filter(User.id_user == int(user_id)).first()
    if user is None:
        raise credentials_exception
    return user

def validate_device_ownership(
    id_device: str, # Nhận từ Path parameter hoặc Query của API
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
) -> Device:
    """
    Dependency dùng để kiểm tra xem thiết bị có thuộc về người dùng đang đăng nhập không.
    Sử dụng cho các API như: Điều khiển, Lấy lịch sử, Cập nhật cấu hình cây.
    """
    device = db.query(Device).filter(
        Device.id_device == id_device,
        Device.id_user == current_user.id_user
    ).first()

    if not device:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Bạn không có quyền truy cập vào thiết bị này hoặc thiết bị không tồn tại"
        )
    return device


def get_current_active_device(
        db: Session = Depends(get_db),
        current_user: User = Depends(get_current_user)
) -> Device:
    """
    Dependency lấy thiết bị người dùng đang chọn để làm việc.
    """
    if not current_user.current_device_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Vui lòng chọn một thiết bị từ danh sách để bắt đầu phiên làm việc."
        )

    device = db.query(Device).filter(
        Device.id_device == current_user.current_device_id,
        Device.id_user == current_user.id_user  # Chốt chặn quan trọng nhất
    ).first()

    if not device:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Thiết bị đang chọn không tồn tại hoặc không thuộc quyền sở hữu của bạn."
        )
    if device.status == DeviceStatus.WAITING_CONFIG:
        raise HTTPException(
            status_code=status.HTTP_426_UPGRADE_REQUIRED,  # Mã lỗi báo hiệu cần hành động thêm
            detail="Thiết bị chưa hoàn tất cấu hình thông tin cây trồng."
        )

    return device

def get_device_knowledge():
    db: Session = Depends(get_db)
    device: Device = Depends(get_current_active_device)
    return (
        db.query(DeviceKnowledge)
        .join(Device, Device.id_device == DeviceKnowledge.id_device)
        .filter(
            DeviceKnowledge.id_device == device.id_device,
            DeviceKnowledge.id_package == device.id_package,
            Device.id_user == device.id_user,
        )
        .first()
    )
def get_current_admin(
    current_user: User = Depends(get_current_user)
) -> User:
    """
    Dependency kiểm tra quyền Admin.
    Chỉ cho phép tài khoản có role='admin' đi qua.
    """
    if current_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Bạn không có quyền truy cập vào khu vực Quản trị viên (Admin)."
        )
    return current_user