import unittest

from schemas.diagnosis import (
    DiagnosisAction,
    DiagnosisExtraction,
    DiagnosisFacts,
)

from services.diagnosis_decision_service import (
    DiagnosisDecisionService,
)

from services.diagnosis_merge_service import (
    merge_facts,
)


class TestDiagnosisDecision(unittest.TestCase):

    # ========================================================
    # 1. 初始化测试数据
    # ========================================================

    def setUp(self):

        self.ready = DiagnosisFacts(
            http_status=429,
            impact_scope="SINGLE_USER",
        )

    # ========================================================
    # 2. 统一决策检查方法
    # ========================================================

    def check(
        self,
        facts,
        action,
        reason=None,
        missing=(),
        **signals,
    ):

        # 保存决策前的状态
        before = facts.model_dump()

        result = DiagnosisDecisionService.decide(
            facts,
            **signals,
        )

        # 检查下一步动作
        self.assertEqual(
            result.action,
            action,
        )

        # 检查人工交接原因
        self.assertEqual(
            result.handoff_reason,
            reason,
        )

        # 检查缺失字段
        self.assertEqual(
            result.missing_fields,
            missing,
        )

        # 确保决策服务没有修改原始事实
        self.assertEqual(
            facts.model_dump(),
            before,
        )

    # ========================================================
    # Test 1：故障信息不足
    # ========================================================

    def test_missing(self):

        # 错误码和影响范围均未知
        self.check(
            DiagnosisFacts(),
            DiagnosisAction.ASK,
            missing=(
                "error_code",
                "impact_scope",
            ),
        )

        # 只有HTTP状态码
        self.check(
            DiagnosisFacts(
                http_status=429,
            ),
            DiagnosisAction.ASK,
            missing=("impact_scope",),
        )

        # 只有影响范围
        self.check(
            DiagnosisFacts(
                impact_scope="SINGLE_USER",
            ),
            DiagnosisAction.ASK,
            missing=("error_code",),
        )

    # ========================================================
    # Test 2：追问预算
    # ========================================================

    def test_budget(self):

        # 信息不足，追问次数耗尽
        self.check(
            DiagnosisFacts(),
            DiagnosisAction.HANDOFF,
            "CLARIFICATION_LIMIT",
            (
                "error_code",
                "impact_scope",
            ),
            remaining_clarifications=0,
        )

        # 信息已经充分，即使没有追问预算也可以检索
        self.check(
            self.ready,
            DiagnosisAction.RETRIEVE,
            remaining_clarifications=0,
        )

    # ========================================================
    # Test 3：决策优先级
    # ========================================================

    def test_priority(self):

        done = DiagnosisFacts(
            resolved=True,
        )

        # 用户确认解决
        self.check(
            done,
            DiagnosisAction.RESOLVE,
        )

        # 已解决，但用户仍要求人工
        self.check(
            done,
            DiagnosisAction.HANDOFF,
            "HUMAN_REQUESTED",
            request_human=True,
        )

        # 已解决，但存在凭证泄露风险
        self.check(
            done,
            DiagnosisAction.HANDOFF,
            "RISK_DETECTED",
            risk_flags=["TOKEN_LEAK"],
        )

    # ========================================================
    # Test 4：企业级故障影响范围
    # ========================================================

    def test_scope(self):

        facts = DiagnosisFacts(
            impact_scope="ENTIRE_WORKSPACE",
            business_error_code="API-2003",
        )

        # 全企业受到某项功能故障影响
        self.check(
            facts,
            DiagnosisAction.RETRIEVE,
        )

        # 整个企业无法使用系统
        facts.workspace_unavailable = True

        self.check(
            facts,
            DiagnosisAction.HANDOFF,
            "SERVICE_OUTAGE",
        )

    # ========================================================
    # Test 5：用户排查反馈
    # ========================================================

    def test_feedback(self):
        self.ready.attempted_steps = [
            "重启",
            "重试",
            "等待",
        ]

        self.ready.resolved = False

        # 用户已经尝试多个操作
        # 仍然允许进入证据获取与评估阶段
        self.check(
            self.ready,
            DiagnosisAction.RETRIEVE,
            risk_flags=["REPEATED_FAILURE"],
        )

    # ========================================================
    # Test 6：错误码更正与冲突
    # ========================================================

    def test_correction(self):
        # 第一轮故障信息
        self.ready.business_error_code = "API-2003"
        self.ready.retry_after_seconds = 60

        # 第二轮用户更正HTTP状态码
        merged = merge_facts(
            self.ready,
            DiagnosisExtraction(
                http_status=401,
                error_code_corrected=True,
            ),
        )

        facts = DiagnosisFacts.model_validate(
            merged["facts"],
        )

        # HTTP状态码已经更新
        self.assertEqual(
            facts.http_status,
            401,
        )

        # 保留业务错误码
        self.assertEqual(
            facts.business_error_code,
            "API-2003",
        )

        # 清除旧限流等待时间
        self.assertIsNone(
            facts.retry_after_seconds,
        )

        # 旧证据失效
        self.assertTrue(
            merged["invalidate_evidence"],
        )

        # 检测到错误码冲突
        self.assertTrue(
            merged["code_conflict"],
        )

        fields = (
            "http_status",
            "business_error_code",
        )

        # 优先澄清错误码冲突
        self.check(
            facts,
            DiagnosisAction.ASK,
            missing=fields,
            code_conflict=merged["code_conflict"],
        )

        # 追问预算耗尽，转人工
        self.check(
            facts,
            DiagnosisAction.HANDOFF,
            "CLARIFICATION_LIMIT",
            fields,
            code_conflict=merged["code_conflict"],
            remaining_clarifications=0,
        )


if __name__ == "__main__":

    unittest.main(
        verbosity=2,
    )