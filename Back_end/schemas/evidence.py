from enum import StrEnum
from typing import Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PositiveInt,
    model_validator,
)


class EvidenceStatus(StrEnum):
    """知识证据评估状态"""

    # 证据充分，可以生成答案
    SUFFICIENT = "SUFFICIENT"

    # 缺少客户提供的必要信息
    NEED_CLARIFICATION = "NEED_CLARIFICATION"

    # 当前检索表达可能不匹配，需要改写查询
    NEED_REWRITE = "NEED_REWRITE"

    # 缺少可靠的知识依据
    INSUFFICIENT = "INSUFFICIENT"

    # 知识证据存在无法解决的冲突
    CONFLICTING = "CONFLICTING"


class EvidenceAssessment(BaseModel):
    """知识证据评估结果"""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    evidence_status: EvidenceStatus = Field(
        ...,
        description="当前知识证据的评估状态",
    )

    reason: str = Field(
        ...,
        min_length=1,
        max_length=300,
        description="简要说明证据判断的依据",
    )

    supporting_refs: list[PositiveInt] = Field(
        default_factory=list,
        max_length=5,
        description="支持回答的知识引用编号，例如 [1, 2]",
    )

    missing_fields: list[str] = Field(
        default_factory=list,
        max_length=5,
        description="需要客户补充的必要信息字段",
    )

    clarification_question: str | None = Field(
        default=None,
        min_length=1,
        max_length=300,
        description="需要客户补充信息时提出的具体问题",
    )

    @model_validator(mode="after")
    def validate_assessment(self) -> Self:
        """校验证据评估结果的业务一致性"""

        # 1. 证据充分时，必须存在支持回答的引用
        if self.evidence_status == EvidenceStatus.SUFFICIENT:

            if not self.supporting_refs:
                raise ValueError(
                    "证据充分时，必须提供支持回答的引用编号"
                )

        # 2. 引用编号不能重复
        if len(self.supporting_refs) != len(
                set(self.supporting_refs)
        ):
            raise ValueError(
                "支持回答的引用编号不能重复"
            )

        # 3. 需要追问时，必须提供缺失字段和追问问题
        if self.evidence_status == EvidenceStatus.NEED_CLARIFICATION:

            if not self.missing_fields:
                raise ValueError(
                    "需要追问时，必须提供缺失字段"
                )

            if any(not field.strip() for field in self.missing_fields):
                raise ValueError(
                    "缺失字段名称不能为空"
                )

            if not self.clarification_question:
                raise ValueError(
                    "需要追问时，必须提供具体问题"
                )

        # 4. 无需追问时，不允许生成追问问题
        elif self.clarification_question is not None:
            raise ValueError(
                "无需追问时，追问问题必须为 null"
            )

        return self