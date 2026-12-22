from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from config.db_config import get_db
from schemas.auth import LoginRequest, LoginResponse, UserInfoResponse
from services.auth_service import authenticate_user
from dependencies.auth import get_current_user, CurrentUser


router = APIRouter(
    prefix="/api/auth",
    tags=["Authentication"]
)


@router.post(
    "/login",
    response_model=LoginResponse,
    summary="用户登录"
)
async def login(
    login_data: LoginRequest,
    db: AsyncSession = Depends(get_db)
):
    """
    用户登录：
    1. 验证用户邮箱和密码
    2. 验证企业成员关系
    3. 签发 JWT Token
    """

    # 调用 Service 层完成认证
    access_token = await authenticate_user(
        db=db,
        email=login_data.email,
        password=login_data.password,
        workspace_id=login_data.workspace_id
    )

    # 认证失败
    if access_token is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="邮箱或密码错误，或者当前企业无权访问",
            headers={"WWW-Authenticate": "Bearer"}
        )

    # 认证成功
    return LoginResponse(
        access_token=access_token,
        token_type="bearer"
    )


@router.get(
    "/me",
    response_model=UserInfoResponse,
    summary="获取当前登录用户信息"
)
async def get_me(
    current_user: CurrentUser = Depends(get_current_user)
):
    """
    获取当前登录用户及其所在企业的信息。
    """

    return UserInfoResponse(
        user_id=current_user.user.id,
        email=current_user.user.email,
        display_name=current_user.user.display_name,

        workspace_id=current_user.workspace.id,
        workspace_name=current_user.workspace.name,

        product_role=current_user.member.product_role,
        service_role=current_user.member.service_role,

        department_id=current_user.member.department_id
    )