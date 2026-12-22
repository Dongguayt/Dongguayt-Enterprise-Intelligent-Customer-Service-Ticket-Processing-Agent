
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.ticket_message import TicketMessage


async def get_ticket_messages(
    db: AsyncSession,
    workspace_id: int,
    ticket_id: int,
    after_id: int = 0,
    limit: int = 20,
    visibility: str | None = None,
) -> list[TicketMessage]:
    """
    查询指定企业、指定工单的消息列表。

    支持 ID 游标分页。

    visibility:
        CUSTOMER：只查询客户可见消息。
        INTERNAL：只查询内部消息。
        None：不限制可见范围，由调用方控制访问权限。
    """

    stmt = select(TicketMessage).where(
        TicketMessage.workspace_id == workspace_id,
        TicketMessage.ticket_id == ticket_id,
        TicketMessage.id > after_id,
    )

    # 根据需要限制消息可见范围
    if visibility is not None:
        stmt = stmt.where(
            TicketMessage.visibility == visibility
        )

    stmt = (
        stmt
        .order_by(TicketMessage.id.asc())
        .limit(limit)
    )

    result = await db.execute(stmt)

    return list(result.scalars().all())


async def create_ticket_message(
    db: AsyncSession,
    workspace_id: int,
    ticket_id: int,
    sender_type: str,
    message_type: str,
    visibility: str,
    body: str,
    message_key: str,
    request_hash: str,
    sender_id: int | None = None,
    citations: dict | list | None = None,
    approval_id: int | None = None,
) -> TicketMessage:
    """
    创建工单消息。

    注意：
    1. 这里只负责添加消息记录。
    2. 不在 CRUD 层提交事务。
    3. 由 Service 层统一管理事务。
    """

    message = TicketMessage(
        workspace_id=workspace_id,
        ticket_id=ticket_id,
        sender_id=sender_id,
        sender_type=sender_type,
        message_type=message_type,
        visibility=visibility,
        body=body,
        citations=citations,
        approval_id=approval_id,
        message_key=message_key,
        request_hash=request_hash,
    )

    db.add(message)

    # 将 INSERT 发送到数据库，获取自增 ID
    await db.flush()

    return message

async def get_ticket_message_by_key(
    db: AsyncSession,
    workspace_id: int,
    ticket_id: int,
    message_key: str,
) -> TicketMessage | None:
    """根据消息幂等键查询消息"""

    stmt = select(TicketMessage).where(
        TicketMessage.workspace_id == workspace_id,
        TicketMessage.ticket_id == ticket_id,
        TicketMessage.message_key == message_key,
    )

    result = await db.execute(stmt)

    return result.scalar_one_or_none()
