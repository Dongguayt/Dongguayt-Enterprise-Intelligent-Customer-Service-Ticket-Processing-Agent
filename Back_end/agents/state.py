from typing import Annotated, Literal, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages


class AgentState(TypedDict, total=False):
    """智能客服 Agent 工作流状态"""

    # ==================== 基础身份信息 ====================

    workspace_id: int
    ticket_id: int
    run_id: int
    requester_id: int
    # 登录用户 ID
    user_id: int
    message_id: int

    # ==================== 对话记忆 ====================

    messages: Annotated[list[AnyMessage], add_messages]

    # 当前用户输入
    query: str

    # 历史对话压缩摘要
    summary: str

    # ==================== 已知业务信息 ====================

    # 当前有效错误码
    error_code: str | None

    # 错误码修订历史
    error_code_history: list[str]

    # 故障影响范围
    impact_scope: str | None

    # 已尝试的解决方案
    attempted_steps: list[str]

    # 尚需补充的信息
    missing_fields: list[str]

    # ==================== 意图分析 ====================

    # 当前工单问题摘要
    issue_summary: str | None

    # 候选业务类别
    category: Literal[
        "ACCOUNT_LOGIN",
        "ACCOUNT_ACCESS",
        "DATA_IMPORT",
        "API_INTEGRATION",
        "WEBHOOK",
        "BILLING",
        "SECURITY_INCIDENT",
        "SERVICE_AVAILABILITY",
        "GENERAL",
    ] | None

    # 候选优先级
    priority: Literal[
        "P1",
        "P2",
        "P3",
        "P4",
    ] | None

    # 大模型建议的处理路径
    suggested_route: Literal[
        "KNOWLEDGE",
        "BUSINESS",
        "DIAGNOSIS",
        "HIGH_RISK",
    ] | None

    # 大模型建议该路径的原因
    suggested_route_reason: str | None

    # 次要诉求
    secondary_intents: list[str]

    # 模型分析是否失败
    analysis_failed: bool

    # ==================== 最终路由决策 ====================

    # 服务端最终确定的处理路径
    route: Literal[
        "KNOWLEDGE",
        "BUSINESS",
        "DIAGNOSIS",
        "HIGH_RISK",
    ] | None

    # 最终路由决策依据
    route_reason: str | None

    # 当前任务累计识别出的风险信号
    risk_flags: list[str]

    # 是否需要人工参与
    need_human: bool

    # 直接人工交接原因
    handoff_reason: str | None

    # 实际进入的分支节点
    selected_branch: str | None

    # 当前风险标记所属的任务
    risk_run_id: int

    # 是否检测到明显的敏感凭证
    sensitive_data_detected: bool

    # ==================== 执行预算 ====================

    # 剩余追问次数
    remaining_clarifications: int

    # 剩余检索改写次数
    remaining_rewrites: int

    # 剩余工具调用次数
    remaining_tool_calls: int

    # ==================== 知识问答结果 ====================

    # 知识问答子图最终业务结果
    knowledge_outcome: Literal[
        "ANSWERED",
        "NEED_CLARIFICATION",
        "HANDOFF",
    ] | None

    # 需要向客户提出的问题
    clarification_question: str | None

    # 最终证据评估状态
    evidence_status: str | None

    # 证据评估依据
    assessment_reason: str | None

    # 知识检索历史
    retrieval_history: list[dict]

    # ========================================================
    # BUSINESS 业务查询结果
    # ========================================================

    business_outcome: Literal[
        "ANSWERED",
        "PARTIAL",
        "NEED_CLARIFICATION",
        "FORBIDDEN",
        "HANDOFF",
    ] | None

    # 工具执行记录
    tool_history: list[dict]

    # 结构化订阅查询结果
    subscription_result: dict | None

    # 剩余业务决策次数
    remaining_llm_rounds: int

    # ==================== 最终输出 ====================

    # Agent 生成的回答
    answer: str | None

    # 知识引用来源
    citations: list[dict]

    # ========================================================
    # DIAGNOSIS 故障诊断结果
    # ========================================================

    # 当前诊断结果
    diagnosis_outcome: Literal[
        "NEED_CLARIFICATION",
        "WAITING_FEEDBACK",
        "RESOLVED",
        "HANDOFF",
    ] | None

    # 累计故障事实
    diagnosis_facts: dict

    # 诊断证据评估结果
    diagnosis_assessment: dict

    # 历史排查建议
    diagnosis_history: list[dict]

    # 累计知识检索次数
    diagnosis_searches: int

    # 剩余排查建议轮数
    remaining_advice_rounds: int