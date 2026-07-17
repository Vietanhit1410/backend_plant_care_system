from sqlalchemy import Column, Integer, String, ForeignKey
from app.core.database import Base

class User(Base):
    __tablename__ = "user"
    id_user = Column(Integer, primary_key=True, index=True, autoincrement=True)
    phone_num = Column(String, unique=True, nullable=False)
    password = Column(String, nullable=False) # Đã hash
    role = Column(String, default="user")
    current_device_id = Column(String, ForeignKey("device.id_device"), nullable=True)
