from datetime import datetime, timezone
from sqlalchemy.ext.asyncio import AsyncSession

from models.ticket import Ticket

from sqlalchemy import select, func, update

async def get_ticket_by_id(
    db: AsyncSession,
    ticket_id: int,
    workspace_id: int
) -> Ticket | None:
    """
    根据工单 ID 和企业 ID 查询工单。

    同时限制 workspace_id，防止跨企业访问工单。
    """

    stmt = select(Ticket).where(
        Ticket.id == ticket_id,
        Ticket.workspace_id == workspace_id
    )

    result = await db.execute(stmt)

    return result.scalar_one_or_none()

async def get_tickets_by_requester(
    db: AsyncSession,
    workspace_id: int,
    requester_id: int,
    offset: int = 0,
    limit: int = 20
) -> list[Ticket]:
    """
    查询指定企业中，指定提交人的工单列表。

    默认按照最近活动时间倒序排列。
    支持分页。
    """

    stmt = (
        select(Ticket)
        .where(
            Ticket.workspace_id == workspace_id,
            Ticket.requester_id == requester_id
        )
        .order_by(
            Ticket.last_activity_at.desc(),
            Ticket.id.desc()
        )
        .offset(offset)
        .limit(limit)
    )

    result = await db.execute(stmt)

    return list(result.scalars().all())


async def create_ticket(
    db: AsyncSession,
    workspace_id: int,
    ticket_no: str,
    thread_id: str,
    requester_id: int,
    subject: str,
    create_key: str,
    request_hash: str,
    category: str | None = None,
    priority: str | None = None,
    department_id: int | None = None,
    assignee_id: int | None = None,
    related_ticket_id: int | None = None,
) -> Ticket:
    """
    创建工单记录。

    注意：
    1. 这里只负责添加工单记录。
    2. 不在 CRUD 层提交事务。
    3. 由 Service 层统一管理 commit / rollback。
    """

    ticket = Ticket(
        workspace_id=workspace_id,
        ticket_no=ticket_no,
        thread_id=thread_id,
        requester_id=requester_id,
        subject=subject,
        category=category,
        priority=priority,
        department_id=department_id,
        assignee_id=assignee_id,
        related_ticket_id=related_ticket_id,
        create_key=create_key,
        request_hash=request_hash,
    )

    db.add(ticket)

    # 将 INSERT 语句发送到数据库，获取自增 ID
    await db.flush()

    return ticket


async def get_ticket_by_create_key(
    db: AsyncSession,
    workspace_id: int,
    requester_id: int,
    create_key: str
) -> Ticket | None:
    """
    根据创建幂等键查询工单。

    用于防止重复创建工单。
    """

    stmt = select(Ticket).where(
        Ticket.workspace_id == workspace_id,
        Ticket.requester_id == requester_id,
        Ticket.create_key == create_key
    )

    result = await db.execute(stmt)

    return result.scalar_one_or_none()


async def count_tickets_by_requester(
    db: AsyncSession,
    workspace_id: int,
    requester_id: int,
) -> int:
    """统计指定企业、指定提交人的工单总数"""

    stmt = (
        select(func.count(Ticket.id))
        .where(
            Ticket.workspace_id == workspace_id,
            Ticket.requester_id == requester_id,
        )
    )

    result = await db.execute(stmt)

    return result.scalar_one()


async def update_ticket_last_activity(
    db: AsyncSession,
    ticket_id: int,
    workspace_id: int,
) -> None:
    """更新工单最近活动时间"""

    current_time = datetime.now(timezone.utc).replace(tzinfo=None)

    stmt = (
        update(Ticket)
        .where(
            Ticket.id == ticket_id,
            Ticket.workspace_id == workspace_id,
        )
        .values(
            last_activity_at=current_time,
            update_time=current_time,
        )
    )

    await db.execute(stmt)


async def update_ticket_triage(
    db: AsyncSession,
    ticket_id: int,
    workspace_id: int,
    category: str,
    priority: str,
) -> Ticket | None:
    """更新工单分类、优先级及分诊状态"""

    stmt = (
        update(Ticket)
        .where(
            Ticket.id == ticket_id,
            Ticket.workspace_id == workspace_id,
            Ticket.status == "NEW",
        )
        .values(
            category=category,
            priority=priority,
            status="TRIAGED",
        )
    )

    await db.execute(stmt)

    return await get_ticket_by_id(
        db=db,
        ticket_id=ticket_id,
        workspace_id=workspace_id,
    )
