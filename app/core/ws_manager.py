from typing import Dict, List
from fastapi import WebSocket

from app.models import User


class ConnectionManager:
    def __init__(self):
        # Lưu trữ: { user_id: [danh_sách_websocket_đang_mở] }
        self.active_connections: Dict[int, List[WebSocket]] = {}

    async def connect(self, user_id: int, websocket: WebSocket):
        if user_id not in self.active_connections:
            self.active_connections[user_id] = []
        self.active_connections[user_id].append(websocket)

        # --- THÊM ĐOẠN NÀY ĐỂ ĐẨY TRẠNG THÁI TỨC THÌ ---
        from app.core.database import SessionLocal
        from app.models.device import Device

        db = SessionLocal()
        user = db.query(User).filter_by(id_user=user_id).first()
        if user and user.current_device_id:
            device = db.query(Device).filter_by(id_device=user.current_device_id).first()
            if device:
                await websocket.send_json({
                    "type": "DEVICE_ONLINE" if device.is_online else "DEVICE_OFFLINE",
                    "device_id": device.id_device
                })
        db.close()

    def disconnect(self, user_id: int, websocket: WebSocket):
        if user_id in self.active_connections:
            self.active_connections[user_id].remove(websocket)
            if not self.active_connections[user_id]:
                del self.active_connections[user_id]

    async def send_personal_message(self, message: dict, user_id: int):
        """Gửi tin nhắn tới tất cả các tab/trình duyệt đang mở của 1 user"""
        if user_id in self.active_connections:
            for connection in self.active_connections[user_id]:
                try:
                    await connection.send_json(message)
                except Exception:
                    # Xử lý nếu kết nối bị đứt ngầm
                    pass

    async def broadcast(self, message: dict):
        """Gửi tin nhắn tới TẤT CẢ các client đang mở (Dùng cho báo động LWT)"""
        for user_id, connections in self.active_connections.items():
            for connection in connections:
                try:
                    await connection.send_json(message)
                except Exception:
                    pass
manager = ConnectionManager()