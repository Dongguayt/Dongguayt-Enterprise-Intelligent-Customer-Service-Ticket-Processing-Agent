import unittest

from schemas.diagnosis import (
    DiagnosisExtraction,
    DiagnosisFacts,
)

from services.diagnosis_merge_service import (
    merge_facts,
)

from services.diagnosis_query_service import (
    build_diagnosis_query,
)


class TestDiagnosisQuery(unittest.TestCase):

    # ========================================================
    # Test 1：标准故障检索问题
    # ========================================================

    def test_query(self):

        facts = DiagnosisFacts(
            http_status=429,
            business_error_code="api-2003",
            symptom="同步任务失败",
            impact_scope="SINGLE_USER",
        )

        query = build_diagnosis_query(
            facts
        )

        self.assertEqual(
            query,
            "HTTP 429 API-2003 同步任务失败 单个用户 故障原因 排查步骤",
        )

    # ========================================================
    # Test 2：补充排查操作不改变检索问题
    # ========================================================

    def test_feedback(self):

        old = DiagnosisFacts(
            http_status=429,
            impact_scope="SINGLE_USER",
        )

        result = merge_facts(
            old,
            DiagnosisExtraction(
                attempted_steps=["等待60秒"],
                retry_after_seconds=60,
                resolved=False,
            ),
        )

        new = DiagnosisFacts.model_validate(
            result["facts"]
        )

        # 旧证据仍然有效
        self.assertFalse(
            result["invalidate_evidence"]
        )

        # 两轮检索问题保持一致
        self.assertEqual(
            build_diagnosis_query(old),
            build_diagnosis_query(new),
        )

    # ========================================================
    # Test 3：缺少错误码
    # ========================================================

    def test_missing_code(self):

        with self.assertRaises(ValueError):

            build_diagnosis_query(
                DiagnosisFacts(
                    symptom="同步失败",
                )
            )


if __name__ == "__main__":

    unittest.main(
        verbosity=2,
    )