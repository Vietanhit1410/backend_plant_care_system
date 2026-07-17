from pydantic import BaseModel, Field
from typing import Optional

# 1. Cấu trúc cơ bản
class DeviceBase(BaseModel):
    id_device: str = Field(..., description="ID định danh thiết bị từ nhà sản xuất")
    name_device: str = Field(..., description="Tên gốc của thiết bị")
    name_user_device: Optional[str] = Field(None, description="Tên thiết bị do người dùng đặt")
    id_package: Optional[str] = Field(None, description="ID gói cây trồng đang áp dụng")
    cycle_setting_time: Optional[int] = Field(60, description="Chu kỳ gửi dữ liệu (phút)")
    is_outside: Optional[bool] = Field(True, description="Vị trí đặt: Ngoài trời (True) hoặc Trong nhà (False)")

# 3. Cấu trúc khi Cập nhật thiết bị (Dùng cho PATCH - Tất cả đều Optional)
class DeviceUpdate(BaseModel):
    name_user_device: Optional[str] = None
    id_package: Optional[str] = None
    cycle_setting_time: Optional[int] = None
    is_outside: Optional[bool] = None
    cam_pan_default: Optional[int] = None
    cam_tilt_default: Optional[int] = None

# 4. Cấu trúc khi Trả về dữ liệu (Dùng cho Response - Phải có ID_DEVICE để pass Unit Test)
class DeviceResponse(DeviceBase):
    id_user: Optional[int] = None  # <--- SỬA DÒNG NÀY (Thêm Optional và = None)
    ip_main: Optional[str] = None
    ip_cam: Optional[str] = None
    cam_pan_default: int = 90
    cam_tilt_default: int = 45

    class Config:
        from_attributes = True # Quan trọng: Để Pydantic hiểu được object từ SQLAlchemy

