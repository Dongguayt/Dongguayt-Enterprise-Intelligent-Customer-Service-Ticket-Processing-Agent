import unittest

from itertools import product

from schemas.diagnosis import (
    DiagnosisAction as A,
    DiagnosisAssessment,
)

from services.diagnosis_decision_service import (
    DiagnosisDecisionService,
)


class TestAfterAssessment(unittest.TestCase):

    # ========================================================
    # Test 1：不同评估状态对应的路由
    # ========================================================

    def test_routes(self):

        cases = [

            # 证据充分
            (
                "SUFFICIENT",
                0, 0,
                A.GENERATE,
                None,
            ),

            # 需要追问，预算充足
            (
                "NEED_CLARIFICATION",
                1, 0,
                A.ASK,
                None,
            ),

            # 需要追问，预算耗尽
            (
                "NEED_CLARIFICATION",
                0, 1,
                A.HANDOFF,
                "CLARIFICATION_LIMIT",
            ),

            # 证据不足，可以改写
            (
                "INSUFFICIENT",
                0, 1,
                A.REWRITE,
                None,
            ),

            # 证据不足，无法继续改写
            (
                "INSUFFICIENT",
                1, 0,
                A.HANDOFF,
                "INSUFFICIENT_EVIDENCE",
            ),

            # 排查方法耗尽，可以进一步检索
            (
                "EXHAUSTED",
                0, 1,
                A.REWRITE,
                None,
            ),

            # 排查方法耗尽，改写预算耗尽
            (
                "EXHAUSTED",
                1, 0,
                A.HANDOFF,
                "TROUBLESHOOTING_EXHAUSTED",
            ),
        ]

        for status, ask, rewrite, action, reason in cases:

            with self.subTest(
                status=status,
                ask=ask,
                rewrite=rewrite,
            ):

                self.check(
                    status,
                    ask,
                    rewrite,
                    1,
                    action,
                    reason,
                )

    # ========================================================
    # Test 2：自动排查轮数耗尽
    # ========================================================

    def test_advice_limit(self):

        for status, ask, rewrite in product(

            [
                "SUFFICIENT",
                "NEED_CLARIFICATION",
                "INSUFFICIENT",
                "EXHAUSTED",
            ],

            [0, 1],

            [0, 1],
        ):

            with self.subTest(
                status=status,
                ask=ask,
                rewrite=rewrite,
            ):

                self.check(
                    status,
                    ask,
                    rewrite,
                    0,
                    A.HANDOFF,
                    "ADVICE_LIMIT",
                )

    # ========================================================
    # 统一检查方法
    # ========================================================

    def check(
        self,
        status,
        ask,
        rewrite,
        advice,
        action,
        reason,
    ):

        fields = (
            ["retry_after_seconds"]
            if status == "NEED_CLARIFICATION"
            else []
        )

        # 模拟LLM已经完成的结构化评估结果
        assessment = DiagnosisAssessment(

            status=status,

            assessment_reason="测试",

            available_steps=(
                ["检查轮询"]
                if status == "SUFFICIENT"
                else []
            ),

            missing_fields=fields,
        )

        # 保存决策前的评估结果
        before = assessment.model_dump()

        # 执行评估后决策
        result = (
            DiagnosisDecisionService
            .decide_after_assessment(
                assessment,
                remaining_clarifications=ask,
                remaining_rewrites=rewrite,
                remaining_advice_rounds=advice,
            )
        )

        # 检查动作
        self.assertEqual(
            result.action,
            action,
        )

        # 检查人工交接原因
        self.assertEqual(
            result.handoff_reason,
            reason,
        )

        # 检查追问字段是否正确传递
        if fields and advice:

            self.assertEqual(
                result.missing_fields,
                tuple(fields),
            )

        # 决策服务不能修改评估结果
        self.assertEqual(
            assessment.model_dump(),
            before,
        )


if __name__ == "__main__":

    unittest.main(
        verbosity=2,
    )