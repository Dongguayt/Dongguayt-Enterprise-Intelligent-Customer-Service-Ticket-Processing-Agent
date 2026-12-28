import logging
import time

from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from agents.graph import get_agent_graph
from agents.state import AgentState

from crud.agent_run import (
    get_agent_run_for_update,
    get_trigger_message,
    update_agent_run_status,
)

from crud.ticket import get_ticket_by_id


logger = logging.getLogger(__name__)


async def execute_agent_run_service(
    db: AsyncSession,
    workspace_id: int,
    requester_id: int,
    run_id: int,
) -> dict:
    """
    执行 Agent 任务。

    1. 查询并校验 AgentRun。
    2. 获取当前工单及触发消息。
    3. 构建 LangGraph 输入状态。
    4. 执行 LangGraph 工作流。
    5. 更新任务状态及执行结果。
    """

    # ==========================================
    # 第一阶段：获取并锁定任务
    # ==========================================

    try:

        # 1. 查询并锁定 AgentRun
        agent_run = await get_agent_run_for_update(
            db=db,
            workspace_id=workspace_id,
            run_id=run_id,
        )

        if agent_run is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Agent 任务不存在",
            )

        # 2. 查询任务关联的工单
        ticket = await get_ticket_by_id(
            db=db,
            workspace_id=workspace_id,
            ticket_id=agent_run.ticket_id,
        )

        # 3. 校验工单归属
        if ticket is None or ticket.requester_id != requester_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="工单不存在",
            )

        # 4. 检查任务是否允许首次执行
        if (
            agent_run.status != "RUNNING"
            or agent_run.current_node is not None
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="当前任务已经执行或正在执行",
            )

        # 5. 查询触发任务的消息
        message = await get_trigger_message(
            db=db,
            workspace_id=workspace_id,
            ticket_id=agent_run.ticket_id,
            message_id=agent_run.trigger_message_id,
        )

        if message is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="触发消息不存在",
            )

        # 6. 再次校验消息权限
        if (
            message.sender_id != requester_id
            or message.sender_type != "CUSTOMER"
            or message.visibility != "CUSTOMER"
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="无权执行该消息对应的任务",
            )

        # 7. 提取所需数据
        thread_id = ticket.thread_id
        ticket_id = ticket.id
        message_id = message.id
        query = message.body

        # 8. 标记任务已经被领取执行
        await update_agent_run_status(
            db=db,
            agent_run=agent_run,
            status="RUNNING",
            current_node="load_context",
        )

        # 提交事务，释放数据库行锁
        await db.commit()

    except Exception:
        await db.rollback()
        raise

    # ==========================================
    # 第二阶段：执行 LangGraph 工作流
    # ==========================================

    start_time = time.perf_counter()

    try:

        # 9. 构建 LangGraph 线程配置
        config = {
            "configurable": {
                "thread_id": thread_id,
            }
        }

        # 10. 构建当前任务输入状态
        input_state: AgentState = {
            "workspace_id": workspace_id,
            "ticket_id": ticket_id,
            "run_id": run_id,
            "requester_id": requester_id,
            "message_id": message_id,
            "query": query,

            # 初始化当前任务的执行预算
            "remaining_clarifications": 2,
            "remaining_rewrites": 2,
            "remaining_tool_calls": 5,

            # 重置上一任务的输出信息
            "route": None,
            "answer": None,
            "citations": [],
            "need_human": False,
        }

        # 11. 创建工作流
        async with get_agent_graph() as graph:

            # 获取已有的 Checkpoint
            snapshot = await graph.aget_state(config)

            # 校验历史状态与当前工单的归属
            if snapshot.values:

                previous_state = snapshot.values

                if (
                    previous_state.get("workspace_id") != workspace_id
                    or previous_state.get("ticket_id") != ticket_id
                    or previous_state.get("requester_id") != requester_id
                ):
                    raise RuntimeError(
                        "Checkpoint 与当前工单归属不一致"
                    )

            # 执行 LangGraph
            result = await graph.ainvoke(
                input_state,
                config=config,
            )

        # 12. 计算实际执行时间
        elapsed_ms = int(
            (time.perf_counter() - start_time) * 1000
        )

        # ==========================================
        # 第三阶段：保存执行结果
        # ==========================================

        # 13. 重新查询并锁定任务
        agent_run = await get_agent_run_for_update(
            db=db,
            workspace_id=workspace_id,
            run_id=run_id,
        )

        if agent_run is None:
            raise RuntimeError("Agent 任务记录不存在")

        if (
            agent_run.status != "RUNNING"
            or agent_run.current_node != "load_context"
        ):
            raise RuntimeError("Agent 任务状态已发生变化")

        # 14. 保存结构化分析结果
        agent_run.analysis = {
            "error_code": result.get("error_code"),
            "error_code_history": result.get(
                "error_code_history", []
            ),
            "impact_scope": result.get("impact_scope"),
            "attempted_steps": result.get(
                "attempted_steps", []
            ),
            "missing_fields": result.get(
                "missing_fields", []
            ),
            "summary": result.get("summary", ""),
        }

        # 15. 保存执行轨迹
        agent_run.trace = [
            {
                "node": "load_context",
                "status": "COMPLETED",
            },
            {
                "node": "update_known_info",
                "status": "COMPLETED",
            },
            {
                "node": "summarize_history",
                "status": "COMPLETED",
            },
        ]

        # 16. 累计实际运行时间
        agent_run.active_ms += elapsed_ms

        # 17. 更新任务状态
        await update_agent_run_status(
            db=db,
            agent_run=agent_run,
            status="COMPLETED",
            current_node="summarize_history",
            finished_at=datetime.now(
                timezone.utc
            ).replace(tzinfo=None),
        )

        # 18. 提交执行结果
        await db.commit()

        logger.info(
            "AgentRun 执行完成，run_id=%s，elapsed_ms=%s",
            run_id,
            elapsed_ms,
        )

        return {
            "run_id": run_id,
            "ticket_id": ticket_id,
            "status": "COMPLETED",
            "active_ms": elapsed_ms,
        }

    except Exception:

        # 回滚当前未完成的数据库事务
        await db.rollback()

        elapsed_ms = int(
            (time.perf_counter() - start_time) * 1000
        )

        # 独立事务记录失败状态
        try:

            agent_run = await get_agent_run_for_update(
                db=db,
                workspace_id=workspace_id,
                run_id=run_id,
            )

            if (
                agent_run is not None
                and agent_run.status == "RUNNING"
                and agent_run.current_node == "load_context"
            ):

                agent_run.active_ms += elapsed_ms

                agent_run.trace = [
                    {
                        "node": "agent_graph",
                        "status": "FAILED",
                        "elapsed_ms": elapsed_ms,
                    }
                ]

                await update_agent_run_status(
                    db=db,
                    agent_run=agent_run,
                    status="FAILED",
                    current_node="agent_graph",
                    finished_at=datetime.now(
                        timezone.utc
                    ).replace(tzinfo=None),
                )

            await db.commit()

        except Exception:
            await db.rollback()

            logger.exception(
                "AgentRun 失败状态写入异常，run_id=%s",
                run_id,
            )

        logger.exception(
            "AgentRun 执行失败，run_id=%s",
            run_id,
        )

        raise