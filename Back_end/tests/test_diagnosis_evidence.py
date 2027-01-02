import unittest

from schemas.diagnosis import (
    DiagnosisExtraction,
    DiagnosisFacts,
)

from services.diagnosis_merge_service import (
    merge_facts,
)


class TestDiagnosisEvidence(unittest.TestCase):

    # ========================================================
    # 初始化历史故障事实
    # ========================================================

    def setUp(self):

        self.old = DiagnosisFacts(
            symptom="同步任务失败",
            http_status=429,
            business_error_code="API-2003",
            impact_scope="PARTIAL_USERS",
            affected_users=3,
        )

    # ========================================================
    # Test 1：补充非检索关键信息，保留已有证据
    # ========================================================

    def test_keep(self):

        for patch in (
            {"attempted_steps": ["等待60秒"]},
            {"retry_after_seconds": 60},
            {"affected_users": 5},
            {"occurred_at": "下午三点"},
            {"resolved": True},
            {"business_error_code": "API-2003"},
        ):

            with self.subTest(patch=patch):

                result = merge_facts(
                    self.old,
                    DiagnosisExtraction(**patch),
                )

                # 旧知识证据仍然有效
                self.assertFalse(
                    result["invalidate_evidence"]
                )

                # 验证新增事实已经写入
                for key, value in patch.items():

                    self.assertEqual(
                        result["facts"][key],
                        value,
                    )

    # ========================================================
    # Test 2：用户反馈排查失败
    # ========================================================

    def test_feedback(self):

        result = merge_facts(
            self.old,
            DiagnosisExtraction(
                symptom="问题依然存在",
                resolved=False,
                attempted_steps=["等待60秒"],
            ),
        )

        # 不需要使旧证据失效
        self.assertFalse(
            result["invalidate_evidence"]
        )

        # 保留原始故障现象
        self.assertEqual(
            result["facts"]["symptom"],
            "同步任务失败",
        )

        # 正确记录故障仍未解决
        self.assertFalse(
            result["facts"]["resolved"]
        )

    # ========================================================
    # Test 3：关键故障事实变化，旧证据失效
    # ========================================================

    def test_invalidate(self):

        for patch in (
            {"symptom": "同步任务失败，导出也失败"},
            {"impact_scope": "ENTIRE_WORKSPACE"},
            {"business_error_code": "API-9999"},
            {"error_code_corrected": True},
        ):

            with self.subTest(patch=patch):

                result = merge_facts(
                    self.old,
                    DiagnosisExtraction(**patch),
                )

                self.assertTrue(
                    result["invalidate_evidence"]
                )

    # ========================================================
    # Test 4：错误码冲突持续存在
    # ========================================================

    def test_conflict_persists(self):

        # 第二轮用户更正HTTP状态码
        first = merge_facts(
            self.old,
            DiagnosisExtraction(
                http_status=401,
                error_code_corrected=True,
            ),
        )

        # 第三轮只补充排查操作
        second = merge_facts(
            DiagnosisFacts.model_validate(
                first["facts"]
            ),
            DiagnosisExtraction(
                attempted_steps=["重新请求"],
            ),
        )

        # 冲突未解除，不能复用旧证据
        for result in (first, second):

            self.assertTrue(
                result["code_conflict"]
            )

            self.assertTrue(
                result["invalidate_evidence"]
            )

    # ========================================================
    # Test 5：首次补充错误码
    # ========================================================

    def test_first_code(self):

        result = merge_facts(
            DiagnosisFacts(),
            DiagnosisExtraction(
                http_status=429,
            ),
        )

        self.assertTrue(
            result["invalidate_evidence"]
        )


if __name__ == "__main__":

    unittest.main(
        verbosity=2,
    )