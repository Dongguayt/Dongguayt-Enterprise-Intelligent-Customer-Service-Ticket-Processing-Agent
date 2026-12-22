from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.workspace_member import WorkspaceMember
from models.workspace import Workspace


async def get_active_membership(
    db: AsyncSession,
    user_id: int,
    workspace_id: int
):

    result = await db.execute(
        select(WorkspaceMember, Workspace)
        .join(
            Workspace,
            WorkspaceMember.workspace_id == Workspace.id
        )
        .where(
            WorkspaceMember.user_id == user_id,
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.status == "ACTIVE",
            Workspace.status == "ACTIVE"
        )
    )

    return result.one_or_none()