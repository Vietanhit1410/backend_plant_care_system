import httpx
import math
from sqlalchemy.orm import Session

from app.models.weather import WeatherData


class WeatherService:
    async def fetch_openweather(
            self,
            lat: float = 21.0285,
            lon: float = 105.8542,
            cycle_minutes: int = 60 # THÊM THAM SỐ CHU KỲ
    ) -> dict | None:

        # Quy đổi số phút thành số giờ cần lấy dự báo (Làm tròn lên)
        forecast_hours = max(1, math.ceil(cycle_minutes / 60.0))

        # Sử dụng &hourly thay vì &current
        url = (
            "https://api.open-meteo.com/v1/forecast"
            f"?latitude={lat}"
            f"&longitude={lon}"
            "&hourly="
            "temperature_2m,"
            "relative_humidity_2m,"
            "surface_pressure,"
            "wind_speed_10m,"
            "precipitation,"
            "uv_index,"
            "precipitation_probability"
            f"&forecast_hours={forecast_hours}"
        )

        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(url, timeout=10.0)

            response.raise_for_status()

            data = response.json()
            hourly = data.get("hourly", {})

            if not hourly:
                return None

            # Lấy mảng dữ liệu (mỗi phần tử là 1 giờ)
            temp_list = hourly.get("temperature_2m", [0.0])
            hum_list = hourly.get("relative_humidity_2m", [0.0])
            press_list = hourly.get("surface_pressure", [1013.0])
            wind_list = hourly.get("wind_speed_10m", [0.0])
            uv_list = hourly.get("uv_index", [0.0])
            precip_list = hourly.get("precipitation", [0.0])
            rain_prob_list = hourly.get("precipitation_probability", [0])

            n_hours = len(temp_list)
            if n_hours == 0: n_hours = 1

            # Tính toán nội suy (Aggregation) cho toàn bộ chu kỳ
            avg_temp = sum(temp_list) / n_hours
            avg_hum = sum(hum_list) / n_hours
            avg_press = sum(press_list) / n_hours
            avg_wind = sum(wind_list) / n_hours
            avg_uv = sum(uv_list) / n_hours

            total_rainfall = sum(precip_list)
            max_rain_prob = max(rain_prob_list) if rain_prob_list else 0

            return {
                "temperature": round(avg_temp, 2),
                "humidity": round(avg_hum, 2),
                "pressure": round(avg_press, 2),
                "wind_speed": round(avg_wind, 2),
                "uv_index": round(avg_uv, 2),
                "rainfall_1h": round(total_rainfall, 2), # Giữ tên biến cũ cho tương thích DB
                "rain_probability": float(max_rain_prob)
            }

        except Exception as e:
            print(f"❌ Weather API Error: {e}")
            return None

    async def get_or_create_weather_record(
        self,
        db: Session,
        cycle_minutes: int = 60 # THÊM THAM SỐ CHU KỲ
    ) -> int | None:
        weather_dict = await self.fetch_openweather(cycle_minutes=cycle_minutes)
        if weather_dict is None:
            return None
        try:
            new_weather = WeatherData(**weather_dict)
            db.add(new_weather)
            db.commit()
            db.refresh(new_weather)
            return new_weather.id_weather_data
        except Exception as e:
            db.rollback()
            print(f"❌ DB Error saving weather: {e}")
            return None

weather_service = WeatherService()