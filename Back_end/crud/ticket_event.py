
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.ticket_event import TicketEvent


async def get_ticket_events(
    db: AsyncSession,
    workspace_id: int,
    ticket_id: int,
    after_id: int = 0,
    limit: int = 20,
) -> list[TicketEvent]:
    """
    查询指定企业、指定工单的事件列表。

    使用 ID 游标分页，按照事件产生顺序排列。
    """

    stmt = (
        select(TicketEvent)
        .where(
            TicketEvent.workspace_id == workspace_id,
            TicketEvent.ticket_id == ticket_id,
            TicketEvent.id > after_id,
        )
        .order_by(TicketEvent.id.asc())
        .limit(limit)
    )

    result = await db.execute(stmt)

    return list(result.scalars().all())


async def create_ticket_event(
    db: AsyncSession,
    workspace_id: int,
    ticket_id: int,
    event_type: str,
    event_key: str,
    actor_id: int | None = None,
    before_data: dict | None = None,
    after_data: dict | None = None,
    reason: str | None = None,
) -> TicketEvent:
    """
    创建工单事件记录。

    注意：
    1. 这里只负责添加事件记录。
    2. 不在 CRUD 层提交事务。
    3. 由 Service 层统一管理 commit / rollback。
    """

    event = TicketEvent(
        workspace_id=workspace_id,
        ticket_id=ticket_id,
        actor_id=actor_id,
        event_type=event_type,
        before_data=before_data,
        after_data=after_data,
        reason=reason,
        event_key=event_key,
    )

    db.add(event)

    # 将 INSERT 发送到数据库，获取自增 ID
    await db.flush()

    return event

