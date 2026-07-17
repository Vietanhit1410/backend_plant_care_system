from sqlalchemy import Column, Integer, String, ForeignKey, Boolean , DateTime
from app.core.database import Base
from app.models.enums import DeviceStatus

class Device(Base):
    __tablename__ = "device"
    id_device = Column(String, primary_key=True)
    name_device = Column(String)
    name_user_device = Column(String, nullable=True)
    ip_main = Column(String, nullable=True)
    ip_cam = Column(String, nullable=True)
    id_user = Column(Integer, ForeignKey("user.id_user"), nullable=True)
    id_package = Column(String, ForeignKey("package.id_package"), nullable=True)
    cycle_setting_time = Column(Integer, default=60)
    is_outside = Column(Boolean, default=True)

    cam_pan_default = Column(Integer, default=90)
    cam_tilt_default = Column(Integer, default=45)

    status = Column(String, default=DeviceStatus.FACTORY)
    is_online = Column(Boolean, default=False)
    claim_expires_at = Column(DateTime, nullable=True) # 5 phút countdown

