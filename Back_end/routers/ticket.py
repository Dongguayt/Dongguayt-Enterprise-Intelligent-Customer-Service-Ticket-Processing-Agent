
from fastapi import APIRouter, Depends, Header, Query, Path
from sqlalchemy.ext.asyncio import AsyncSession

from config.db_config import get_db
from dependencies.auth import get_current_user, CurrentUser,require_service_roles

from schemas.ticket import (
    TicketCreateRequest,
    TicketCreateResponse,
    TicketListResponse,
    TicketTriageRequest,
)

from services.ticket_service import (
    create_ticket_service,
    get_ticket_list_service,
    triage_ticket_service,
)

from schemas.ticket_message import (
    TicketMessageCreateRequest,
    TicketMessageResponse,
    TicketMessageListResponse,
)

from services.ticket_service import (
    append_ticket_message_service,
    get_ticket_messages_service,
)

router = APIRouter(
    prefix="/api/tickets",
    tags=["Tickets"],
)

@router.post(
    "",
    response_model=TicketCreateResponse,
    status_code=201,
    summary="创建工单",
)
async def create_ticket(
    request: TicketCreateRequest,
    idempotency_key: str = Header(
        ...,
        alias="Idempotency-Key",
        min_length=1,
        max_length=96,
    ),
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    """
    创建工单。

    通过 JWT 获取当前用户和企业身份，
    通过 Idempotency-Key 实现请求幂等。
    """

    ticket = await create_ticket_service(
        db=db,
        workspace_id=current_user.workspace.id,
        requester_id=current_user.member.id,
        subject=request.subject,
        body=request.body,
        create_key=idempotency_key,
    )

    return ticket

@router.get(
    "",
    response_model=TicketListResponse,
    summary="获取工单列表",
)
async def get_ticket_list(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    """
    获取当前登录成员提交的工单列表。

    通过 JWT 获取当前企业和成员身份。
    支持分页查询。
    """

    result = await get_ticket_list_service(
        db=db,
        workspace_id=current_user.workspace.id,
        requester_id=current_user.member.id,
        page=page,
        page_size=page_size,
    )

    return result


@router.post(
    "/{ticket_id}/messages",
    response_model=TicketMessageResponse,
    status_code=201,
    summary="追加工单消息",
)
async def append_ticket_message(
    request: TicketMessageCreateRequest,
    ticket_id: int = Path(..., gt=0),
    idempotency_key: str = Header(
        ...,
        alias="Idempotency-Key",
        min_length=1,
        max_length=96,
    ),
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    """客户向已有工单追加消息"""

    message = await append_ticket_message_service(
        db=db,
        workspace_id=current_user.workspace.id,
        requester_id=current_user.member.id,
        ticket_id=ticket_id,
        body=request.body,
        message_key=idempotency_key,
    )

    return message


@router.get(
    "/{ticket_id}/messages",
    response_model=TicketMessageListResponse,
    summary="获取工单消息列表",
)
async def get_ticket_message_list(
    ticket_id: int = Path(..., gt=0),
    after_id: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    """获取当前客户有权查看的工单消息"""

    result = await get_ticket_messages_service(
        db=db,
        workspace_id=current_user.workspace.id,
        requester_id=current_user.member.id,
        ticket_id=ticket_id,
        after_id=after_id,
        limit=limit,
    )

    return result


@router.patch(
    "/{ticket_id}/status",
    response_model=TicketCreateResponse,
    summary="确认工单分诊",
)
async def triage_ticket(
    request: TicketTriageRequest,
    ticket_id: int = Path(..., gt=0),
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(
        require_service_roles("AGENT", "BILLING_REVIEWER")
    ),
):
    """坐席确认工单分类和优先级"""

    ticket = await triage_ticket_service(
        db=db,
        workspace_id=current_user.workspace.id,
        ticket_id=ticket_id,
        actor_id=current_user.member.id,
        category=request.category,
        priority=request.priority,
    )

    return ticket
