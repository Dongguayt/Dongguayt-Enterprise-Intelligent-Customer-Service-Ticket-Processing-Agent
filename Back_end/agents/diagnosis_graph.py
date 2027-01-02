import logging

from langgraph.graph import (
    START,
    END,
    StateGraph,
)

from agents.diagnosis_state import (
    DiagnosisState,
)

from agents.diagnosis_nodes import (
    DiagnosisNodes,
    stop,
)


logger = logging.getLogger(__name__)


# ============================================================
# 1. 节点异常保护
# ============================================================

def guard(fn):

    async def wrapped(state):

        try:

            return await fn(state)

        except Exception as exc:

            logger.error(
                "诊断节点执行失败 node=%s error=%s",
                fn.__name__,
                type(exc).__name__,
            )

            return stop(
                fn.__name__.upper()
                + "_FAILED_"
                + type(exc).__name__
            )

    return wrapped


# ============================================================
# 2. 统一条件路由
# ============================================================

def next_route(
    state: DiagnosisState,
) -> str:

    return state["route"]


# ============================================================
# 3. 构建故障诊断子图
# ============================================================

def build_diagnosis_graph(
    llm,
    rag,
):

    nodes = DiagnosisNodes(
        llm=llm,
        rag=rag,
    )

    graph = StateGraph(
        DiagnosisState
    )

    # --------------------------------------------------------
    # 注册节点
    # --------------------------------------------------------

    graph.add_node(
        "prepare",
        guard(nodes.prepare),
    )

    graph.add_node(
        "retrieve",
        guard(nodes.retrieve),
    )

    graph.add_node(
        "assess",
        guard(nodes.assess),
    )

    graph.add_node(
        "rewrite",
        guard(nodes.rewrite),
    )

    graph.add_node(
        "generate",
        guard(nodes.generate),
    )

    # --------------------------------------------------------
    # 入口
    # --------------------------------------------------------

    graph.add_edge(
        START,
        "prepare",
    )

    # --------------------------------------------------------
    # 故障准备后的路由
    # --------------------------------------------------------

    graph.add_conditional_edges(
        "prepare",
        next_route,
        {
            "retrieve": "retrieve",
            "assess": "assess",
            "finish": END,
        },
    )

    # --------------------------------------------------------
    # 知识检索后的路由
    # --------------------------------------------------------

    graph.add_conditional_edges(
        "retrieve",
        next_route,
        {
            "assess": "assess",
            "finish": END,
        },
    )

    # --------------------------------------------------------
    # 证据评估后的路由
    # --------------------------------------------------------

    graph.add_conditional_edges(
        "assess",
        next_route,
        {
            "generate": "generate",
            "rewrite": "rewrite",
            "finish": END,
        },
    )

    # --------------------------------------------------------
    # Query改写后的路由
    # --------------------------------------------------------

    graph.add_conditional_edges(
        "rewrite",
        next_route,
        {
            "retrieve": "retrieve",
            "finish": END,
        },
    )

    # --------------------------------------------------------
    # 建议生成后结束
    # --------------------------------------------------------

    graph.add_edge(
        "generate",
        END,
    )

    return graph.compile()