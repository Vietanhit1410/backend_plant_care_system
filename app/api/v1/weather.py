from fastapi import APIRouter
from app.services.weather_service import weather_service

router = APIRouter()

@router.get("/current")
async def get_weather():
    """Lấy thời tiết thực tế từ OpenWeather để hiện lên Dashboard"""
    data = await weather_service.fetch_openweather()
    return data