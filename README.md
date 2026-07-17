# Backend_plant_care_system

Backend API cho hệ thống IoT/AI giám sát cây trồng, xây dựng bằng FastAPI.

## Công nghệ chính

- FastAPI, Uvicorn
- SQLAlchemy, SQLite/MySQL tùy cấu hình `DATABASE_URL`
- JWT authentication với `python-jose`
- MQTT với `paho-mqtt`
- AI/Computer Vision với `torch`, `torchvision`, `ultralytics`, `opencv-python`

## Cấu trúc dự án

- `app/main.py`: entrypoint của API
- `app/api/v1/`: các router REST API
- `app/core/`: config, database, security, websocket manager
- `app/infrastructure/`: MQTT, storage, AI engine
- `app/models/`, `app/schemas/`: model và schema Pydantic
- `app/services/`: business logic
- `packages/`: dữ liệu gói cây trồng, model và tài nguyên liên quan
- `data/uploads/`: ảnh/file tải lên trong lúc chạy

## Yêu cầu môi trường

- Python 3.10+ (khuyến nghị)
- file `.env` ở thư mục gốc dự án
- MQTT broker nếu bạn chạy đầy đủ luồng IoT

## Cấu hình `.env`

Các biến môi trường mà ứng dụng đang dùng:

- `PROJECT_NAME`
- `SECRET_KEY`
- `ALGORITHM`
- `ACCESS_TOKEN_EXPIRE_MINUTES`
- `DATABASE_URL`
- `BACKEND_URL`
- `MQTT_BROKER`
- `MQTT_PORT`
- `MQTT_USER`
- `MQTT_PASSWORD`
- `BASE_PATH_PACKAGE`

Ví dụ tối thiểu:

```env
PROJECT_NAME=Leeva DATN Backend
SECRET_KEY=change-me
ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=60
DATABASE_URL=sqlite:///./test.db
BACKEND_URL=http://localhost:8000
MQTT_BROKER=localhost
MQTT_PORT=1883
MQTT_USER=
MQTT_PASSWORD=
BASE_PATH_PACKAGE=packages
```

## Cài đặt

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

## Chạy ứng dụng

```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Sau khi chạy, mở:

- API root: `http://localhost:8000/`
- Swagger UI: `http://localhost:8000/docs`
- ReDoc: `http://localhost:8000/redoc`

## Test

```bash
pytest
```

## Ghi chú vận hành

- Ứng dụng tự tạo bảng khi khởi động.
- Có route WebSocket tại `/api/v1/ws`.
- Có sẵn tài khoản admin mặc định khi hệ thống chưa có admin.