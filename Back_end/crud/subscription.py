from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.subscription import Subscription


async def get_subscription_by_workspace_id(
    db: AsyncSession,
    workspace_id: int,
) -> Subscription | None:
    """
    根据工作空间 ID 查询当前订阅信息。
    """

    result = await db.execute(
        select(Subscription)
        .where(
            Subscription.workspace_id == workspace_id
        )
    )

    return result.scalar_one_or_none()