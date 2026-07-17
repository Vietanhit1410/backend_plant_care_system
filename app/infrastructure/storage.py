import os
import uuid
from fastapi import UploadFile

from app.core.config import settings

UPLOAD_DIR = "data/uploads"
# Bạn có thể thay đổi cái này thành biến môi trường sau
BACKEND_URL = settings.BACKEND_URL
def save_upload_file(file: UploadFile) -> str:
    """Lưu file ảnh và trả về đường dẫn TUYỆT ĐỐI"""
    if not os.path.exists(UPLOAD_DIR):
        os.makedirs(UPLOAD_DIR)

    file_extension = os.path.splitext(file.filename)[1]
    unique_filename = f"{uuid.uuid4()}{file_extension}"
    file_path = os.path.join(UPLOAD_DIR, unique_filename)

    with open(file_path, "wb") as buffer:
        buffer.write(file.file.read())

    # TRẢ VỀ ĐƯỜNG DẪN FULL ĐỂ REACT RENDER LÀ ĂN NGAY
    return f"{BACKEND_URL}/static/{unique_filename}"