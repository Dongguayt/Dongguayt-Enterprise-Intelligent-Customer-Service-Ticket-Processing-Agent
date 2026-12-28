from typing import Annotated, Literal, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages


class AgentState(TypedDict, total=False):
    """ServicePilot Agent 工作流共享状态"""

    # ==========================================
    # 1. 当前任务的基础信息
    # ==========================================

    # 企业 ID
    workspace_id: int

    # 当前工单 ID
    ticket_id: int

    # 当前 Agent 任务 ID
    run_id: int

    # 当前工单提交人的企业成员 ID
    requester_id: int

    # 当前输入消息 ID
    message_id: int

    # ==========================================
    # 2. 对话记忆
    # ==========================================

    # 对话消息历史
    messages: Annotated[list[AnyMessage], add_messages]

    # 当前用户问题
    query: str

    # 历史对话摘要
    summary: str

    # ==========================================
    # 3. 已知业务信息
    # ==========================================

    # 当前错误码
    error_code: str | None

    # 错误码修订记录
    error_code_history: list[str]

    # 问题影响范围
    impact_scope: str | None

    # 用户已经尝试过的解决步骤
    attempted_steps: list[str]

    # 当前仍然缺失的信息
    missing_fields: list[str]

    # ==========================================
    # 4. 任务路由
    # ==========================================

    route: Literal[
        "KNOWLEDGE",
        "BUSINESS",
        "DIAGNOSIS",
        "HIGH_RISK",
    ] | None

    # ==========================================
    # 5. 执行预算
    # ==========================================

    # 剩余追问次数
    remaining_clarifications: int

    # 剩余检索改写次数
    remaining_rewrites: int

    # 剩余工具调用次数
    remaining_tool_calls: int

    # ==========================================
    # 6. 执行结果
    # ==========================================

    # 当前任务生成的回答
    answer: str | None

    # 最终使用的知识引用
    citations: list[dict]

    # 是否需要转人工
    need_human: bool