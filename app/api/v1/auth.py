from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import create_access_token, verify_password, get_password_hash
from app.api.deps import get_current_user
from app.models.user import User
from app.schemas.user import UserCreate, Token, UserResponse

router = APIRouter()


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED) # THÊM status_code VÀO ĐÂY
def register(user_in: UserCreate, db: Session = Depends(get_db)):
    """Đăng ký tài khoản mới bằng số điện thoại"""
    # 1. Kiểm tra SĐT tồn tại
    user_exists = db.query(User).filter(User.phone_num == user_in.phone_num).first()
    if user_exists:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Số điện thoại này đã được sử dụng trên hệ thống"
        )

    # 2. Tạo User mới (Mật khẩu được hash tự động)
    new_user = User(
        phone_num=user_in.phone_num,
        password=get_password_hash(user_in.password),
        role="user"
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    return new_user


@router.post("/login", response_model=Token)
def login(
        db: Session = Depends(get_db),
        form_data: OAuth2PasswordRequestForm = Depends()
):
    """Đăng nhập lấy Access Token."""
    user = db.query(User).filter(User.phone_num == form_data.username).first()

    if not user or not verify_password(form_data.password, user.password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Số điện thoại hoặc mật khẩu không chính xác"
        )

    access_token = create_access_token(subject=user.id_user)

    # TRẢ VỀ ROLE NGAY LÚC NÀY
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "role": user.role
    }


@router.get("/me", response_model=UserResponse)
def get_me(current_user: User = Depends(get_current_user)):
    """API giúp Frontend lấy lại thông tin user khi F5 trang (Stateless)"""
    return current_user

