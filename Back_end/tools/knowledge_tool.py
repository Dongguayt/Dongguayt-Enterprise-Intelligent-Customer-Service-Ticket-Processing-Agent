from langchain_core.tools import BaseTool, tool

from pydantic import BaseModel, ConfigDict, Field

from agents.knowledge_state import KnowledgeState

from tools.context import ToolContext


# ============================================================
# 1. 知识库工具输入参数
# ============================================================

class KnowledgeSearchArgs(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    query: str = Field(
        min_length=1,
        max_length=500,
        description="需要查询的具体产品知识问题",
    )


# ============================================================
# 2. 创建知识库查询工具
# ============================================================

def build_knowledge_tool(
    ctx: ToolContext,
) -> BaseTool:

    graph = ctx.knowledge_graph

    if graph is None:
        raise ValueError("知识问答子图尚未初始化")

    @tool(
        "search_knowledge",
        args_schema=KnowledgeSearchArgs,
    )
    async def search_knowledge(
        query: str,
    ) -> dict:
        """
        查询客户可见的产品知识库。

        适用场景：
        - 产品功能和使用方法
        - 不同套餐的功能、权益和限制
        - 产品规则、数据保留政策
        - 常见问题及解决方案
        - 错误码及相关说明

        如果问题依赖当前企业的实际套餐，
        应先查询企业订阅信息。

        如果没有权限获取当前套餐，
        可以查询所有公开套餐的相关规则，
        但不得推测用户实际使用的套餐。

        不用于查询企业实时订阅数据，
        不执行退款、取消订阅或权限变更操作。
        """

        # ----------------------------------------------------
        # Step 1：初始化知识问答子图状态
        # ----------------------------------------------------

        initial: KnowledgeState = {
            "original_query": query,
            "retrieval_query": query,

            "knowledge_workspace_id": 0,
            "visibility": "CUSTOMER",

            "risk_flags": list(ctx.risk_flags),
            "error_code": ctx.error_code,

            "rewrite_enabled": True,

            "remaining_rewrites": (
                ctx.remaining_rewrites
            ),

            "remaining_clarifications": (
                ctx.remaining_clarifications
            ),

            "retrieval_count": 0,
            "rewrite_history": [],
            "retrieval_history": [],

            "context": "",
            "candidate_citations": [],
            "citations": [],

            "has_evidence": False,
            "evidence_status": None,
            "assessment_reason": None,

            "supporting_refs": [],
            "missing_fields": [],

            "knowledge_outcome": None,
            "answer": None,
            "clarification_question": None,
            "handoff_reason": None,
        }

        # ----------------------------------------------------
        # Step 2：执行知识问答子图
        # ----------------------------------------------------

        result = await graph.ainvoke(initial)

        # ----------------------------------------------------
        # Step 3：同步剩余执行预算
        # ----------------------------------------------------

        ctx.remaining_rewrites = result[
            "remaining_rewrites"
        ]

        ctx.remaining_clarifications = result[
            "remaining_clarifications"
        ]

        # ----------------------------------------------------
        # Step 4：返回工具执行结果
        # ----------------------------------------------------

        outcome = result.get("knowledge_outcome")

        if outcome == "ANSWERED":

            return {
                "status": "ANSWERED",
                "answer": result.get("answer"),
                "citations": result.get("citations", []),
            }

        if outcome == "NEED_CLARIFICATION":

            return {
                "status": "NEED_CLARIFICATION",
                "clarification_question": result.get(
                    "clarification_question"
                ),
            }

        return {
            "status": "HANDOFF",
            "answer": None,
            "citations": [],
        }

    return search_knowledge