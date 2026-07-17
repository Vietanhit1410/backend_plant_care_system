from fastapi import FastAPI, Query
from fastapi.staticfiles import StaticFiles
from fastapi import WebSocket, WebSocketDisconnect
from jose import jwt, JWTError
from starlette.middleware.cors import CORSMiddleware
import os

# Import thêm SessionLocal, User và get_password_hash
from app.core.database import engine, Base, SessionLocal
from app.models import Device
from app.models.user import User
from app.core.security import get_password_hash

from app.api.v1 import auth, devices, diagnosis, logs, weather, admin, packages, dashboard, lab
from app.core.config import settings
from app.core.ws_manager import manager
from app.infrastructure.mqtt_client import mqtt_manager

# Tạo bảng trong database (Nếu chưa có)
Base.metadata.create_all(bind=engine)

app = FastAPI(title="Onion IoT System Backend")

app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=".*",
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        settings.BACKEND_URL
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount thư mục lưu ảnh
if not os.path.exists("data/uploads"):
    os.makedirs("data/uploads")
app.mount("/static", StaticFiles(directory="data/uploads"), name="static")


# ========================================================
# HÀM TẠO TÀI KHOẢN ADMIN MẶC ĐỊNH
# ========================================================
def create_default_admin():
    db = SessionLocal()
    try:
        # Kiểm tra xem đã có admin nào trong hệ thống chưa
        admin_exists = db.query(User).filter(User.role == "admin").first()
        if not admin_exists:
            # Tạo tài khoản Admin mặc định
            default_admin = User(
                phone_num="111111111",  # Tài khoản đăng nhập là chữ "admin" (hoặc bạn có thể để SĐT tùy ý)
                password=get_password_hash("111111111"),  # Mật khẩu mặc định
                role="admin"
            )
            db.add(default_admin)
            db.commit()
            print("✅ Đã tạo tài khoản Admin mặc định thành công!")
        else:
            print("ℹ️ Tài khoản Admin đã tồn tại. Bỏ qua khởi tạo.")
    except Exception as e:
        print(f"❌ Lỗi khi tạo Admin: {e}")
    finally:
        db.close()


# ========================================================


# Khởi chạy MQTT Client và Tạo Admin khi Server bật
@app.on_event("startup")
def startup_event():
    # 1. Chạy hàm tạo Admin (Từ code trước)
    create_default_admin()

    # 2. Khởi chạy MQTT
    mqtt_manager.start()

# Đăng ký các Router
app.include_router(auth.router, prefix="/api/v1/auth", tags=["Authentication"])
app.include_router(devices.router, prefix="/api/v1/devices", tags=["Devices"])
app.include_router(diagnosis.router, prefix="/api/v1/diagnosis", tags=["AI & Diagnosis"])
app.include_router(logs.router, prefix="/api/v1/logs", tags=["History"])
app.include_router(weather.router, prefix="/api/v1/weather", tags=["Weather"])
app.include_router(admin.router, prefix="/api/v1/admin", tags=["Admin"])
app.include_router(packages.router, prefix="/api/v1/packages", tags=["Plant Packages"])
app.include_router(dashboard.router, prefix="/api/v1/dashboard", tags=["Dashboard"])
app.include_router(lab.router, prefix="/api/v1", tags=["lab"])


@app.get("/")
def read_root():
    return {"message": "Welcome to Onion IoT API", "docs": "/docs"}


@app.websocket("/api/v1/ws")  # 1. Sửa đường dẫn cho khớp với Frontend
async def websocket_endpoint(websocket: WebSocket, token: str = Query(...)):
    # 2. BẮT BUỘC PHẢI ACCEPT TRƯỚC TIÊN
    await websocket.accept()

    try:
        # Giải mã token
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        user_id = int(payload.get("sub"))
    except (JWTError, ValueError, TypeError) as e:
        print(f"❌ [WebSocket Auth Lỗi]: {e}")
        # 3. Đuổi ra nếu token sai (Lúc này gọi close() mới hợp lệ)
        await websocket.close(code=1008)
        return

    # 4. Lưu vào Manager nếu hợp lệ
    await manager.connect(user_id, websocket)
    print(f"🟢 WebSocket: User {user_id} connected!")

    try:
        while True:
            data = await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(user_id, websocket)
        print(f"🔴 WebSocket: User {user_id} disconnected!")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)