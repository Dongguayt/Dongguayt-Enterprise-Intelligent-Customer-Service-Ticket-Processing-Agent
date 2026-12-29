from pathlib import Path
from typing import Literal
from contextlib import asynccontextmanager
from collections.abc import AsyncIterator

from langgraph.graph import StateGraph, START, END
from langgraph.graph.state import CompiledStateGraph
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from agents.state import AgentState

from agents.nodes import (
    load_context,
    update_known_info,
    summarize_history,
    precheck_risk,
    analyze_intent,
    decide_route,
    knowledge_node,
    business_node,
    diagnosis_node,
    high_risk_node,
    handoff_node,
)


# ============================================================
# Checkpoint 配置
# ============================================================

BACKEND_DIR = Path(__file__).resolve().parents[1]

CHECKPOINT_DIR = (
    BACKEND_DIR / "data" / "checkpoints"
)

CHECKPOINT_DB_PATH = (
    CHECKPOINT_DIR / "agent_checkpoints.db"
)


# ============================================================
# 条件路由函数
# ============================================================


def route_after_precheck(
    state: AgentState,
) -> Literal["continue", "handoff"]:
    """
    风险预检查后的条件路由。

    明确需要人工交接时，跳过后续大模型调用。
    """

    if state.get("handoff_reason"):
        return "handoff"

    return "continue"


def route_after_decision(
    state: AgentState,
) -> Literal[
    "knowledge",
    "business",
    "diagnosis",
    "high_risk",
    "handoff",
]:
    """
    根据最终路由决策选择业务分支。
    """

    # 直接人工交接优先
    if state.get("handoff_reason"):
        return "handoff"

    route = state.get("route")

    if route == "HIGH_RISK":
        return "high_risk"

    # 出现无法解释的人工处理标记时，保守转人工
    if state.get("need_human", False):
        return "handoff"

    if route == "KNOWLEDGE":
        return "knowledge"

    if route == "BUSINESS":
        return "business"

    if route == "DIAGNOSIS":
        return "diagnosis"

    # 未知路径统一转人工
    return "handoff"


# ============================================================
# 构建 LangGraph 工作流
# ============================================================


def build_agent_graph(
    checkpointer: AsyncSqliteSaver,
) -> CompiledStateGraph:
    """构建智能客服 Agent 工作流"""

    builder = StateGraph(AgentState)

    # --------------------------------------------------------
    # 1. 注册基础记忆节点
    # --------------------------------------------------------

    builder.add_node(
        "load_context",
        load_context,
    )

    builder.add_node(
        "update_known_info",
        update_known_info,
    )

    builder.add_node(
        "summarize_history",
        summarize_history,
    )

    # --------------------------------------------------------
    # 2. 注册意图识别与路由决策节点
    # --------------------------------------------------------

    builder.add_node(
        "precheck_risk",
        precheck_risk,
    )

    builder.add_node(
        "analyze_intent",
        analyze_intent,
    )

    builder.add_node(
        "decide_route",
        decide_route,
    )

    # --------------------------------------------------------
    # 3. 注册业务分支节点
    # --------------------------------------------------------

    builder.add_node(
        "knowledge",
        knowledge_node,
    )

    builder.add_node(
        "business",
        business_node,
    )

    builder.add_node(
        "diagnosis",
        diagnosis_node,
    )

    builder.add_node(
        "high_risk",
        high_risk_node,
    )

    builder.add_node(
        "handoff",
        handoff_node,
    )

    # --------------------------------------------------------
    # 4. 基础执行流程
    # --------------------------------------------------------

    builder.add_edge(
        START,
        "load_context",
    )

    builder.add_edge(
        "load_context",
        "update_known_info",
    )

    builder.add_edge(
        "update_known_info",
        "precheck_risk",
    )

    # --------------------------------------------------------
    # 5. 第一次条件路由：风险预检查
    # --------------------------------------------------------

    builder.add_conditional_edges(
        "precheck_risk",
        route_after_precheck,
        {
            "continue": "summarize_history",
            "handoff": "handoff",
        },
    )

    # --------------------------------------------------------
    # 6. 上下文压缩与意图分析
    # --------------------------------------------------------

    builder.add_edge(
        "summarize_history",
        "analyze_intent",
    )

    builder.add_edge(
        "analyze_intent",
        "decide_route",
    )

    # --------------------------------------------------------
    # 7. 第二次条件路由：业务路径选择
    # --------------------------------------------------------

    builder.add_conditional_edges(
        "decide_route",
        route_after_decision,
        {
            "knowledge": "knowledge",
            "business": "business",
            "diagnosis": "diagnosis",
            "high_risk": "high_risk",
            "handoff": "handoff",
        },
    )

    # --------------------------------------------------------
    # 8. 各业务分支结束
    # --------------------------------------------------------

    builder.add_edge("knowledge", END)
    builder.add_edge("business", END)
    builder.add_edge("diagnosis", END)
    builder.add_edge("high_risk", END)
    builder.add_edge("handoff", END)

    # --------------------------------------------------------
    # 9. 编译工作流
    # --------------------------------------------------------

    return builder.compile(
        checkpointer=checkpointer,
    )


# ============================================================
# 获取 Agent Graph
# ============================================================


@asynccontextmanager
async def get_agent_graph() -> AsyncIterator[CompiledStateGraph]:
    """创建并管理带 SQLite Checkpoint 的 Agent Graph"""

    CHECKPOINT_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    async with AsyncSqliteSaver.from_conn_string(
        str(CHECKPOINT_DB_PATH)
    ) as checkpointer:

        await checkpointer.setup()

        graph = build_agent_graph(
            checkpointer=checkpointer,
        )

        yield graph