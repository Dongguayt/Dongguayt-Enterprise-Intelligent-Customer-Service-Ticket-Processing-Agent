import unittest

from itertools import product

from unittest.mock import (
    AsyncMock,
    Mock,
)

from pydantic import ValidationError

from schemas.diagnosis import (
    DiagnosisAssessment,
    DiagnosisFacts,
    DiagnosisEvidenceStatus,
)

from services.diagnosis_assessment_service import (
    DiagnosisAssessmentService,
)


# ============================================================
# 1. 跨字段业务一致性测试
# ============================================================

class TestAssessment(unittest.TestCase):

    def test_matrix(self):

        # 不同状态对应的合法字段组合
        expected = {

            "SUFFICIENT": (
                ["检查轮询"],
                [],
            ),

            "NEED_CLARIFICATION": (
                [],
                ["retry_after_seconds"],
            ),

            "INSUFFICIENT": (
                [],
                [],
            ),

            "EXHAUSTED": (
                [],
                [],
            ),
        }

        for status, steps, missing in product(
            DiagnosisEvidenceStatus,
            [[], ["检查轮询"], [" "]],
            [[], ["retry_after_seconds"], [" "]],
        ):

            with self.subTest(
                status=status,
                steps=steps,
                missing=missing,
            ):

                data = dict(
                    status=status,
                    assessment_reason="测试",
                    available_steps=steps,
                    missing_fields=missing,
                )

                # 合法组合
                if (
                    steps,
                    missing,
                ) == expected[status.value]:

                    DiagnosisAssessment(**data)

                # 非法组合
                else:

                    with self.assertRaises(
                        ValidationError
                    ):

                        DiagnosisAssessment(**data)


# ============================================================
# 2. 诊断评估服务测试
# ============================================================

class TestService(unittest.IsolatedAsyncioTestCase):

    # --------------------------------------------------------
    # 空输入不允许调用模型
    # --------------------------------------------------------

    async def test_empty(self):

        llm = Mock()

        call = AsyncMock()

        llm.with_structured_output.return_value.ainvoke = call

        service = DiagnosisAssessmentService(
            llm
        )

        for query, context in [
            (" ", "证据"),
            ("问题", " "),
        ]:

            with self.assertRaises(ValueError):

                await service.assess(
                    query=query,
                    facts=DiagnosisFacts(),
                    context=context,
                )

        # 确认没有产生模型调用
        call.assert_not_awaited()

    # --------------------------------------------------------
    # 模型未返回合法结构化结果
    # --------------------------------------------------------

    async def test_invalid(self):

        llm = Mock()

        llm.with_structured_output.return_value.ainvoke = (
            AsyncMock(return_value=None)
        )

        service = DiagnosisAssessmentService(
            llm
        )

        with self.assertRaises(ValueError):

            await service.assess(
                query="问题",
                facts=DiagnosisFacts(),
                context="证据",
            )


if __name__ == "__main__":

    unittest.main(
        verbosity=2,
    )