import logging

from datetime import datetime, timezone
from time import perf_counter

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from langgraph.graph.state import CompiledStateGraph
from langchain_core.runnables import RunnableConfig

from agents.graph import get_agent_graph
from agents.state import AgentState

from crud.agent_run import (
    get_agent_run_for_update,
    get_trigger_message,
    update_agent_run_status,
)

from crud.ticket import get_ticket_by_id

from services.sensitive_data_service import (
    SensitiveDataService,
)

logger = logging.getLogger(__name__)


# ============================================================
# 1. 执行 LangGraph 并记录真实执行轨迹
# ============================================================


async def _execute_graph_with_trace(
    graph: CompiledStateGraph,
    input_state: AgentState,
    config: RunnableConfig,
    trace: list[dict],
) -> dict:
    """
    执行 LangGraph 工作流。

    通过 astream 动态记录实际执行的节点，
    完成后从 Checkpoint 中获取完整状态。
    """

    start_time = perf_counter()

    async for event in graph.astream(
        input_state,
        config=config,
        stream_mode="updates",
    ):

        for node_name in event:

            # 跳过 LangGraph 内部事件
            if node_name.startswith("__"):
                continue

            elapsed_ms = int(
                (perf_counter() - start_time) * 1000
            )

            trace.append(
                {
                    "node": node_name,
                    "status": "COMPLETED",
                    "elapsed_ms": elapsed_ms,
                }
            )

    # 获取最终工作流状态
    snapshot = await graph.aget_state(config)

    result = dict(snapshot.values)

    if not result:
        raise RuntimeError("Agent 工作流未返回有效状态")

    # 校验工作流归属
    for field in (
        "workspace_id",
        "ticket_id",
        "requester_id",
        "run_id",
        "message_id",
    ):
        if result.get(field) != input_state[field]:
            raise RuntimeError(
                f"Agent 工作流状态不一致：{field}"
            )

    # Day12 暂时没有中断等待节点
    if snapshot.next:
        raise RuntimeError("Agent 工作流尚未执行完成")

    if not trace:
        raise RuntimeError("Agent 工作流未产生执行轨迹")

    if result.get("selected_branch") != trace[-1]["node"]:
        raise RuntimeError("最终业务分支与执行轨迹不一致")

    return result


# ============================================================
# 2. 构建 AgentRun 分析结果
# ============================================================


def _build_run_analysis(result: dict) -> dict:
    """提取需要持久化到 MySQL 的结构化分析结果"""

    return {
        # 历史对话摘要
        "summary": result.get("summary", ""),

        # 当前工单分析
        "issue_summary": result.get("issue_summary"),
        "category": result.get("category"),
        "priority": result.get("priority"),

        # 已知业务信息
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

        # 模型建议
        "suggested_route": result.get(
            "suggested_route"
        ),

        "suggested_route_reason": result.get(
            "suggested_route_reason"
        ),

        "secondary_intents": result.get(
            "secondary_intents", []
        ),

        "analysis_failed": result.get(
            "analysis_failed", False
        ),

        # 最终路由决策
        "route_reason": result.get("route_reason"),

        "selected_branch": result.get(
            "selected_branch"
        ),

        "risk_flags": result.get("risk_flags", []),

        "need_human": result.get("need_human", False),

        "handoff_reason": result.get(
            "handoff_reason"
        ),

        # 当前剩余执行预算
        "remaining_clarifications": result.get(
            "remaining_clarifications"
        ),

        "remaining_rewrites": result.get(
            "remaining_rewrites"
        ),

        "remaining_tool_calls": result.get(
            "remaining_tool_calls"
        ),
        # ==================== 知识问答 ====================

        "knowledge_outcome": result.get(
            "knowledge_outcome"
        ),

        "clarification_question": result.get(
            "clarification_question"
        ),

        "evidence_status": result.get(
            "evidence_status"
        ),

        "assessment_reason": result.get(
            "assessment_reason"
        ),

        "retrieval_history": result.get(
            "retrieval_history", []
        ),

        # ==================== 业务查询 ====================

        "business_outcome": result.get(
            "business_outcome"
        ),

        "tool_history": result.get(
            "tool_history", []
        ),

        "remaining_llm_rounds": result.get(
            "remaining_llm_rounds"
        ),

        # ====================================================
        # DIAGNOSIS 故障诊断
        # ====================================================

        "diagnosis_outcome": result.get(
            "diagnosis_outcome"
        ),

        "diagnosis_facts": result.get(
            "diagnosis_facts",
            {},
        ),

        "diagnosis_assessment": result.get(
            "diagnosis_assessment",
            {},
        ),

        "diagnosis_history": result.get(
            "diagnosis_history",
            [],
        ),

        "diagnosis_searches": result.get(
            "diagnosis_searches",
            0,
        ),

        "remaining_advice_rounds": result.get(
            "remaining_advice_rounds"
        ),

        # 当前阶段作为内部 AI 建议保存
        "answer": result.get(
            "answer"
        ),
    }


# ============================================================
# 3. 确定 AgentRun 最终状态
# ============================================================


def _resolve_run_status(result: dict) -> str:
    """根据实际执行分支确定任务状态"""

    selected_branch = result.get("selected_branch")

    route = result.get("route")

    need_human = result.get("need_human", False)

    # ========================================================
    # 1. 直接人工交接
    # ========================================================

    if selected_branch == "handoff":

        if route is not None or not need_human:

            raise RuntimeError(
                "人工交接分支状态异常"
            )

        return "HANDED_OFF"

    # ========================================================
    # 2. 高风险操作
    # ========================================================

    if selected_branch == "high_risk":

        if route != "HIGH_RISK" or not need_human:

            raise RuntimeError(
                "高风险分支状态异常"
            )

        # 后续接入审批机制后改为 WAITING_REVIEW
        return "HANDED_OFF"

    # ========================================================
    # 3. 知识问答分支
    # ========================================================

    if selected_branch == "knowledge":

        outcome = result.get("knowledge_outcome")

        if route != "KNOWLEDGE":

            raise RuntimeError(
                "知识分支路由不一致"
            )

        # 3.1 知识问答需要转人工
        if (
            outcome == "HANDOFF"
            and need_human
            and result.get("handoff_reason")
        ):
            return "HANDED_OFF"

        if not need_human:

            # 3.2 已生成有效回答
            if (
                outcome == "ANSWERED"
                and result.get("answer")
                and result.get("citations")
            ):
                return "COMPLETED"

            # 3.3 已生成追问问题
            # Day16 接入 interrupt / resume 后再调整
            if (
                outcome == "NEED_CLARIFICATION"
                and result.get("clarification_question")
            ):
                return "COMPLETED"

        raise RuntimeError(
            "知识分支结果不完整或状态矛盾"
        )

    # ========================================================
    # 4. 其他普通业务路径
    # ========================================================

    # ========================================================
    # 4. BUSINESS 业务查询分支
    # ========================================================

    if selected_branch == "business":

        outcome = result.get(
            "business_outcome"
        )

        reason = result.get(
            "handoff_reason"
        )

        # 校验路由一致性
        if route != "BUSINESS":

            raise RuntimeError(
                "业务查询分支路由不一致"
            )

        # 校验人工处理状态
        if bool(reason) != need_human:

            raise RuntimeError(
                "业务查询人工处理状态异常"
            )

        # 4.1 需要人工继续处理
        if (
            need_human
            and outcome in (
                "HANDOFF",
                "PARTIAL",
            )
        ):

            return "HANDED_OFF"

        if not need_human:

            # 4.2 等待用户补充信息
            if (
                outcome == "NEED_CLARIFICATION"
                and result.get("clarification_question")
            ):

                return "COMPLETED"

            # 4.3 正常完成业务处理
            if (
                outcome in (
                    "ANSWERED",
                    "PARTIAL",
                    "FORBIDDEN",
                )
                and result.get("answer")
            ):

                return "COMPLETED"

        raise RuntimeError(
            "业务查询结果不完整或状态矛盾"
        )

    # ========================================================
    # 5. 其他普通业务路径
    # ========================================================

    expected_routes = {
        "diagnosis": "DIAGNOSIS",
    }

    # ========================================================
    # 5. DIAGNOSIS 故障诊断分支
    # ========================================================

    if selected_branch == "diagnosis":

        outcome = result.get(
            "diagnosis_outcome"
        )

        reason = result.get(
            "handoff_reason"
        )

        # 5.1 校验路由
        if route != "DIAGNOSIS":

            raise RuntimeError(
                "诊断路由不一致"
            )

        # 5.2 需要人工接管
        if (
            outcome == "HANDOFF"
            and need_human
            and reason
        ):

            return "HANDED_OFF"

        # 5.3 校验普通诊断结果
        if (
            need_human
            or reason
            or not result.get("answer")
        ):

            raise RuntimeError(
                "诊断结果不完整或状态矛盾"
            )

        # 5.4 用户确认故障解决
        if outcome == "RESOLVED":

            return "COMPLETED"

        # 5.5 需要用户补充信息
        if (
            outcome == "NEED_CLARIFICATION"
            and result.get(
                "clarification_question"
            )
        ):

            return "COMPLETED"

        # 5.6 已生成排查建议
        if (
            outcome == "WAITING_FEEDBACK"
            and result.get("citations")
        ):

            return "COMPLETED"

        raise RuntimeError(
            "未知诊断结果或缺少必要字段"
        )

    raise RuntimeError(
        f"无法识别的业务分支：{selected_branch}"
    )


# ============================================================
# 4. Agent 任务执行入口
# ============================================================


async def execute_agent_run_service(
    db: AsyncSession,
    workspace_id: int,
    requester_id: int,
    run_id: int,
    user_id: int,
) -> dict:
    """
    执行 Agent 任务。

    第一阶段：获取并锁定任务。
    第二阶段：执行 LangGraph 工作流。
    第三阶段：保存工作流执行结果。
    异常阶段：记录失败状态及已完成的执行轨迹。
    """

    # ========================================================
    # 第一阶段：获取并锁定任务
    # ========================================================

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
        if (
            ticket is None
            or ticket.requester_id != requester_id
        ):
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

        # 6. 校验消息权限
        if (
            message.sender_id != requester_id
            or message.sender_type != "CUSTOMER"
            or message.visibility != "CUSTOMER"
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="无权执行该消息对应的任务",
            )

        # 7. 提取工作流所需数据
        thread_id = ticket.thread_id
        ticket_id = ticket.id
        message_id = message.id
        # 检测原始消息中的敏感凭证
        sensitive_data_detected = (
            SensitiveDataService.contains_secret(
                message.body
            )
        )

        # 在进入 LangGraph 和 Checkpoint 前脱敏
        query = SensitiveDataService.redact(
            message.body
        )

        # 8. 标记任务已被领取
        await update_agent_run_status(
            db=db,
            agent_run=agent_run,
            status="RUNNING",
            current_node="load_context",
        )

        # 提交事务并释放数据库行锁
        await db.commit()

    except Exception:
        await db.rollback()
        raise

    # ========================================================
    # 第二阶段：执行 LangGraph 工作流
    # ========================================================

    start_time = perf_counter()

    # 独立保存执行轨迹，发生异常时仍可读取
    trace: list[dict] = []

    failure_stage = "agent_graph"

    try:

        # 9. 构建 LangGraph 会话配置
        config: RunnableConfig = {
            "configurable": {
                "thread_id": thread_id,
            }
        }

        # 10. 构建当前 AgentRun 输入状态
        input_state: AgentState = {
            # 基础身份信息
            "workspace_id": workspace_id,
            "ticket_id": ticket_id,
            "run_id": run_id,
            "requester_id": requester_id,
            "user_id": user_id,
            "message_id": message_id,

            # 当前用户输入
            "query": query,
            # 是否检测到明显的敏感凭证
            "sensitive_data_detected": sensitive_data_detected,

            # 初始化执行预算
            "remaining_clarifications": 2,
            "remaining_rewrites": 1,
            "remaining_tool_calls": 3,
            "remaining_llm_rounds": 4,

            # 初始化意图分析状态
            "issue_summary": None,
            "category": None,
            "priority": None,
            "suggested_route": None,
            "suggested_route_reason": None,
            "secondary_intents": [],
            "analysis_failed": False,

            # 初始化当前任务路由状态
            "route": None,
            "route_reason": None,
            "risk_run_id": run_id,
            "risk_flags": [],
            "selected_branch": None,
            "need_human": False,
            "handoff_reason": None,

            # 重置当前任务输出
            "answer": None,
            "citations": [],

            # 重置知识问答结果
            "knowledge_outcome": None,
            "clarification_question": None,
            "evidence_status": None,
            "assessment_reason": None,
            "retrieval_history": [],

            # 重置业务查询结果
            "business_outcome": None,
            "subscription_result": None,
            "tool_history": [],

            # 重置本轮诊断输出
            "diagnosis_outcome": None,

            "diagnosis_facts": {},

            "diagnosis_assessment": {},

            "diagnosis_history": [],

            "diagnosis_searches": 0,

            "remaining_advice_rounds": 3,
        }

        # 11. 创建工作流并执行
        async with get_agent_graph() as graph:

            # 获取已有 Checkpoint
            snapshot = await graph.aget_state(config)

            # 校验历史会话归属
            if snapshot.values:

                previous_state = snapshot.values

                if (
                    previous_state.get("workspace_id")
                    != workspace_id

                    or previous_state.get("ticket_id")
                    != ticket_id

                    or previous_state.get("requester_id")
                    != requester_id
                ):
                    raise RuntimeError(
                        "Checkpoint 与当前工单归属不一致"
                    )

            # 执行工作流并动态记录节点轨迹
            result = await _execute_graph_with_trace(
                graph=graph,
                input_state=input_state,
                config=config,
                trace=trace,
            )

        # 12. 计算工作流耗时
        elapsed_ms = int(
            (perf_counter() - start_time) * 1000
        )

        # 13. 解析任务最终状态
        final_status = _resolve_run_status(result)

        # 14. 获取最后实际执行的节点
        final_node = trace[-1]["node"]

        # 15. 获取最终业务路由
        final_route = result.get("route")

        # ====================================================
        # 第三阶段：保存执行结果
        # ====================================================

        failure_stage = "persist_result"

        # 16. 重新查询并锁定任务
        agent_run = await get_agent_run_for_update(
            db=db,
            workspace_id=workspace_id,
            run_id=run_id,
        )

        if agent_run is None:
            raise RuntimeError("Agent 任务记录不存在")

        # 17. 防止其他请求修改当前任务
        if (
            agent_run.status != "RUNNING"
            or agent_run.current_node != "load_context"
        ):
            raise RuntimeError("Agent 任务状态已发生变化")

        # 18. 保存最终业务路由
        agent_run.route = final_route

        # 19. 保存结构化分析结果
        agent_run.analysis = _build_run_analysis(
            result
        )

        # 20. 保存知识问答引用
        # 保存知识问答及业务查询产生的引用证据
        agent_run.evidence = (

            {
                "citations": result.get(
                    "citations",
                    [],
                ),
            }

            if result.get("selected_branch") in (
                "knowledge",
                "business",
                "diagnosis",
            )

            else None
        )

        # 21. 保存实际执行轨迹
        agent_run.trace = trace

        # 22. 累计实际执行时间
        agent_run.active_ms += elapsed_ms

        total_active_ms = agent_run.active_ms

        # 23. 更新任务状态
        await update_agent_run_status(
            db=db,
            agent_run=agent_run,
            status=final_status,
            current_node=final_node,
            finished_at=datetime.now(
                timezone.utc
            ).replace(tzinfo=None),
        )

        # 24. 提交事务
        await db.commit()

        logger.info(
            "AgentRun 执行完成，"
            "run_id=%s，route=%s，status=%s，"
            "current_node=%s，elapsed_ms=%s",
            run_id,
            final_route,
            final_status,
            final_node,
            elapsed_ms,
        )

        # 25. 返回任务执行结果
        return {
            "run_id": run_id,
            "ticket_id": ticket_id,
            "status": final_status,
            "route": final_route,
            "current_node": final_node,
            "active_ms": total_active_ms,
            "need_human": result.get(
                "need_human", False
            ),
        }

    # ========================================================
    # 第四阶段：异常处理
    # ========================================================

    except Exception:

        # 回滚未完成事务
        await db.rollback()

        elapsed_ms = int(
            (perf_counter() - start_time) * 1000
        )

        # 使用独立事务记录失败状态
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

                # 保留失败前已经完成的节点
                agent_run.trace = [
                    *trace,
                    {
                        "node": failure_stage,
                        "status": "FAILED",
                        "elapsed_ms": elapsed_ms,
                    },
                ]

                await update_agent_run_status(
                    db=db,
                    agent_run=agent_run,
                    status="FAILED",
                    current_node=failure_stage,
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