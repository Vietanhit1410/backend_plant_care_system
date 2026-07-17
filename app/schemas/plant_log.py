from pydantic import BaseModel
from datetime import datetime
from typing import Optional

class PlantLogBase(BaseModel):
    soil_moisture: float
    water_amount: float
    trigger_source: str = "auto"

class PlantLogCreate(PlantLogBase):
    id_device: str
    id_weather_data: int

class PlantLogResponse(PlantLogBase):
    id_log: int
    created_at: datetime
    url_image: Optional[str]
    ai_detected: Optional[str]
    final_disease: Optional[str]
    diagnosis_status: str

    class Config:
        from_attributes = True