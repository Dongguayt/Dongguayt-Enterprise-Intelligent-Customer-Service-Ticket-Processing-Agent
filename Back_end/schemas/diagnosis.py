from enum import StrEnum

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
)


# ============================================================
# 1. 故障影响范围
# ============================================================

class ImpactScope(StrEnum):

    # 单个用户
    SINGLE_USER = "SINGLE_USER"

    # 部分用户
    PARTIAL_USERS = "PARTIAL_USERS"

    # 整个企业
    ENTIRE_WORKSPACE = "ENTIRE_WORKSPACE"

    # 暂不明确
    UNKNOWN = "UNKNOWN"


# ============================================================
# 2. 故障诊断结果状态
# ============================================================

class DiagnosisOutcome(StrEnum):

    # 需要补充故障信息
    NEED_CLARIFICATION = "NEED_CLARIFICATION"

    # 已提供排查建议，等待用户反馈
    WAITING_FEEDBACK = "WAITING_FEEDBACK"

    # 用户确认已解决
    RESOLVED = "RESOLVED"

    # 需要人工接管
    HANDOFF = "HANDOFF"


# ============================================================
# 3. 当前轮次故障事实提取结果
# ============================================================

class DiagnosisExtraction(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    # 故障现象
    symptom: str | None = Field(
        default=None,
        max_length=500,
        description="用户明确描述的故障现象",
    )

    # HTTP 状态码
    http_status: int | None = Field(
        default=None,
        ge=100,
        le=599,
        description="用户明确提供的HTTP状态码",
    )

    # 产品业务错误码
    business_error_code: str | None = Field(
        default=None,
        max_length=64,
        description="用户明确提供的业务错误码，例如API-2003",
    )

    # 故障影响范围
    impact_scope: ImpactScope | None = Field(
        default=None,
        description="当前消息中明确提及的故障影响范围",
    )

    # 受影响人数
    affected_users: int | None = Field(
        default=None,
        ge=1,
        description="用户明确提供的受影响人数",
    )

    # 故障出现时间
    occurred_at: str | None = Field(
        default=None,
        max_length=100,
        description="保留用户描述的故障发生时间",
    )

    # Retry-After 响应头
    retry_after_seconds: int | None = Field(
        default=None,
        ge=0,
        description="用户明确提供的Retry-After等待秒数",
    )

    # 用户已经尝试的解决方法
    attempted_steps: list[str] = Field(
        default_factory=list,
        max_length=20,
        description="当前消息明确提及的已尝试步骤",
    )

    # 是否明确更正之前的错误码
    error_code_corrected: bool = Field(
        default=False,
        description="用户是否明确纠正之前提供的错误码",
    )

    # 是否整个企业无法使用系统
    workspace_unavailable: bool | None = Field(
        default=None,
        description="用户是否明确表示整个企业无法使用系统",
    )

    # 用户是否确认故障已经解决
    resolved: bool | None = Field(
        default=None,
        description="用户是否明确反馈故障解决或仍未解决",
    )

    # 是否明确要求人工客服
    request_human: bool = Field(
        default=False,
        description="用户是否明确要求人工接管",
    )


# ============================================================
# 4. 多轮累计故障事实
# ============================================================

class DiagnosisFacts(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        validate_assignment=True,
    )

    symptom: str | None = None

    http_status: int | None = Field(
        default=None,
        ge=100,
        le=599,
    )

    business_error_code: str | None = None

    impact_scope: ImpactScope = ImpactScope.UNKNOWN

    affected_users: int | None = Field(
        default=None,
        ge=1,
    )

    occurred_at: str | None = None

    retry_after_seconds: int | None = Field(
        default=None,
        ge=0,
    )

    # 累计已尝试步骤
    attempted_steps: list[str] = Field(
        default_factory=list,
    )

    # 历史错误码
    error_code_history: list[str] = Field(
        default_factory=list,
    )

    # 当前是否存在企业级不可用情况
    workspace_unavailable: bool = False

    # 当前故障是否解决
    resolved: bool | None = None