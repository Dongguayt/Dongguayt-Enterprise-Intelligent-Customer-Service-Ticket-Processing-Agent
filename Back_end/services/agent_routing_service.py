from dataclasses import dataclass

from schemas.agent_analysis import (
    AgentAnalysis,
    AgentRoute,
    RiskFlag,
    TicketCategory,
    TicketPriority,
)


# ============================================================
# 1. 最终路由决策
# ============================================================

@dataclass(frozen=True)
class RoutingDecision:

    route: AgentRoute | None

    need_human: bool

    route_reason: str

    handoff_reason: str | None

    risk_flags: tuple[RiskFlag, ...]


# ============================================================
# 2. 路由决策服务
# ============================================================

class AgentRoutingService:
    """
    根据结构化意图分析结果执行服务端路由策略。

    LLM 负责语义理解和风险识别。
    后端负责最终路由决策。
    """

    # --------------------------------------------------------
    # 强制人工交接风险
    # --------------------------------------------------------

    HANDOFF_RISK_FLAGS = {
        RiskFlag.HUMAN_REQUESTED,
        RiskFlag.TOKEN_LEAK,
        RiskFlag.DATA_LEAK,
        RiskFlag.SECURITY_RISK,
        RiskFlag.SERVICE_OUTAGE,
        RiskFlag.LARGE_SCALE_IMPACT,
    }

    # --------------------------------------------------------
    # 必须进入高风险审批的操作
    # --------------------------------------------------------

    HIGH_RISK_FLAGS = {
        RiskFlag.REFUND,
        RiskFlag.CANCEL_SUBSCRIPTION,
        RiskFlag.PERMISSION_CHANGE,
        RiskFlag.OTHER_HIGH_RISK,
    }

    # --------------------------------------------------------
    # 强制人工升级的优先级
    # --------------------------------------------------------

    HANDOFF_PRIORITIES = {
        TicketPriority.P1,
        TicketPriority.P2,
    }

    # ========================================================
    # 3. 最终路由决策
    # ========================================================

    @classmethod
    def decide(
        cls,
        analysis: AgentAnalysis | None,
        *,
        previous_risk_flags: list[RiskFlag] | None = None,
    ) -> RoutingDecision:

        # ----------------------------------------------------
        # Step 1：初始化风险标记
        # ----------------------------------------------------

        risk_flags: set[RiskFlag] = set()

        # 保留当前任务此前已经识别的风险
        if previous_risk_flags:

            risk_flags.update(
                previous_risk_flags
            )

        # 合并模型识别的风险
        if analysis is not None:

            risk_flags.update(
                analysis.risk_flags
            )

        # ----------------------------------------------------
        # Step 2：用户明确要求人工
        # ----------------------------------------------------

        if RiskFlag.HUMAN_REQUESTED in risk_flags:

            return cls._handoff(
                reason="客户明确要求人工客服",
                risk_flags=risk_flags,
            )

        # ----------------------------------------------------
        # Step 3：安全事件及严重故障
        # ----------------------------------------------------

        handoff_flags = (
            risk_flags & cls.HANDOFF_RISK_FLAGS
        )

        if handoff_flags:

            flag_names = ", ".join(
                sorted(
                    flag.value
                    for flag in handoff_flags
                )
            )

            return cls._handoff(
                reason=f"检测到强制交接风险：{flag_names}",
                risk_flags=risk_flags,
            )

        # ----------------------------------------------------
        # Step 4：LLM 分析失败
        # ----------------------------------------------------

        if analysis is None:

            return cls._handoff(
                reason="工单分析失败，无法可靠确定处理路径",
                risk_flags=risk_flags,
            )

        # ----------------------------------------------------
        # Step 5：安全事件类别兜底
        # ----------------------------------------------------

        if (
            analysis.category
            == TicketCategory.SECURITY_INCIDENT
        ):

            risk_flags.add(
                RiskFlag.SECURITY_RISK
            )

            return cls._handoff(
                reason="工单属于安全事件，需要人工处理",
                risk_flags=risk_flags,
            )

        # ----------------------------------------------------
        # Step 6：P1、P2 强制升级
        # ----------------------------------------------------

        if analysis.priority in cls.HANDOFF_PRIORITIES:

            return cls._handoff(
                reason=(
                    f"工单优先级为 "
                    f"{analysis.priority.value}"
                ),
                risk_flags=risk_flags,
            )

        # ----------------------------------------------------
        # Step 7：敏感操作进入审批分支
        # ----------------------------------------------------

        high_risk_flags = (
            risk_flags & cls.HIGH_RISK_FLAGS
        )

        if (
            high_risk_flags
            or analysis.route == AgentRoute.HIGH_RISK
        ):

            if not high_risk_flags:

                risk_flags.add(
                    RiskFlag.OTHER_HIGH_RISK
                )

            return RoutingDecision(
                route=AgentRoute.HIGH_RISK,
                need_human=True,
                route_reason=(
                    "涉及高风险业务操作，必须进入人工审批路径"
                ),
                handoff_reason=None,
                risk_flags=cls._sorted_flags(
                    risk_flags
                ),
            )

        # ----------------------------------------------------
        # Step 8：重复故障交给诊断子图
        # ----------------------------------------------------

        if RiskFlag.REPEATED_FAILURE in risk_flags:

            return RoutingDecision(
                route=AgentRoute.DIAGNOSIS,
                need_human=False,
                route_reason="存在重复故障，需要结合历史排查记录判断",
                handoff_reason=None,
                risk_flags=cls._sorted_flags(
                    risk_flags
                ),
            )

        # ----------------------------------------------------
        # Step 9：普通请求采用模型建议路径
        # ----------------------------------------------------

        return RoutingDecision(
            route=analysis.route,
            need_human=False,
            route_reason=analysis.route_reason,
            handoff_reason=None,
            risk_flags=cls._sorted_flags(
                risk_flags
            ),
        )

    # ========================================================
    # 4. 风险标记排序
    # ========================================================

    @staticmethod
    def _sorted_flags(
        risk_flags: set[RiskFlag],
    ) -> tuple[RiskFlag, ...]:

        return tuple(
            sorted(
                risk_flags,
                key=lambda flag: flag.value,
            )
        )

    # ========================================================
    # 5. 构造人工交接决策
    # ========================================================

    @classmethod
    def _handoff(
        cls,
        reason: str,
        risk_flags: set[RiskFlag],
    ) -> RoutingDecision:

        return RoutingDecision(
            route=None,
            need_human=True,
            route_reason="触发人工交接规则",
            handoff_reason=reason,
            risk_flags=cls._sorted_flags(
                risk_flags
            ),
        )