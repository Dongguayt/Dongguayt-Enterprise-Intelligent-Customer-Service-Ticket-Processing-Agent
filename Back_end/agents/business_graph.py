from langgraph.graph import START, END, StateGraph
from langgraph.graph.state import CompiledStateGraph

from agents.business_state import BusinessState

from agents.business_nodes import (
    BusinessNodes,
    initialize,
    finalize,
    fallback,
)


# ============================================================
# 1. 工具决策后的条件路由
# ============================================================

def after_decide(
    state: BusinessState,
) -> str:

    return {
        "EXECUTE_TOOL": "execute_tool",
        "FINALIZE": "finalize",
    }.get(
        state.get("next_action"),
        "fallback",
    )


# ============================================================
# 2. 工具执行后的条件路由
# ============================================================

def after_execute(
    state: BusinessState,
) -> str:

    # 工具执行过程中发生异常
    if state.get("next_action") is not None:

        return "fallback"

    # 工具正常执行完成，继续交给大模型决策
    return "decide_tool"


# ============================================================
# 3. 构建 BUSINESS Agent 子图
# ============================================================

def build_business_graph(
    llm,
    knowledge_graph,
) -> CompiledStateGraph:

    # --------------------------------------------------------
    # Step 1：依赖注入
    # --------------------------------------------------------

    nodes = BusinessNodes(
        llm=llm,
        graph=knowledge_graph,
    )

    # --------------------------------------------------------
    # Step 2：创建状态图
    # --------------------------------------------------------

    builder = StateGraph(BusinessState)

    # --------------------------------------------------------
    # Step 3：注册节点
    # --------------------------------------------------------

    builder.add_node(
        "initialize",
        initialize,
    )

    builder.add_node(
        "decide_tool",
        nodes.decide_tool,
    )

    builder.add_node(
        "execute_tool",
        nodes.execute_tool,
    )

    builder.add_node(
        "finalize",
        finalize,
    )

    builder.add_node(
        "fallback",
        fallback,
    )

    # --------------------------------------------------------
    # Step 4：固定执行路径
    # --------------------------------------------------------

    builder.add_edge(
        START,
        "initialize",
    )

    builder.add_edge(
        "initialize",
        "decide_tool",
    )

    # --------------------------------------------------------
    # Step 5：工具决策后的条件路由
    # --------------------------------------------------------

    builder.add_conditional_edges(
        "decide_tool",
        after_decide,
        [
            "execute_tool",
            "finalize",
            "fallback",
        ],
    )

    # --------------------------------------------------------
    # Step 6：工具执行后的条件路由
    # --------------------------------------------------------

    builder.add_conditional_edges(
        "execute_tool",
        after_execute,
        [
            "decide_tool",
            "fallback",
        ],
    )

    # --------------------------------------------------------
    # Step 7：结束节点
    # --------------------------------------------------------

    builder.add_edge(
        "finalize",
        END,
    )

    builder.add_edge(
        "fallback",
        END,
    )

    # --------------------------------------------------------
    # Step 8：编译子图
    # --------------------------------------------------------

    return builder.compile(
        checkpointer=False,
    )