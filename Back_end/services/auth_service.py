from sqlalchemy.ext.asyncio import AsyncSession

from crud.user import get_user_by_email
from crud.workspace_member import get_active_membership

from utils.security import (
    verify_password,
    create_access_token
)


async def authenticate_user(
    db: AsyncSession,
    email: str,
    password: str,
    workspace_id: int
) -> str | None:
    """
    验证用户身份及企业成员关系。

    认证成功：返回 JWT Token。
    认证失败：返回 None。
    """

    # 1. 根据邮箱查询用户
    user = await get_user_by_email(db, email)

    if user is None or not user.is_active:
        return None

    # 2. 验证密码
    if not verify_password(password, user.password_hash):
        return None

    # 3. 查询有效企业成员关系
    membership = await get_active_membership(
        db=db,
        user_id=user.id,
        workspace_id=workspace_id
    )

    if membership is None:
        return None

    # 4. 生成 JWT
    access_token = create_access_token(
        user_id=user.id,
        workspace_id=workspace_id
    )

    return access_token