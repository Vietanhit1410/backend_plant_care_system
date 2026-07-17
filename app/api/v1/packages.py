import os
import shutil
from fastapi import APIRouter, Depends, HTTPException, status, UploadFile, File
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.models.package import Package
from typing import List

from app.schemas.package import PackageResponse, PackageCreate

router = APIRouter()

# Đường dẫn thư mục chứa các gói
PACKAGES_ROOT = "packages"


@router.post("/", response_model=PackageResponse, status_code=status.HTTP_201_CREATED)
def create_plant_package(
        obj_in: PackageCreate,
        db: Session = Depends(get_db)
):
    # 1. Kiểm tra ID gói đã tồn tại trong DB chưa
    db_package = db.query(Package).filter(Package.id_package == obj_in.id_package).first()
    if db_package:
        raise HTTPException(status_code=400, detail="Mã gói này đã tồn tại")

    # 2. Tạo bản ghi trong Database
    new_package = Package(
        id_package=obj_in.id_package.lower().strip(),
        name_package=obj_in.name_package,
        detail_package=obj_in.detail_package
    )
    db.add(new_package)

    # 3. Tạo thư mục vật lý trên Server
    package_path = os.path.join(PACKAGES_ROOT, new_package.id_package)
    try:
        if not os.path.exists(package_path):
            os.makedirs(package_path)
            # Tạo sẵn các file JSON trống để tránh lỗi hệ thống khi mạch chạy
            for file_name in ["profile.json", "diseases.json", "checklist.json", "care_actions.json"]:
                with open(os.path.join(package_path, file_name), 'w', encoding='utf-8') as f:
                    f.write("{}")
            print(f"📂 Created folder structure for: {new_package.id_package}")
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Không thể tạo thư mục gói: {str(e)}")

    db.commit()
    db.refresh(new_package)
    return new_package




@router.get("/", response_model=List[PackageResponse])
def get_all_packages(db: Session = Depends(get_db)):
    """Lấy danh sách gói để hiển thị ở Dropdown khi User setup thiết bị"""
    return db.query(Package).all()


# Endpoint để upload Model AI và các file JSON cấu hình cho gói
@router.post("/{id_package}/upload-files")
async def upload_package_files(
        id_package: str,
        profile: UploadFile = File(None),
        checklist: UploadFile = File(None),
        care: UploadFile = File(None),
        model: UploadFile = File(None),
        db: Session = Depends(get_db)
):
    # Kiểm tra gói có tồn tại không
    package = db.query(Package).filter(Package.id_package == id_package).first()
    if not package:
        raise HTTPException(status_code=404, detail="Gói không tồn tại")

    package_path = os.path.join(PACKAGES_ROOT, id_package)

    # Lưu các file được gửi lên
    files = {
        "profile.json": profile,
        "checklist.json": checklist,
        "care_actions.json": care,
        "model.pt": model
    }

    for filename, file_obj in files.items():
        if file_obj:
            file_path = os.path.join(package_path, filename)
            with open(file_path, "wb") as buffer:
                shutil.copyfileobj(file_obj.file, buffer)

    return {"message": f"Đã cập nhật các file cho gói {id_package} thành công"}