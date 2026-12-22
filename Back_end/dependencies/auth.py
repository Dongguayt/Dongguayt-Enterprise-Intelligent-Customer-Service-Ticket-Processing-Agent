from dataclasses import dataclass

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.ext.asyncio import AsyncSession

from config.db_config import get_db

from crud.user import get_active_user_by_id
from crud.workspace_member import get_active_membership

from models.user import User
from models.workspace import Workspace
from models.workspace_member import WorkspaceMember

from utils.security import decode_access_token


# ==========================================
# 1. HTTP Bearer Token
# ==========================================

bearer_scheme = HTTPBearer(auto_error=False)


# ==========================================
# 2. 当前用户认证上下文
# ==========================================

@dataclass
class CurrentUser:
    user: User
    workspace: Workspace
    member: WorkspaceMember


# ==========================================
# 3. 获取当前登录用户
# ==========================================

async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db)
) -> CurrentUser:

    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="身份认证失败，请重新登录",
        headers={"WWW-Authenticate": "Bearer"},
    )

    # 1. 检查是否携带 Token
    if credentials is None:
        raise credentials_exception

    # 从 HTTP Authorization 请求头中提取 JWT
    token = credentials.credentials

    # 2. 验证 JWT
    try:
        payload = decode_access_token(token)

        user_id = int(payload.get("sub"))
        workspace_id = int(payload.get("workspace_id"))

    except (jwt.InvalidTokenError, ValueError, TypeError):
        raise credentials_exception

    # 3. 查询当前有效用户
    user = await get_active_user_by_id(
        db=db,
        user_id=user_id
    )

    if user is None:
        raise credentials_exception

    # 4. 查询当前有效企业成员关系
    membership = await get_active_membership(
        db=db,
        user_id=user_id,
        workspace_id=workspace_id
    )

    if membership is None:
        raise credentials_exception

    # 5. 获取成员关系和企业对象
    member, workspace = membership

    # 6. 返回完整认证上下文
    return CurrentUser(
        user=user,
        workspace=workspace,
        member=member
    )


def require_service_roles(*allowed_roles: str):
    """
    ServicePilot 服务角色权限校验依赖。

    只有指定角色才能访问对应接口。
    """

    async def role_checker(
        current_user: CurrentUser = Depends(get_current_user),
    ) -> CurrentUser:

        if current_user.member.service_role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="当前角色没有执行此操作的权限",
            )

        return current_user

    return role_checker
