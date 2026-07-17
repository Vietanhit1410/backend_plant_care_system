from sqlalchemy import Column, String, Float, DateTime, ForeignKey, Integer
from app.core.database import Base
from datetime import datetime

class DeviceKnowledge(Base):
    __tablename__ = "device_knowledge"
    id_device = Column(String, ForeignKey("device.id_device"), primary_key=True)
    id_package = Column(String, ForeignKey("package.id_package"), nullable=True)

    learned_E = Column(Float)
    learned_R_base = Column(Float)

    weight_vpd = Column(Float, default=0.5)
    weight_uv = Column(Float, default=0.2)
    weight_wind = Column(Float, default=0.3)

    stability_confidence = Column(Float, default=0.1)
    skip_count = Column(Integer, default=0)
    last_disease_id = Column(String, nullable=True)

    last_updated = Column(DateTime, default=datetime.now, onupdate=datetime.now)