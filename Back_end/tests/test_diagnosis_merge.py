import unittest

from schemas.diagnosis import (
    DiagnosisFacts,
    DiagnosisExtraction,
)

from services.diagnosis_merge_service import (
    merge_facts,
)


class TestDiagnosisMerge(unittest.TestCase):

    # ========================================================
    # 1. 每个测试用例执行前初始化
    # ========================================================

    def setUp(self):

        self.facts = DiagnosisFacts()

    # ========================================================
    # 2. 模拟用户提供一轮新信息
    # ========================================================

    def step(self, **fields):

        # 保存合并前的历史状态
        before = self.facts.model_dump()

        # 模拟大模型结构化提取结果
        extraction = DiagnosisExtraction(
            **fields
        )

        # 合并故障事实
        result = merge_facts(
            old=self.facts,
            new=extraction,
        )

        # 确保没有直接修改历史对象
        self.assertEqual(
            self.facts.model_dump(),
            before,
        )

        # 更新当前累计事实
        self.facts = DiagnosisFacts.model_validate(
            result["facts"]
        )

        return result

    # ========================================================
    # Test 1：错误码更正
    # ========================================================

    def test_error_code_correction(self):

        # 第一轮
        self.step(
            symptom="同步失败",
            impact_scope="SINGLE_USER",
            affected_users=1,
        )

        # 第二轮
        self.step(
            http_status=429,
            business_error_code="api-2003",
            retry_after_seconds=60,
            attempted_steps=["等待60秒"],
        )

        # 第三轮
        result = self.step(
            http_status=401,
            error_code_corrected=True,
        )

        # 旧证据需要失效
        self.assertTrue(
            result["invalidate_evidence"]
        )

        # 更正后存在错误码冲突
        self.assertTrue(
            result["code_conflict"]
        )

        # 只有HTTP状态码进入历史记录
        self.assertEqual(
            self.facts.error_code_history,
            ["HTTP 429"],
        )

        # 保留原业务错误码
        self.assertEqual(
            self.facts.business_error_code,
            "API-2003",
        )
        # 更新当前HTTP状态码
        self.assertEqual(
            self.facts.http_status,
            401,
        )

        # 清空失效的关联信息

        self.assertIsNone(
            self.facts.retry_after_seconds
        )

        # 保留无关历史事实
        self.assertEqual(
            self.facts.affected_users,
            1,
        )

        self.assertEqual(
            self.facts.attempted_steps,
            ["等待60秒"],
        )

    # ========================================================
    # Test 2：错误码冲突
    # ========================================================

    def test_error_code_conflict(self):

        self.step(
            http_status=401,
        )

        result = self.step(
            business_error_code="API-2003",
        )

        self.assertTrue(
            result["code_conflict"]
        )

        self.assertTrue(
            result["invalidate_evidence"]
        )

    # ========================================================
    # Test 3：用户反馈及已尝试步骤合并
    # ========================================================

    def test_attempted_steps(self):

        self.step(
            symptom="同步失败",
            attempted_steps=["重启"],
        )

        self.step(
            symptom="问题依然存在",
            resolved=False,
            attempted_steps=[
                "重启",
                "退避",
            ],
        )

        self.assertEqual(
            self.facts.symptom,
            "同步失败",
        )

        self.assertIs(
            self.facts.resolved,
            False,
        )

        self.assertEqual(
            self.facts.attempted_steps,
            ["重启", "退避"],
        )

    # ========================================================
    # Test 4：故障影响范围发生变化
    # ========================================================

    def test_impact_scope_change(self):

        # 第一轮：只有一个用户
        self.step(
            impact_scope="SINGLE_USER",
            affected_users=1,
        )

        # 第二轮：整个企业不可用
        self.step(
            impact_scope="ENTIRE_WORKSPACE",
            workspace_unavailable=True,
        )

        self.assertIsNone(
            self.facts.affected_users
        )

        self.assertTrue(
            self.facts.workspace_unavailable
        )

        # 第三轮：用户更正影响范围
        self.step(
            impact_scope="SINGLE_USER",
            affected_users=1,
        )

        self.assertFalse(
            self.facts.workspace_unavailable
        )

    # ========================================================
    # Test 5：重复信息不触发证据失效
    # ========================================================

    def test_unchanged_facts(self):

        self.step(
            http_status=429,
            retry_after_seconds=0,
        )

        self.assertEqual(
            self.facts.retry_after_seconds,
            0,
        )

        result = self.step(
            http_status=429,
        )

        self.assertFalse(
            result["invalidate_evidence"]
        )

    # ========================================================
    # Test 6：用户主动要求转人工
    # ========================================================

    def test_request_human(self):

        result = self.step(
            request_human=True,
        )

        self.assertTrue(
            result["request_human"]
        )

    # ========================================================
    # Test 7：补充更加详细的故障描述
    # ========================================================

    def test_symptom_detail(self):

        self.step(
            symptom="同步失败",
        )

        self.step(
            symptom="仅夜间自动同步失败",
        )

        self.assertIn(
            "夜间",
            self.facts.symptom,
        )


if __name__ == "__main__":

    unittest.main(
        verbosity=2,
    )