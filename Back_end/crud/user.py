from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.user import User


async def get_user_by_email(
    db: AsyncSession,
    email: str
) -> User | None:

    result = await db.execute(
        select(User).where(User.email == email)
    )

    return result.scalar_one_or_none()


async def get_active_user_by_id(
    db: AsyncSession,
    user_id: int
) -> User | None:

    result = await db.execute(
        select(User).where(
            User.id == user_id,
            User.is_active.is_(True)
        )
    )

    return result.scalar_one_or_none()