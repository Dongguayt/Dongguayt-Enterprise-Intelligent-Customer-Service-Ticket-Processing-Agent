from dataclasses import dataclass

from schemas.agent_analysis import RiskFlag

from services.agent_routing_service import (
    AgentRoutingService,
)

from schemas.diagnosis import (
    DiagnosisAction,
    DiagnosisFacts,
    DiagnosisAssessment,
    DiagnosisEvidenceStatus,
    ImpactScope,
)

# ============================================================
# 1. 故障诊断决策结果
# ============================================================

@dataclass(frozen=True)
class DiagnosisDecision:

    # 下一步执行动作
    action: DiagnosisAction

    # 决策原因
    reason: str

    # 当前缺失的故障信息
    missing_fields: tuple[str, ...] = ()

    # 人工交接原因
    handoff_reason: str | None = None


# ============================================================
# 2. 故障诊断决策服务
# ============================================================

class DiagnosisDecisionService:

    @classmethod
    def decide(
            cls,
            facts: DiagnosisFacts,
            *,
            request_human: bool = False,
            code_conflict: bool = False,
            risk_flags: list[str] | None = None,
            remaining_clarifications: int = 2,
    ) -> DiagnosisDecision:

        # ====================================================
        # Step 1：用户主动要求人工
        # ====================================================

        if request_human:

            return DiagnosisDecision(
                action=DiagnosisAction.HANDOFF,
                reason="用户明确要求人工客服接管",
                handoff_reason="HUMAN_REQUESTED",
            )

        # ====================================================
        # Step 2：复用主图已经识别的强制人工风险
        # ====================================================

        flags = {
            RiskFlag(flag)
            for flag in (risk_flags or [])
        }

        handoff_flags = (
            flags
            & AgentRoutingService.HANDOFF_RISK_FLAGS
        )

        if handoff_flags:

            risk_names = sorted(
                flag.value
                for flag in handoff_flags
            )

            return DiagnosisDecision(
                action=DiagnosisAction.HANDOFF,
                reason=(
                    "存在需要人工处理的风险："
                    + "、".join(risk_names)
                ),
                handoff_reason="RISK_DETECTED",
            )

        # ====================================================
        # Step 3：整个企业无法使用系统
        # ====================================================

        if facts.workspace_unavailable:

            return DiagnosisDecision(
                action=DiagnosisAction.HANDOFF,
                reason="整个企业无法使用系统，需要人工紧急介入",
                handoff_reason="SERVICE_OUTAGE",
            )

        # ====================================================
        # Step 4：用户确认问题已经解决
        # ====================================================

        if facts.resolved is True:

            return DiagnosisDecision(
                action=DiagnosisAction.RESOLVE,
                reason="用户明确确认故障已经解决",
            )

        # ====================================================
        # Step 5：错误码存在冲突
        # ====================================================

        if code_conflict:

            return cls._ask_or_handoff(
                missing_fields=(
                    "http_status",
                    "business_error_code",
                ),
                reason="HTTP状态码与业务错误码存在冲突",
                remaining_clarifications=(
                    remaining_clarifications
                ),
            )



        # ====================================================
        # Step 6：判断当前故障信息是否充分
        # ====================================================

        missing_fields = cls._get_missing_fields(
            facts,
        )

        if missing_fields:

            return cls._ask_or_handoff(
                missing_fields=missing_fields,
                reason="当前故障信息不足，需要补充诊断线索",
                remaining_clarifications=(
                    remaining_clarifications
                ),
            )

        # ====================================================
        # Step 7：进入故障知识检索
        # ====================================================

        return DiagnosisDecision(
            action=DiagnosisAction.RETRIEVE,
            reason="当前故障信息满足知识检索条件",
        )

    # ========================================================
    # 3. 判断缺失的故障信息
    # ========================================================

    @staticmethod
    def _get_missing_fields(
        facts: DiagnosisFacts,
    ) -> tuple[str, ...]:

        missing_fields: list[str] = []

        # 当前版本主要处理 API 类故障
        # 至少需要一个可用于定位的错误码
        if (
            facts.http_status is None
            and not facts.business_error_code
        ):

            missing_fields.append(
                "error_code"
            )

        # 需要了解故障影响范围
        if facts.impact_scope == ImpactScope.UNKNOWN:

            missing_fields.append(
                "impact_scope"
            )

        return tuple(missing_fields)

    # ========================================================
    # 4. 统一处理追问预算
    # ========================================================

    @staticmethod
    def _ask_or_handoff(
        *,
        missing_fields: tuple[str, ...],
        reason: str,
        remaining_clarifications: int,
    ) -> DiagnosisDecision:

        if remaining_clarifications <= 0:

            return DiagnosisDecision(
                action=DiagnosisAction.HANDOFF,
                reason="追问次数已经耗尽，仍缺少可靠诊断信息",
                missing_fields=missing_fields,
                handoff_reason="CLARIFICATION_LIMIT",
            )

        return DiagnosisDecision(
            action=DiagnosisAction.ASK,
            reason=reason,
            missing_fields=missing_fields,
        )

    # ========================================================
    # 诊断证据评估后的流程决策
    # ========================================================

    @classmethod
    def decide_after_assessment(
        cls,
        assessment: DiagnosisAssessment,
        *,
        remaining_clarifications: int,
        remaining_rewrites: int,
        remaining_advice_rounds: int,
    ) -> DiagnosisDecision:

        status = assessment.status

        # ====================================================
        # Step 1：自动排查建议次数耗尽
        # ====================================================

        if remaining_advice_rounds <= 0:

            return DiagnosisDecision(
                action=DiagnosisAction.HANDOFF,
                reason="自动故障排查建议次数已耗尽",
                handoff_reason="ADVICE_LIMIT",
            )

        # ====================================================
        # Step 2：证据充分，生成排查建议
        # ====================================================

        if status == DiagnosisEvidenceStatus.SUFFICIENT:

            return DiagnosisDecision(
                action=DiagnosisAction.GENERATE,
                reason=assessment.assessment_reason,
            )

        # ====================================================
        # Step 3：缺少必要信息
        # ====================================================

        if status == DiagnosisEvidenceStatus.NEED_CLARIFICATION:

            return cls._ask_or_handoff(
                missing_fields=tuple(
                    assessment.missing_fields
                ),
                reason=assessment.assessment_reason,
                remaining_clarifications=(
                    remaining_clarifications
                ),
            )

        # ====================================================
        # Step 4：知识证据不足
        # ====================================================

        if status == DiagnosisEvidenceStatus.INSUFFICIENT:

            if remaining_rewrites > 0:

                return DiagnosisDecision(
                    action=DiagnosisAction.REWRITE,
                    reason=assessment.assessment_reason,
                )

            return DiagnosisDecision(
                action=DiagnosisAction.HANDOFF,
                reason="知识证据不足且检索改写次数已耗尽",
                handoff_reason="INSUFFICIENT_EVIDENCE",
            )

        # ====================================================
        # Step 5：已有排查方法全部耗尽
        # ====================================================

        if status == DiagnosisEvidenceStatus.EXHAUSTED:

            if remaining_rewrites > 0:

                return DiagnosisDecision(
                    action=DiagnosisAction.REWRITE,
                    reason=(
                        "当前证据中的排查方法已经耗尽，"
                        "尝试检索其他排查方法"
                    ),
                )

            return DiagnosisDecision(
                action=DiagnosisAction.HANDOFF,
                reason="当前可用排查方法已经耗尽",
                handoff_reason="TROUBLESHOOTING_EXHAUSTED",
            )

        # ====================================================
        # Step 6：未知状态保护
        # ====================================================

        raise ValueError(
            f"未知诊断证据评估状态：{status}"
        )