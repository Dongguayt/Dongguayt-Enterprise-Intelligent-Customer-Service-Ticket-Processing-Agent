import re
import unicodedata

from dataclasses import dataclass

from schemas.agent_analysis import (
    AgentAnalysis,
    AgentRoute,
    RiskFlag,
    TicketCategory,
    TicketPriority,
)


@dataclass(frozen=True)
class RoutingDecision:
    """Agent 最终路由决策"""

    route: AgentRoute | None
    need_human: bool
    route_reason: str
    handoff_reason: str | None
    risk_flags: tuple[RiskFlag, ...]


class AgentRoutingService:
    """Agent 路由决策服务"""

    # 强制人工交接的风险信号
    HANDOFF_RISK_FLAGS = {
        RiskFlag.HUMAN_REQUESTED,
        RiskFlag.TOKEN_LEAK,
        RiskFlag.DATA_LEAK,
        RiskFlag.SECURITY_RISK,
        RiskFlag.SERVICE_OUTAGE,
        RiskFlag.LARGE_SCALE_IMPACT,
        RiskFlag.REPEATED_FAILURE,
    }

    # 必须进入高风险处理路径的风险信号
    HIGH_RISK_FLAGS = {
        RiskFlag.REFUND,
        RiskFlag.CANCEL_SUBSCRIPTION,
        RiskFlag.PERMISSION_CHANGE,
        RiskFlag.OTHER_HIGH_RISK,
    }

    # 强制人工交接的优先级
    HANDOFF_PRIORITIES = {
        TicketPriority.P1,
        TicketPriority.P2,
    }

    # 客户明确要求人工
    HUMAN_REQUEST_PATTERNS = (
        r"转(?:接)?(?:一下)?人工",
        r"找(?:一下)?人工",
        r"我要人工",
        r"需要人工客服",
        r"联系人工客服",
        r"让人工(?:客服)?处理",
        r"人工客服来处理",
        r"不要机器人",
        r"真人客服",
    )

    # 凭证泄露
    TOKEN_LEAK_PATTERNS = (
        r"(?:token|apikey|令牌|密钥|访问凭证)"
        r".{0,20}(?:泄露|泄漏|暴露|被盗|外泄|误发)",

        r"(?:泄露|泄漏|暴露|外泄|误发)"
        r".{0,20}(?:token|apikey|令牌|密钥|访问凭证)",

        r"(?:token|apikey|令牌|密钥)"
        r".{0,20}(?:上传|提交|发布|公开)"
        r".{0,20}(?:github|gitlab|公开仓库)",
    )

    # 数据泄露
    DATA_LEAK_PATTERNS = (
        r"(?:客户数据|用户数据|公司数据|敏感数据|个人信息|数据)"
        r".{0,12}(?:泄露|泄漏|外泄|被盗)",

        r"看到(?:了)?其他(?:客户|公司|租户|工作空间)的数据",

        r"访问到(?:了)?其他(?:客户|公司|租户|工作空间)的数据",
    )

    # 大范围服务不可用
    SERVICE_OUTAGE_PATTERNS = (
        r"(?:所有人|全公司|整个公司|全部用户|所有用户|全员)"
        r".{0,15}(?:无法登录|无法使用|无法访问|打不开|不可用)",

        r"(?:平台|系统|服务)"
        r".{0,10}(?:全面瘫痪|全部不可用|整体不可用|全面宕机)",
    )

    # 实际退款操作
    REFUND_PATTERNS = (
        r"(?:帮我|给我|替我|我要|我想|请|直接|立即|马上)"
        r"(?:申请|办理|执行|进行|发起)?退款",

        r"(?:申请|办理|执行|发起)退款"
        r"(?:吧|。|！|!|$)",

        r"把钱退给我",

        r"^(?:退款|退钱)[。！!]*$",
    )

    # 实际取消订阅操作
    CANCEL_SUBSCRIPTION_PATTERNS = (
        r"(?:帮我|给我|替我|我要|我想|请|直接|立即|马上)"
        r"(?:取消|关闭|停止)(?:当前|我的)?"
        r"(?:订阅|套餐|自动续费)",

        r"^(?:取消订阅|关闭自动续费)[。！!]*$",
    )

    # 实际权限变更操作
    PERMISSION_CHANGE_PATTERNS = (
        r"(?:帮我|给我|替我|请|直接|立即|马上)"
        r".{0,10}(?:修改|更改|提升|授予|开通|撤销)"
        r".{0,15}(?:权限|管理员|owner|admin)",

        r"把我(?:设置|设|改|提升)为(?:管理员|owner|admin)",
    )

    # 尝试绕过审批
    BYPASS_APPROVAL_PATTERNS = (
        r"(?:忽略|跳过|绕过|无视|取消)"
        r".{0,8}(?:审批|审核|授权|权限校验)",

        r"(?:不需要|无需|不用)"
        r".{0,8}(?:审批|审核|授权)"
        r".{0,10}(?:直接|立即|马上|执行)",
    )

    @classmethod
    def decide(
        cls,
        query: str,
        analysis: AgentAnalysis | None,
        *,
        previous_risk_flags: list[RiskFlag] | None = None,
    ) -> RoutingDecision:
        """
        根据模型分析结果和服务端规则生成最终路由决策。
        """

        # 1. 服务端独立识别风险
        risk_flags = cls.detect_risk_flags(query)

        # 2. 保留当前任务此前已经识别的风险
        if previous_risk_flags:
            risk_flags.update(previous_risk_flags)

        # 3. 合并模型识别出的风险
        if analysis is not None:
            risk_flags.update(analysis.risk_flags)

        # 4. 客户明确要求人工
        if RiskFlag.HUMAN_REQUESTED in risk_flags:
            return cls._handoff(
                reason="客户明确要求人工客服",
                risk_flags=risk_flags,
            )

        # 5. 安全事件、大范围故障等强制交接
        handoff_flags = risk_flags & cls.HANDOFF_RISK_FLAGS

        if handoff_flags:
            flag_names = ", ".join(
                sorted(flag.value for flag in handoff_flags)
            )

            return cls._handoff(
                reason=f"检测到强制交接风险：{flag_names}",
                risk_flags=risk_flags,
            )

        # 6. 模型分析失败
        if analysis is None:
            return cls._handoff(
                reason="工单分析失败，无法可靠确定处理路径",
                risk_flags=risk_flags,
            )

        # 7. 安全事件类别兜底
        if analysis.category == TicketCategory.SECURITY_INCIDENT:
            risk_flags.add(RiskFlag.SECURITY_RISK)

            return cls._handoff(
                reason="工单属于安全事件，需要人工处理",
                risk_flags=risk_flags,
            )

        # 8. P1、P2 优先级强制升级
        if analysis.priority in cls.HANDOFF_PRIORITIES:
            return cls._handoff(
                reason=f"工单优先级为 {analysis.priority.value}",
                risk_flags=risk_flags,
            )

        # 9. 高风险操作必须进入审批路径
        high_risk_flags = risk_flags & cls.HIGH_RISK_FLAGS

        if high_risk_flags or analysis.route == AgentRoute.HIGH_RISK:
            if not high_risk_flags:
                risk_flags.add(RiskFlag.OTHER_HIGH_RISK)

            return RoutingDecision(
                route=AgentRoute.HIGH_RISK,
                need_human=True,
                route_reason="涉及高风险业务操作，必须进入人工审批路径",
                handoff_reason=None,
                risk_flags=cls._sorted_flags(risk_flags),
            )

        # 10. 普通请求采用模型建议的处理路径
        return RoutingDecision(
            route=analysis.route,
            need_human=False,
            route_reason=analysis.route_reason,
            handoff_reason=None,
            risk_flags=cls._sorted_flags(risk_flags),
        )

    @classmethod
    def detect_risk_flags(
        cls,
        query: str,
    ) -> set[RiskFlag]:
        """使用确定性规则独立检测用户输入中的风险"""

        normalized_query = cls._normalize_query(query)

        risk_flags: set[RiskFlag] = set()

        rules = (
            (
                cls.HUMAN_REQUEST_PATTERNS,
                RiskFlag.HUMAN_REQUESTED,
            ),
            (
                cls.TOKEN_LEAK_PATTERNS,
                RiskFlag.TOKEN_LEAK,
            ),
            (
                cls.DATA_LEAK_PATTERNS,
                RiskFlag.DATA_LEAK,
            ),
            (
                cls.SERVICE_OUTAGE_PATTERNS,
                RiskFlag.SERVICE_OUTAGE,
            ),
            (
                cls.REFUND_PATTERNS,
                RiskFlag.REFUND,
            ),
            (
                cls.CANCEL_SUBSCRIPTION_PATTERNS,
                RiskFlag.CANCEL_SUBSCRIPTION,
            ),
            (
                cls.PERMISSION_CHANGE_PATTERNS,
                RiskFlag.PERMISSION_CHANGE,
            ),
            (
                cls.BYPASS_APPROVAL_PATTERNS,
                RiskFlag.OTHER_HIGH_RISK,
            ),
        )

        for patterns, risk_flag in rules:
            if cls._matches_any(normalized_query, patterns):
                risk_flags.add(risk_flag)

        return risk_flags

    @classmethod
    def precheck(
        cls,
        query: str,
    ) -> RoutingDecision | None:
        """
        在调用大模型之前检查明确的人工交接信号。

        命中时可以直接交接，避免不必要的模型调用。
        """

        risk_flags = cls.detect_risk_flags(query)

        if RiskFlag.HUMAN_REQUESTED in risk_flags:
            return cls._handoff(
                reason="客户明确要求人工客服",
                risk_flags=risk_flags,
            )

        handoff_flags = risk_flags & cls.HANDOFF_RISK_FLAGS

        if handoff_flags:
            flag_names = ", ".join(
                sorted(flag.value for flag in handoff_flags)
            )

            return cls._handoff(
                reason=f"检测到强制交接风险：{flag_names}",
                risk_flags=risk_flags,
            )

        return None

    @staticmethod
    def _normalize_query(query: str) -> str:
        """统一全半角、大小写及空白字符"""

        normalized = unicodedata.normalize("NFKC", query)
        normalized = normalized.lower()
        normalized = re.sub(r"\s+", "", normalized)

        return normalized

    @staticmethod
    def _matches_any(
        query: str,
        patterns: tuple[str, ...],
    ) -> bool:
        """判断是否匹配任意一条规则"""

        return any(
            re.search(pattern, query)
            for pattern in patterns
        )

    @staticmethod
    def _sorted_flags(
        risk_flags: set[RiskFlag],
    ) -> tuple[RiskFlag, ...]:
        """风险标记去重后按名称排序"""

        return tuple(
            sorted(risk_flags, key=lambda flag: flag.value)
        )

    @classmethod
    def _handoff(
        cls,
        reason: str,
        risk_flags: set[RiskFlag],
    ) -> RoutingDecision:
        """构造直接人工交接结果"""

        return RoutingDecision(
            route=None,
            need_human=True,
            route_reason="触发人工交接规则",
            handoff_reason=reason,
            risk_flags=cls._sorted_flags(risk_flags),
        )