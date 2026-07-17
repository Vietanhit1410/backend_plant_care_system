from pydantic import BaseModel, Field
from typing import Optional

class PackageBase(BaseModel):
    id_package: str = Field(..., description="Mã gói (ví dụ: onion, tomato)")
    name_package: str = Field(..., description="Tên hiển thị (ví dụ: Hành Tây)")
    detail_package: Optional[str] = Field(None, description="Mô tả chi tiết về gói")

class PackageCreate(PackageBase):
    pass

class PackageResponse(PackageBase):
    class Config:
        from_attributes = True