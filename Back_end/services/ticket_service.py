
import hashlib
import json
from uuid import uuid4
from math import ceil

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.exc import IntegrityError

from crud.ticket import (
    create_ticket,
    get_ticket_by_create_key,
    count_tickets_by_requester,
    get_tickets_by_requester,
    get_ticket_by_id,
    update_ticket_last_activity,
    update_ticket_triage,
)
from crud.ticket_message import create_ticket_message, get_ticket_message_by_key, get_ticket_messages
from crud.ticket_event import create_ticket_event

async def create_ticket_service(
    db: AsyncSession,
    workspace_id: int,
    requester_id: int,
    subject: str,
    body: str,
    create_key: str,
):
    """
    创建工单及其第一条消息、CREATED 事件。

    由 Service 统一管理数据库事务。
    """

    # 1. 计算请求内容摘要
    request_data = {
        "subject": subject,
        "body": body,
    }

    request_hash = hashlib.sha256(
        json.dumps(
            request_data,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()

    # 2. 检查是否重复提交
    existing_ticket = await get_ticket_by_create_key(
        db=db,
        workspace_id=workspace_id,
        requester_id=requester_id,
        create_key=create_key,
    )

    if existing_ticket is not None:

        # 相同幂等键，但请求内容不同
        if existing_ticket.request_hash != request_hash:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="幂等键已被其他请求使用",
            )

        # 相同请求，直接返回原工单
        return existing_ticket

    try:
        # 3. 生成工单编号和线程 ID
        ticket_no = f"SP-{uuid4().hex[:12].upper()}"
        thread_id = uuid4().hex

        # 4. 创建工单
        ticket = await create_ticket(
            db=db,
            workspace_id=workspace_id,
            ticket_no=ticket_no,
            thread_id=thread_id,
            requester_id=requester_id,
            subject=subject,
            create_key=create_key,
            request_hash=request_hash,
        )

        # 5. 创建第一条客户消息
        await create_ticket_message(
            db=db,
            workspace_id=workspace_id,
            ticket_id=ticket.id,
            sender_id=requester_id,
            sender_type="CUSTOMER",
            message_type="QUESTION",
            visibility="CUSTOMER",
            body=body,
            message_key=f"initial-{thread_id}",
            request_hash=request_hash,
        )

        # 6. 创建工单创建事件
        await create_ticket_event(
            db=db,
            workspace_id=workspace_id,
            ticket_id=ticket.id,
            actor_id=requester_id,
            event_type="CREATED",
            after_data={
                "status": "NEW",
                "subject": subject,
            },
            reason="客户提交工单",
            event_key=f"created-{thread_id}",
        )

        # 7. 统一提交事务
        await db.commit()

        # 8. 刷新 ORM 对象，重新获取数据库中的最新字段
        await db.refresh(ticket)

        # 9. 返回工单
        return ticket


    except IntegrityError:
        await db.rollback()

        # 查询是否是并发请求创建了相同工单
        existing_ticket = await get_ticket_by_create_key(
            db=db,
            workspace_id=workspace_id,
            requester_id=requester_id,
            create_key=create_key,
        )
        if existing_ticket is not None:
            if existing_ticket.request_hash != request_hash:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="幂等键已被其他请求使用",
                )
            return existing_ticket

        # 如果不存在相同幂等键的工单，
        # 说明可能是其他数据库约束发生冲突。
        raise

    except Exception:
        await db.rollback()
        raise


async def get_ticket_list_service(
    db: AsyncSession,
    workspace_id: int,
    requester_id: int,
    page: int = 1,
    page_size: int = 20,
):
    """获取当前成员的工单分页列表"""

    # 1. 计算分页偏移量
    offset = (page - 1) * page_size

    # 2. 查询当前页工单
    tickets = await get_tickets_by_requester(
        db=db,
        workspace_id=workspace_id,
        requester_id=requester_id,
        offset=offset,
        limit=page_size,
    )

    # 3. 查询符合条件的工单总数
    total = await count_tickets_by_requester(
        db=db,
        workspace_id=workspace_id,
        requester_id=requester_id,
    )

    # 4. 计算总页数
    total_pages = ceil(total / page_size) if total > 0 else 0

    # 5. 组装分页响应
    return {
        "items": tickets,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
    }


async def append_ticket_message_service(
    db: AsyncSession,
    workspace_id: int,
    requester_id: int,
    ticket_id: int,
    body: str,
    message_key: str,
):
    """客户向已有工单追加消息"""

    # 1. 计算消息请求摘要
    request_hash = hashlib.sha256(
        json.dumps(
            {"body": body},
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()

    # 2. 检查工单是否存在且属于当前企业
    ticket = await get_ticket_by_id(
        db=db,
        ticket_id=ticket_id,
        workspace_id=workspace_id,
    )

    if ticket is None or ticket.requester_id != requester_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="工单不存在",
        )

    # 3. 检查消息幂等键
    existing_message = await get_ticket_message_by_key(
        db=db,
        workspace_id=workspace_id,
        ticket_id=ticket_id,
        message_key=message_key,
    )

    if existing_message is not None:
        if existing_message.request_hash != request_hash:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="消息幂等键已被其他请求使用",
            )

        return existing_message

    try:
        # 4. 创建客户消息
        message = await create_ticket_message(
            db=db,
            workspace_id=workspace_id,
            ticket_id=ticket_id,
            sender_id=requester_id,
            sender_type="CUSTOMER",
            message_type="QUESTION",
            visibility="CUSTOMER",
            body=body,
            message_key=message_key,
            request_hash=request_hash,
        )

        # 5. 更新工单最近活动时间
        await update_ticket_last_activity(
            db=db,
            ticket_id=ticket_id,
            workspace_id=workspace_id,
        )

        # 6. 创建消息追加事件
        await create_ticket_event(
            db=db,
            workspace_id=workspace_id,
            ticket_id=ticket_id,
            actor_id=requester_id,
            event_type="MESSAGE_ADDED",
            after_data={
                "message_id": message.id,
                "sender_type": "CUSTOMER",
            },
            reason="客户追加工单消息",
            event_key=f"message-{message_key}",
        )

        # 7. 提交事务
        await db.commit()

        # 8. 刷新消息对象
        await db.refresh(message)

        return message

    except Exception:
        await db.rollback()
        raise


async def get_ticket_messages_service(
    db: AsyncSession,
    workspace_id: int,
    requester_id: int,
    ticket_id: int,
    after_id: int = 0,
    limit: int = 20,
):
    """获取当前客户有权查看的工单消息"""

    # 1. 检查工单权限
    ticket = await get_ticket_by_id(
        db=db,
        ticket_id=ticket_id,
        workspace_id=workspace_id,
    )

    if ticket is None or ticket.requester_id != requester_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="工单不存在",
        )

    # 2. 多查询一条，用于判断是否还有下一页
    messages = await get_ticket_messages(
        db=db,
        workspace_id=workspace_id,
        ticket_id=ticket_id,
        after_id=after_id,
        limit=limit + 1,
        visibility="CUSTOMER",
    )

    # 3. 判断是否还有更多消息
    has_more = len(messages) > limit

    # 4. 只保留当前页
    messages = messages[:limit]

    # 5. 计算下一页游标
    next_after_id = (
        messages[-1].id
        if has_more and messages
        else None
    )

    # 6. 组装响应
    return {
        "items": messages,
        "next_after_id": next_after_id,
        "has_more": has_more,
    }

async def triage_ticket_service(
    db: AsyncSession,
    workspace_id: int,
    ticket_id: int,
    actor_id: int,
    category: str,
    priority: str,
):
    """坐席确认工单分类和优先级"""

    # 1. 查询工单
    ticket = await get_ticket_by_id(
        db=db,
        ticket_id=ticket_id,
        workspace_id=workspace_id,
    )

    if ticket is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="工单不存在",
        )

    # 2. 检查工单状态
    if ticket.status != "NEW":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="只有 NEW 状态的工单才能进行分诊",
        )

    # 3. 保存变更前的数据
    before_data = {
        "status": ticket.status,
        "category": ticket.category,
        "priority": ticket.priority,
    }

    try:
        # 4. 更新工单
        updated_ticket = await update_ticket_triage(
            db=db,
            ticket_id=ticket_id,
            workspace_id=workspace_id,
            category=category,
            priority=priority,
        )

        if updated_ticket is None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="工单状态已发生变化，请刷新后重试",
            )

        # 5. 创建分诊事件
        await create_ticket_event(
            db=db,
            workspace_id=workspace_id,
            ticket_id=ticket_id,
            actor_id=actor_id,
            event_type="TRIAGED",
            before_data=before_data,
            after_data={
                "status": "TRIAGED",
                "category": category,
                "priority": priority,
            },
            reason="坐席确认工单分类和优先级",
            event_key=f"triaged-{ticket_id}",
        )

        # 6. 提交事务
        await db.commit()

        # 7. 刷新工单
        await db.refresh(updated_ticket)

        return updated_ticket

    except Exception:
        await db.rollback()
        raise

