from sqlalchemy import Column, Integer, Float
from app.core.database import Base


class WeatherData(Base):
    __tablename__ = "weather_data"

    id_weather_data = Column(Integer, primary_key=True, autoincrement=True)

    temperature = Column(Float)
    humidity = Column(Float)
    pressure = Column(Float)

    wind_speed = Column(Float)
    uv_index = Column(Float)

    rainfall_1h = Column(Float)
    rain_probability = Column(Float)