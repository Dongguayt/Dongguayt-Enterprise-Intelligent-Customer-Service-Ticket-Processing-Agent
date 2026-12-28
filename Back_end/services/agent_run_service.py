import os

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from crud.agent_run import (
    create_agent_run,
    get_agent_run_by_id,
    get_agent_run_by_message,
    get_active_agent_run,
    get_ticket_for_run_update,
    get_trigger_message,
)

from crud.ticket import get_ticket_by_id

from schemas.agent_run import (
    AgentRunCreateResponse,
    AgentRunDetailResponse,
)


def build_model_config() -> dict:
    """构建当前 Agent 任务使用的模型配置快照"""

    return {
        "llm_model": os.getenv("LLM_MODEL"),
        "embedding_model": os.getenv("EMBEDDING_MODEL"),
        "reranking_model": os.getenv("RERANKING_MODEL"),
        "prompt_version": "v1.0",
        "workflow_version": "v1.0",
        "knowledge_collection": "knowledge_chunks",
    }


async def create_agent_run_service(
    db: AsyncSession,
    workspace_id: int,
    requester_id: int,
    ticket_id: int,
    trigger_message_id: int,
) -> tuple[AgentRunCreateResponse, bool]:
    """
    创建 Agent 执行任务。

    返回：
        AgentRunCreateResponse：任务信息
        bool：是否为本次新创建的任务
    """

    try:
        # 1. 查询并锁定当前工单
        ticket = await get_ticket_for_run_update(
            db=db,
            workspace_id=workspace_id,
            ticket_id=ticket_id,
        )

        # 2. 校验工单是否存在，以及是否属于当前客户
        if ticket is None or ticket.requester_id != requester_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="工单不存在",
            )

        # 3. 查询触发任务的原始消息
        message = await get_trigger_message(
            db=db,
            workspace_id=workspace_id,
            ticket_id=ticket_id,
            message_id=trigger_message_id,
        )

        if message is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="消息不存在",
            )

        # 4. 校验消息发送者及消息可见性
        if (
            message.sender_id != requester_id
            or message.sender_type != "CUSTOMER"
            or message.visibility != "CUSTOMER"
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="无权使用该消息启动 Agent 任务",
            )

        # 5. 校验消息类型
        if message.message_type not in {
            "QUESTION",
            "FOLLOW_UP",
        }:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="当前消息类型不支持启动 Agent 任务",
            )

        # 6. 幂等检查：同一条消息是否已经创建过任务
        existing_run = await get_agent_run_by_message(
            db=db,
            workspace_id=workspace_id,
            ticket_id=ticket_id,
            trigger_message_id=trigger_message_id,
        )

        if existing_run is not None:

            response = AgentRunCreateResponse.model_validate(
                existing_run
            )

            # 结束事务并释放行锁
            await db.commit()

            return response, False

        # 7. 检查工单状态
        if ticket.status == "CLOSED":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="工单已关闭，无法启动新的 Agent 任务",
            )

        # 8. 检查当前工单是否已有活动任务
        active_run = await get_active_agent_run(
            db=db,
            workspace_id=workspace_id,
            ticket_id=ticket_id,
        )

        if active_run is not None:

            if active_run.status == "WAITING_INPUT":
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="当前任务正在等待补充信息，请恢复原任务",
                )

            if active_run.status == "WAITING_REVIEW":
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="当前任务正在等待人工审核",
                )

            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="当前工单已有正在执行的 Agent 任务",
            )

        # 9. 生成模型配置快照
        model_config = build_model_config()

        # 10. 创建 AgentRun
        agent_run = await create_agent_run(
            db=db,
            workspace_id=workspace_id,
            ticket_id=ticket_id,
            trigger_message_id=trigger_message_id,
            model_config=model_config,
        )

        # 11. 构建响应对象
        response = AgentRunCreateResponse.model_validate(
            agent_run
        )

        # 12. 提交事务
        await db.commit()

        return response, True

    except Exception:
        await db.rollback()
        raise


async def get_agent_run_detail_service(
    db: AsyncSession,
    workspace_id: int,
    requester_id: int,
    run_id: int,
) -> AgentRunDetailResponse:
    """查询当前客户有权查看的 Agent 任务详情"""

    # 1. 查询 Agent 任务
    agent_run = await get_agent_run_by_id(
        db=db,
        workspace_id=workspace_id,
        run_id=run_id,
    )

    if agent_run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Agent 任务不存在",
        )

    # 2. 查询任务所属工单
    ticket = await get_ticket_by_id(
        db=db,
        workspace_id=workspace_id,
        ticket_id=agent_run.ticket_id,
    )

    # 3. 校验工单归属
    if ticket is None or ticket.requester_id != requester_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Agent 任务不存在",
        )

    # 4. 返回允许展示的任务信息
    return AgentRunDetailResponse.model_validate(
        agent_run
    )