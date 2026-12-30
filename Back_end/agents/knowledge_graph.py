from langgraph.graph import START, END, StateGraph
from langgraph.graph.state import CompiledStateGraph

from agents.knowledge_nodes import (
    KnowledgeNodes,
    after_retrieve,
    after_assess,
    after_rewrite,
    clarify,
    finish,
)

from agents.knowledge_state import KnowledgeState
from services.rag_service import RAGService


def build_knowledge_graph(
    rag: RAGService,
) -> CompiledStateGraph:
    """
    构建 Agentic RAG 知识问答子图。

    支持：
    1. 混合检索与重排序。
    2. 知识证据评估。
    3. 查询改写与有限重试。
    4. 客户追问。
    5. 回答生成及引用校验。
    6. 人工交接。
    """

    # ========================================================
    # 1. 初始化节点和工作流
    # ========================================================

    nodes = KnowledgeNodes(rag)

    builder = StateGraph(KnowledgeState)

    # ========================================================
    # 2. 注册业务节点
    # ========================================================

    builder.add_node(
        "retrieve",
        nodes.retrieve,
    )

    builder.add_node(
        "assess",
        nodes.assess,
    )

    builder.add_node(
        "generate",
        nodes.generate,
    )

    builder.add_node(
        "clarify",
        clarify,
    )

    builder.add_node(
        "rewrite_query",
        nodes.rewrite_query,
    )

    builder.add_node(
        "finish",
        finish,
    )

    # ========================================================
    # 3. 设置入口
    # ========================================================

    builder.add_edge(
        START,
        "retrieve",
    )

    # ========================================================
    # 4. 知识检索后的条件路由
    # ========================================================

    builder.add_conditional_edges(
        "retrieve",
        after_retrieve,
    )

    # ========================================================
    # 5. 证据评估后的条件路由
    # ========================================================

    builder.add_conditional_edges(
        "assess",
        after_assess,
    )

    # ========================================================
    # 6. 查询改写后的条件路由
    # ========================================================

    builder.add_conditional_edges(
        "rewrite_query",
        after_rewrite,
    )

    # ========================================================
    # 7. 工作流结束节点
    # ========================================================

    for node in (
        "generate",
        "clarify",
        "finish",
    ):
        builder.add_edge(node, END)

    # ========================================================
    # 8. 编译工作流
    # ========================================================

    return builder.compile(
        checkpointer=False,
    )