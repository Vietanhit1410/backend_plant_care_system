from sqlalchemy import Column, Integer, String, Float, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from app.core.database import Base
from datetime import datetime
from app.models.enums import LogPlantStatus


class LogsPlant(Base):
    __tablename__ = "logs_plant"

    id_log = Column(String, primary_key=True, index=True)
    id_device = Column(String, ForeignKey("device.id_device"), nullable=False)
    created_at = Column(DateTime, default=datetime.now)

    moisture_before = Column(Float, nullable=True)
    moisture_after = Column(Float, nullable=True)
    t1_duration = Column(Integer, nullable=True)

    water_amount = Column(Float, default=0)
    system_predicted_loss = Column(Float, nullable=True)
    evaporation_loss_actual = Column(Float, nullable=True)
    reliability_score = Column(Float, nullable=True)

    # ==========================================
    # THÊM MỚI PHA 1: LƯU VẾT ĐỂ TRUY VẾT NGƯỢC
    # ==========================================
    factor_vpd = Column(Float, nullable=True)
    factor_uv = Column(Float, nullable=True)
    factor_wind = Column(Float, nullable=True)

    weight_vpd_used = Column(Float, nullable=True)
    weight_uv_used = Column(Float, nullable=True)
    weight_wind_used = Column(Float, nullable=True)
    # ==========================================

    url_image = Column(String, nullable=True)
    ai_detected = Column(String, nullable=True)
    diagnosis_status = Column(String, default=LogPlantStatus.WAITING_TELEMETRY)
    trigger_source = Column(String, default="auto")  # auto/manual/post_irrigation

    user_done = Column(String, nullable=True)  # Vết hành động user

    system_action_desc = Column(String, nullable=True)
    system_advice = Column(String, nullable=True)

    id_weather_data = Column(Integer, ForeignKey("weather_data.id_weather_data"), nullable=True)
    weather = relationship("WeatherData")
    device = relationship("Device")