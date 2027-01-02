from schemas.diagnosis import (
    DiagnosisExtraction,
    DiagnosisFacts,
    ImpactScope,
)


# ============================================================
# 多轮故障事实合并
# ============================================================

def merge_facts(
    old: DiagnosisFacts,
    new: DiagnosisExtraction,
) -> dict:

    # 深拷贝历史事实，避免直接修改原对象
    f = old.model_copy(deep=True)

    # 统一业务错误码格式
    code = (
        new.business_error_code or ""
    ).upper() or None

    # ========================================================
    # Step 1：判断错误码是否发生变化
    # ========================================================

    changed = (

        # 用户明确表示更正错误码
        new.error_code_corrected

        # HTTP状态码发生变化
        or (
            new.http_status is not None
            and old.http_status not in (
                None,
                new.http_status,
            )
        )

        # 业务错误码发生变化
        or (
            code is not None
            and old.business_error_code not in (
                None,
                code,
            )
        )
    )

    # ========================================================
    # Step 2：错误码变化时，清理关联事实
    # ========================================================

    if changed:

        # 保留历史HTTP错误码
        if old.http_status is not None:

            f.error_code_history.append(
                f"HTTP {old.http_status}"
            )

        # 用户只更正HTTP状态码时，保留业务错误码
        keep_business = (
                new.http_status is not None
                and code is None
        )

        # 记录已经失效的业务错误码
        if old.business_error_code and not keep_business:
            f.error_code_history.append(
                old.business_error_code
            )

        # 清空旧HTTP状态码
        f.http_status = None

        # 按需清空业务错误码
        if not keep_business:
            f.business_error_code = None

        # 清空旧错误码关联信息
        f.retry_after_seconds = None

        # 新故障需要重新确认解决状态
        f.resolved = None

        # 防止旧错误码残留在故障描述中
        if f.symptom and any(
            value and value in f.symptom.upper()
            for value in (
                str(old.http_status or ""),
                old.business_error_code,
            )
        ):

            f.symptom = None

    # ========================================================
    # Step 3：写入当前有效错误码
    # ========================================================

    if new.http_status is not None:

        f.http_status = new.http_status

    if code:

        f.business_error_code = code

    # ========================================================
    # Step 4：更新故障描述
    # ========================================================

    if new.symptom:

        # 第一次获得故障描述，或者错误码发生变化
        if not f.symptom or changed:

            f.symptom = new.symptom

        # 补充新的故障信息
        elif (
                new.resolved is None
                and new.symptom not in f.symptom
        ):

            # 新描述已经包含原始描述
            if f.symptom in new.symptom:

                f.symptom = new.symptom

            # 两段描述包含不同信息
            else:

                f.symptom = (
                    f"{f.symptom}；{new.symptom}"
                )

    # ========================================================
    # Step 5：更新影响范围
    # ========================================================

    if (
            new.impact_scope is not None
            and new.impact_scope != f.impact_scope
    ):
        f.impact_scope = new.impact_scope

        # 清理旧影响人数
        f.affected_users = None

    # 明确为个人或部分用户受影响时，
    # 清除不再适用的全局不可用标记
    if new.impact_scope in (
            ImpactScope.SINGLE_USER,
            ImpactScope.PARTIAL_USERS,
    ):

        if new.workspace_unavailable is None:
            f.workspace_unavailable = False

    # ========================================================
    # Step 6：更新其他明确提供的字段
    # ========================================================

    for key in (
        "affected_users",
        "occurred_at",
        "retry_after_seconds",
        "workspace_unavailable",
        "resolved",
    ):

        value = getattr(new, key)

        if value is not None:

            setattr(f, key, value)

    # ========================================================
    # Step 7：合并已尝试步骤并去重
    # ========================================================

    f.attempted_steps = list(
        dict.fromkeys(
            step.strip()
            for step in (
                old.attempted_steps
                + new.attempted_steps
            )
            if step.strip()
        )
    )

    # ========================================================
    # Step 8：检查错误码冲突
    # ========================================================

    conflict = (
        f.business_error_code == "API-2003"
        and f.http_status not in (
            None,
            429,
        )
    )

    # ============================================================
    # Step 9：判断知识证据是否失效
    # ============================================================

    invalidate_evidence = any(
        (
            # 用户明确更正错误码
            changed,

            # HTTP状态码发生变化
            f.http_status != old.http_status,

            # 业务错误码发生变化
            f.business_error_code != old.business_error_code,

            # 故障现象发生变化
            f.symptom != old.symptom,

            # 影响范围发生变化
            f.impact_scope != old.impact_scope,

            # 当前错误码存在冲突
            conflict,
        )
    )

    # ============================================================
    # Step 10：返回合并结果及控制信号
    # ============================================================

    return {

        # 累计故障事实
        "facts": f.model_dump(
            mode="json",
        ),

        # 知识证据是否失效
        "invalidate_evidence": invalidate_evidence,

        # 错误码是否存在冲突
        "code_conflict": conflict,

        # 用户是否主动要求人工
        "request_human": new.request_human,
    }