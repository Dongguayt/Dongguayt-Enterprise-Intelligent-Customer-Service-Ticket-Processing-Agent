from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class TicketCategory(StrEnum):
    """工单业务类别"""

    ACCOUNT_LOGIN = "ACCOUNT_LOGIN"
    ACCOUNT_ACCESS = "ACCOUNT_ACCESS"
    DATA_IMPORT = "DATA_IMPORT"
    API_INTEGRATION = "API_INTEGRATION"
    WEBHOOK = "WEBHOOK"
    BILLING = "BILLING"
    SECURITY_INCIDENT = "SECURITY_INCIDENT"
    SERVICE_AVAILABILITY = "SERVICE_AVAILABILITY"
    GENERAL = "GENERAL"


class TicketPriority(StrEnum):
    """工单候选优先级"""

    P1 = "P1"
    P2 = "P2"
    P3 = "P3"
    P4 = "P4"


class AgentRoute(StrEnum):
    """Agent 任务处理路径"""

    KNOWLEDGE = "KNOWLEDGE"
    BUSINESS = "BUSINESS"
    DIAGNOSIS = "DIAGNOSIS"
    HIGH_RISK = "HIGH_RISK"


class RiskFlag(StrEnum):
    """风险信号"""

    HUMAN_REQUESTED = "HUMAN_REQUESTED"
    TOKEN_LEAK = "TOKEN_LEAK"
    DATA_LEAK = "DATA_LEAK"
    SECURITY_RISK = "SECURITY_RISK"
    SERVICE_OUTAGE = "SERVICE_OUTAGE"
    LARGE_SCALE_IMPACT = "LARGE_SCALE_IMPACT"
    REPEATED_FAILURE = "REPEATED_FAILURE"

    REFUND = "REFUND"
    CANCEL_SUBSCRIPTION = "CANCEL_SUBSCRIPTION"
    PERMISSION_CHANGE = "PERMISSION_CHANGE"
    OTHER_HIGH_RISK = "OTHER_HIGH_RISK"


class AgentAnalysis(BaseModel):
    """大模型对当前工单的结构化分析结果"""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    summary: str = Field(
        ...,
        min_length=1,
        max_length=500,
        description="当前用户问题的简要概括",
    )

    category: TicketCategory = Field(
        ...,
        description="工单的主要业务类别",
    )

    priority: TicketPriority = Field(
        ...,
        description="建议的工单优先级",
    )

    route: AgentRoute = Field(
        ...,
        description="建议的任务处理路径",
    )

    impact_scope: str | None = Field(
        ...,
        max_length=200,
        description="用户明确描述的影响范围，未知时返回 null",
    )

    error_code: str | None = Field(
        ...,
        max_length=100,
        description="当前有效错误码，未知时返回 null",
    )

    missing_fields: list[str] = Field(
        ...,
        max_length=10,
        description="处理当前问题仍然缺少的必要信息，无缺失时返回空列表",
    )

    risk_flags: list[RiskFlag] = Field(
        ...,
        description="识别出的风险信号，无风险时返回空列表",
    )

    secondary_intents: list[str] = Field(
        ...,
        max_length=5,
        description="用户同时提出的次要诉求，没有时返回空列表",
    )

    route_reason: str = Field(
        ...,
        min_length=1,
        max_length=300,
        description="建议该处理路径的简短业务依据",
    )