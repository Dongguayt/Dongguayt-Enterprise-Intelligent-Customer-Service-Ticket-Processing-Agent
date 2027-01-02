from schemas.diagnosis import (
    DiagnosisFacts,
    ImpactScope,
)


# ============================================================
# 构建故障诊断检索问题
# ============================================================

def build_diagnosis_query(
    facts: DiagnosisFacts,
) -> str:

    parts = []

    # ========================================================
    # Step 1：HTTP状态码
    # ========================================================

    if facts.http_status is not None:

        parts.append(
            f"HTTP {facts.http_status}"
        )

    # ========================================================
    # Step 2：业务错误码
    # ========================================================

    if facts.business_error_code:

        parts.append(
            facts.business_error_code.strip().upper()
        )

    # ========================================================
    # Step 3：检查是否具备错误码
    # ========================================================

    if not parts:

        raise ValueError(
            "缺少错误码，请先澄清"
        )

    # ========================================================
    # Step 4：故障现象
    # ========================================================

    if facts.symptom:

        parts.append(
            facts.symptom.strip()
        )

    # ========================================================
    # Step 5：故障影响范围
    # ========================================================

    scope = {
        ImpactScope.SINGLE_USER: "单个用户",
        ImpactScope.PARTIAL_USERS: "部分用户",
        ImpactScope.ENTIRE_WORKSPACE: "整个工作空间",
    }.get(
        facts.impact_scope
    )

    if scope:

        parts.append(scope)

    # ========================================================
    # Step 6：补充检索意图
    # ========================================================

    return " ".join(
        [
            *parts,
            "故障原因 排查步骤",
        ]
    )