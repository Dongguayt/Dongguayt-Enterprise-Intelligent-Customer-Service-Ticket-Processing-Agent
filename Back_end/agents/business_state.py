from typing import Annotated, Literal, TypedDict

from langchain_core.messages import AnyMessage

from langgraph.graph.message import add_messages


class BusinessState(TypedDict, total=False):
    """业务查询 Agent 子图状态。"""

    # ========================================================
    # 1. 请求上下文
    # ========================================================

    original_query: str

    user_id: int

    workspace_id: int

    risk_flags: list[str]

    error_code: str | None

    # ========================================================
    # 2. Agent 消息
    # ========================================================

    messages: Annotated[
        list[AnyMessage],
        add_messages,
    ]

    # ========================================================
    # 3. 执行预算
    # ========================================================

    remaining_tool_calls: int

    remaining_llm_rounds: int

    remaining_rewrites: int

    remaining_clarifications: int

    # ========================================================
    # 4. 当前工具调用请求
    # ========================================================

    pending_tool_call: dict | None

    # ========================================================
    # 5. 工具执行记录
    # ========================================================

    executed_signatures: list[str]

    tool_history: list[dict]

    # ========================================================
    # 6. 结构化业务结果
    # ========================================================

    subscription_result: dict | None

    knowledge_results: list[dict]

    # ========================================================
    # 7. 执行控制
    # ========================================================

    next_action: Literal[
        "EXECUTE_TOOL",
        "FINALIZE",
        "FALLBACK",
    ] | None

    fallback_reason: str | None

    # ========================================================
    # 8. 最终输出
    # ========================================================

    business_outcome: Literal[
        "ANSWERED",
        "PARTIAL",
        "NEED_CLARIFICATION",
        "FORBIDDEN",
        "HANDOFF",
    ] | None

    answer: str | None

    citations: list[dict]

    clarification_question: str | None

    handoff_reason: str | None