from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.workspace import Workspace


async def get_active_workspace_by_id(
    db: AsyncSession,
    workspace_id: int
) -> Workspace | None:
    """
    根据企业 ID 查询启用状态的企业。
    """

    result = await db.execute(
        select(Workspace).where(
            Workspace.id == workspace_id,
            Workspace.status == "ACTIVE"
        )
    )

    return result.scalar_one_or_none()