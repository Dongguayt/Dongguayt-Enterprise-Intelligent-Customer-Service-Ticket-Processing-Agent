from enum import StrEnum

from typing import Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    model_validator,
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
# 故障诊断下一步动作
# ============================================================

class DiagnosisAction(StrEnum):

    # 追问用户
    ASK = "ASK"

    # 获取诊断知识证据
    RETRIEVE = "RETRIEVE"

    # 改写检索问题
    REWRITE = "REWRITE"

    # 生成排查建议
    GENERATE = "GENERATE"

    # 故障已经解决
    RESOLVE = "RESOLVE"

    # 人工接管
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

# ============================================================
# 诊断证据评估状态
# ============================================================

class DiagnosisEvidenceStatus(StrEnum):

    # 存在可执行的新排查方法
    SUFFICIENT = "SUFFICIENT"

    # 缺少必要的用户信息
    NEED_CLARIFICATION = "NEED_CLARIFICATION"

    # 当前知识证据不足
    INSUFFICIENT = "INSUFFICIENT"

    # 当前证据支持的排查方法已经耗尽
    EXHAUSTED = "EXHAUSTED"


# ============================================================
# 诊断证据评估结果
# ============================================================

class DiagnosisAssessment(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    # 证据评估状态
    status: DiagnosisEvidenceStatus = Field(
        description="当前诊断证据的评估状态",
    )

    # 评估原因
    assessment_reason: str = Field(
        min_length=1,
        max_length=500,
        description="根据故障事实和知识证据给出的判断依据",
    )

    # 可能的故障原因
    possible_causes: list[str] = Field(
        default_factory=list,
        max_length=5,
        description=(
            "知识证据支持的可能故障原因，"
            "不得将未经验证的推测表述为确定事实"
        ),
    )

    # 尚未尝试的排查方法
    available_steps: list[str] = Field(
        default_factory=list,
        max_length=10,
        description=(
            "当前知识证据明确支持、用户尚未尝试、"
            "且适合当前故障场景的安全排查方法"
        ),
    )

    # 缺少的必要信息
    missing_fields: list[str] = Field(
        default_factory=list,
        max_length=5,
        description=(
            "继续诊断所必需但当前缺失的信息，"
            "不得要求提供密码、Token或其他敏感凭证"
        ),
    )

    # ========================================================
    # 跨字段业务一致性校验
    # ========================================================

    @model_validator(mode="after")
    def validate_decision(self) -> Self:

        # ----------------------------------------------------
        # 1. 列表中不允许出现空白字符串
        # ----------------------------------------------------

        for items in (
            self.possible_causes,
            self.available_steps,
            self.missing_fields,
        ):

            if any(
                not item.strip()
                for item in items
            ):

                raise ValueError(
                    "诊断评估结果中不允许出现空白字符串"
                )

        # ----------------------------------------------------
        # 2. 只有SUFFICIENT允许且必须提供排查方法
        # ----------------------------------------------------

        if bool(self.available_steps) != (
            self.status == DiagnosisEvidenceStatus.SUFFICIENT
        ):

            raise ValueError(
                "SUFFICIENT必须提供排查方法，"
                "其他状态不得提供排查方法"
            )

        # ----------------------------------------------------
        # 3. 只有NEED_CLARIFICATION允许且必须提供缺失字段
        # ----------------------------------------------------

        if bool(self.missing_fields) != (
            self.status
            == DiagnosisEvidenceStatus.NEED_CLARIFICATION
        ):

            raise ValueError(
                "NEED_CLARIFICATION必须提供缺失字段，"
                "其他状态不得提供缺失字段"
            )

        return self

# ============================================================
# 单条故障排查建议
# ============================================================

class DiagnosisStep(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    # 排查操作名称
    action: str = Field(
        min_length=1,
        max_length=150,
        description="简洁明确的排查操作名称，用于记录历史建议",
    )

    # 具体执行说明
    instruction: str = Field(
        min_length=1,
        max_length=600,
        description="向用户说明具体应该如何执行该操作",
    )

    # 该操作对应的知识证据
    refs: list[str] = Field(
        min_length=1,
        max_length=5,
        description="支持当前排查操作的知识引用，例如[1]、[2]",
    )

# ============================================================
# 故障诊断建议生成结果
# ============================================================

class DiagnosisGeneration(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    # 故障解释
    explanation: str = Field(
        min_length=1,
        max_length=600,
        description="结合故障事实和知识证据解释当前故障",
    )

    # 故障解释对应的知识引用
    explanation_refs: list[str] = Field(
        min_length=1,
        max_length=5,
        description="支持故障解释的知识引用",
    )

    # 本轮排查建议
    steps: list[DiagnosisStep] = Field(
        min_length=1,
        max_length=3,
        description="本轮提供的1至3条排查建议，按照执行优先级排列",
    )

    # 用户反馈引导
    feedback_question: str = Field(
        min_length=1,
        max_length=300,
        description="引导用户执行操作后反馈故障是否解决",
    )

    # ========================================================
    # 业务一致性校验
    # ========================================================

    @model_validator(mode="after")
    def validate_generation(self) -> Self:

        # 1. 检查本轮操作是否存在重复名称
        actions = [
            step.action.casefold()
            for step in self.steps
        ]

        if len(actions) != len(set(actions)):
            raise ValueError(
                "本轮排查建议存在重复操作"
            )

        # 2. 收集全部知识引用
        all_refs = [
            *self.explanation_refs,
            *[
                ref
                for step in self.steps
                for ref in step.refs
            ],
        ]

        # 3. 检查引用格式
        for ref in all_refs:

            if not (
                    ref.startswith("[")
                    and ref.endswith("]")
                    and ref[1:-1].isascii()
                    and ref[1:-1].isdigit()
                    and not ref[1:-1].startswith("0")
            ):
                raise ValueError(
                    f"引用格式错误：{ref}"
                )

        return self