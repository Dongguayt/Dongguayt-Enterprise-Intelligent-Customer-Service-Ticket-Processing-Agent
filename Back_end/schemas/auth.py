from pydantic import BaseModel, EmailStr, Field


# =================================
# 1. 登录请求
# =================================

class LoginRequest(BaseModel):

    email: EmailStr = Field(
        description="用户邮箱"
    )

    password: str = Field(
        min_length=8,
        max_length=128,
        description="用户密码"
    )

    workspace_id: int = Field(
        gt=0,
        description="当前登录企业 ID"
    )


# =================================
# 2. 登录响应
# =================================

class LoginResponse(BaseModel):

    access_token: str = Field(
        description="JWT Access Token"
    )

    token_type: str = Field(
        default="bearer",
        description="Token 类型"
    )

# =================================
# 3. 用户信息响应
# =================================
class UserInfoResponse(BaseModel):
    user_id: int
    email: EmailStr
    display_name: str

    workspace_id: int
    workspace_name: str

    product_role: str
    service_role: str

    department_id: int | None