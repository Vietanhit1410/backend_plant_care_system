from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.models.plant_log import LogsPlant
from datetime import datetime, time

router = APIRouter()


@router.get("/{id_device}/logs")
def get_plant_history(
        id_device: str,
        start_date: str = None,  # Định dạng YYYY-MM-DD
        end_date: str = None,
        db: Session = Depends(get_db)
):
    query = db.query(LogsPlant).filter(LogsPlant.id_device == id_device)

    if start_date:
        start_dt = datetime.combine(datetime.strptime(start_date, "%Y-%m-%d"), time.min)
        query = query.filter(LogsPlant.created_at >= start_dt)
    if end_date:
        end_dt = datetime.combine(datetime.strptime(end_date, "%Y-%m-%d"), time.max)
        query = query.filter(LogsPlant.created_at <= end_dt)

    logs = query.order_by(LogsPlant.created_at.desc()).all()

    result = []
    for log in logs:
        result.append({
            "id_log": log.id_log,  # Đúng
            "time": log.created_at,
            # SỬA CÁC DÒNG DƯỚI ĐÂY ĐỂ KHỚP VỚI MODELS
            "moisture_before": log.moisture_before,
            "moisture_after": log.moisture_after,
            "water_amount": log.water_amount,
            "image": log.url_image,
            "ai_detected": log.ai_detected,
            "status": log.diagnosis_status,
            "weather": {
                "temp": log.weather.temperature if log.weather else None,
                "hum": log.weather.humidity if log.weather else None
            }
        })
    return result

@router.delete("/history/device/{id_device}")
def delete_device_history(
    id_device: str,
    db: Session = Depends(get_db)
):
    deleted_count = db.query(LogsPlant).filter(
        LogsPlant.id_device == id_device
    ).delete()

    db.commit()

    return {
        "success": True,
        "deleted": deleted_count
    }