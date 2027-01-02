import unittest

from unittest.mock import (
    AsyncMock,
    Mock,
)

from schemas.diagnosis import (
    DiagnosisAssessment,
    DiagnosisFacts,
    DiagnosisGeneration,
)

from services.diagnosis_generation_service import (
    DiagnosisGenerationService,
)


class TestGeneration(unittest.IsolatedAsyncioTestCase):

    # ========================================================
    # 初始化模拟模型和测试数据
    # ========================================================

    def setUp(self):

        llm = Mock()

        self.call = AsyncMock()

        llm.with_structured_output.return_value.ainvoke = (
            self.call
        )

        self.service = DiagnosisGenerationService(
            llm
        )

        # 模拟生成服务输入
        self.args = dict(

            query="等待后还是429",

            facts=DiagnosisFacts(
                attempted_steps=["等待"],
            ),

            assessment=DiagnosisAssessment(
                status="SUFFICIENT",
                assessment_reason="仍有可用方法",
                available_steps=["检查轮询"],
            ),

            context="[1] 限流，检查重复轮询。 [2] 等待。",

            citations=[
                {"ref": "[1]"},
                {"ref": "[2]"},
            ],

            suggested_steps=["等待"],
        )

        # 模拟模型正常输出
        self.output = DiagnosisGeneration(

            explanation="请求触发限流",

            explanation_refs=["[1]"],

            steps=[
                dict(
                    action="检查轮询",
                    instruction="检查重复任务",
                    refs=["[1]"],
                )
            ],

            feedback_question="是否仍返回429？",
        )

        self.call.return_value = self.output

    # ========================================================
    # Test 1：正常生成与引用去重
    # ========================================================

    async def test_success(self):

        result = await self.service.generate(
            **self.args
        )

        # 只返回实际使用的引用
        self.assertEqual(
            result["citations"],
            [{"ref": "[1]"}],
        )

        # 保留结构化操作
        self.assertEqual(
            result["steps"][0]["action"],
            "检查轮询",
        )

        # 正文中解释和建议各引用一次
        self.assertEqual(
            result["answer"].count("[1]"),
            2,
        )

    # ========================================================
    # Test 2：模型生成不存在的引用
    # ========================================================

    async def test_unknown_ref(self):

        self.output.steps[0].refs = ["[9]"]

        with self.assertRaisesRegex(
            ValueError,
            "无效引用",
        ):

            await self.service.generate(
                **self.args
            )

    # ========================================================
    # Test 3：模型在正文中自行插入引用
    # ========================================================

    async def test_inline_ref(self):

        self.output.explanation = "触发限流[9]"

        with self.assertRaisesRegex(
            ValueError,
            "内嵌",
        ):

            await self.service.generate(
                **self.args
            )

    # ========================================================
    # Test 4：重复已执行操作
    # ========================================================

    async def test_repeat(self):

        self.output.steps[0].action = "等待"

        with self.assertRaisesRegex(
            ValueError,
            "重复",
        ):

            await self.service.generate(
                **self.args
            )

    # ========================================================
    # Test 5：非法评估状态不得调用模型
    # ========================================================

    async def test_blocked(self):

        self.args["assessment"] = DiagnosisAssessment(
            status="EXHAUSTED",
            assessment_reason="已全部尝试",
        )

        with self.assertRaises(ValueError):

            await self.service.generate(
                **self.args
            )

        # 确保没有产生模型调用
        self.call.assert_not_awaited()


if __name__ == "__main__":

    unittest.main(
        verbosity=2,
    )