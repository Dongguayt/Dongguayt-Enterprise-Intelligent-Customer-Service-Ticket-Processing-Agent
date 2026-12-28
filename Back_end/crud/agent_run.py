from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.agent_run import AgentRun

from models.ticket import Ticket
from models.ticket_message import TicketMessage


# 活动中的 Agent 任务状态
ACTIVE_RUN_STATUSES = (
    "RUNNING",
    "WAITING_INPUT",
    "WAITING_REVIEW",
)


async def create_agent_run(
    db: AsyncSession,
    workspace_id: int,
    ticket_id: int,
    trigger_message_id: int,
    model_config: dict,
) -> AgentRun:
    """创建 Agent 执行任务"""

    agent_run = AgentRun(
        workspace_id=workspace_id,
        ticket_id=ticket_id,
        trigger_message_id=trigger_message_id,
        status="RUNNING",
        model_config=model_config,
        started_at=datetime.now(
            timezone.utc
        ).replace(tzinfo=None),
    )

    db.add(agent_run)

    await db.flush()

    return agent_run


async def get_agent_run_by_id(
    db: AsyncSession,
    workspace_id: int,
    run_id: int,
) -> AgentRun | None:
    """根据任务 ID 查询 Agent 任务"""

    stmt = select(AgentRun).where(
        AgentRun.id == run_id,
        AgentRun.workspace_id == workspace_id,
    )

    result = await db.execute(stmt)

    return result.scalar_one_or_none()


async def get_agent_run_by_message(
    db: AsyncSession,
    workspace_id: int,
    ticket_id: int,
    trigger_message_id: int,
) -> AgentRun | None:
    """根据触发消息查询已有任务，用于幂等控制"""

    stmt = (
        select(AgentRun)
        .where(
            AgentRun.workspace_id == workspace_id,
            AgentRun.ticket_id == ticket_id,
            AgentRun.trigger_message_id == trigger_message_id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )

    result = await db.execute(stmt)

    return result.scalar_one_or_none()


async def get_active_agent_run(
    db: AsyncSession,
    workspace_id: int,
    ticket_id: int,
) -> AgentRun | None:
    """查询并锁定当前工单的活动任务"""

    stmt = (
        select(AgentRun)
        .where(
            AgentRun.workspace_id == workspace_id,
            AgentRun.ticket_id == ticket_id,
            AgentRun.status.in_(ACTIVE_RUN_STATUSES),
        )
        .order_by(AgentRun.id.desc())
        .limit(1)
        .with_for_update()
        .execution_options(populate_existing=True)
    )

    result = await db.execute(stmt)

    return result.scalar_one_or_none()


async def get_agent_run_for_update(
    db: AsyncSession,
    workspace_id: int,
    run_id: int,
) -> AgentRun | None:
    """查询并锁定 Agent 任务，用于并发更新"""

    stmt = (
        select(AgentRun)
        .where(
            AgentRun.id == run_id,
            AgentRun.workspace_id == workspace_id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )

    result = await db.execute(stmt)

    return result.scalar_one_or_none()


async def update_agent_run_status(
    db: AsyncSession,
    agent_run: AgentRun,
    status: str,
    current_node: str | None,
    pending_event_id: str | None = None,
    finished_at: datetime | None = None,
) -> AgentRun:
    """更新 Agent 任务执行状态"""

    agent_run.status = status
    agent_run.current_node = current_node
    agent_run.pending_event_id = pending_event_id
    agent_run.finished_at = finished_at

    await db.flush()

    return agent_run


async def get_agent_runs_by_ticket(
    db: AsyncSession,
    workspace_id: int,
    ticket_id: int,
    limit: int = 20,
    offset: int = 0,
) -> list[AgentRun]:
    """查询指定工单的历史 Agent 任务"""

    stmt = (
        select(AgentRun)
        .where(
            AgentRun.workspace_id == workspace_id,
            AgentRun.ticket_id == ticket_id,
        )
        .order_by(AgentRun.id.desc())
        .offset(offset)
        .limit(limit)
    )

    result = await db.execute(stmt)

    return list(result.scalars().all())

async def get_ticket_for_run_update(
    db: AsyncSession,
    workspace_id: int,
    ticket_id: int,
) -> Ticket | None:
    """查询并锁定准备启动 Agent 任务的工单"""

    stmt = (
        select(Ticket)
        .where(
            Ticket.id == ticket_id,
            Ticket.workspace_id == workspace_id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )

    result = await db.execute(stmt)

    return result.scalar_one_or_none()


async def get_trigger_message(
    db: AsyncSession,
    workspace_id: int,
    ticket_id: int,
    message_id: int,
) -> TicketMessage | None:
    """查询触发 Agent 任务的原始消息"""

    stmt = select(TicketMessage).where(
        TicketMessage.id == message_id,
        TicketMessage.workspace_id == workspace_id,
        TicketMessage.ticket_id == ticket_id,
    )

    result = await db.execute(stmt)

    return result.scalar_one_or_none()