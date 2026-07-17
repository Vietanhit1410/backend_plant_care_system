from pydantic import BaseModel, Field

class UserBase(BaseModel):
    phone_num: str = Field(..., description="Số điện thoại là tài khoản")

class UserCreate(UserBase):
    password: str = Field(..., min_length=6)

class UserLogin(UserBase):
    password: str

class UserResponse(UserBase):
    id_user: int
    role: str

    class Config:
        from_attributes = True

class Token(BaseModel):
    access_token: str
    token_type: str
    role: str
