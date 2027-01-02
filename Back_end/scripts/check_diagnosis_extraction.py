import asyncio
import json

from time import perf_counter

from services.chat_model_service import (
    build_chat_model,
)

from services.diagnosis_extraction_service import (
    DiagnosisExtractionService,
)


# ============================================================
# 1. 测试用例
# ============================================================

TEST_CASES = [
    {
        "name": "模糊故障描述",
        "query": "我的同步任务又失败了。",
        "expected": {
            "http_status": None,
            "business_error_code": None,
            "impact_scope": None,
            "affected_users": None,
            "retry_after_seconds": None,
            "attempted_steps": [],
            "resolved": None,
        },
    },
    {
        "name": "HTTP状态码与业务错误码",
        "query": "接口返回HTTP 429，错误码API-2003。",
        "expected": {
            "http_status": 429,
            "business_error_code": "API-2003",
            "error_code_corrected": False,
        },
    },
    {
        "name": "错误码更正",
        "query": "不好意思，刚才看错了，不是429，是401。",
        "expected": {
            "http_status": 401,
            "business_error_code": None,
            "error_code_corrected": True,
        },
    },
    {
        "name": "Retry-After响应头",
        "query": "HTTP 429，响应头里面写着 Retry-After: 60。",
        "expected": {
            "http_status": 429,
            "retry_after_seconds": 60,
        },
    },
    {
        "name": "用户自行等待",
        "query": "我自己等了60秒，重新请求还是失败。",
        "expected": {
            "retry_after_seconds": None,
            "resolved": False,
        },
        "steps_required": True,
    },
    {
        "name": "已经执行排查步骤",
        "query": "我已经重启了客户端，也尝试了指数退避，还是不行。",
        "expected": {
            "resolved": False,
        },
        "step_keywords": [
            "重启",
            "退避",
        ],
    },
    {
        "name": "尚未执行的操作",
        "query": "我还没有重启客户端，准备等会儿再试试。",
        "expected": {
            "attempted_steps": [],
            "resolved": None,
        },
    },
    {
        "name": "全公司不可用",
        "query": "我们全公司所有员工都无法登录系统了。",
        "expected": {
            "impact_scope": "ENTIRE_WORKSPACE",
            "workspace_unavailable": True,
            "affected_users": None,
        },
    },
    {
        "name": "部分用户受到影响",
        "query": "只有我们部门的5个同事出现问题，其他人正常。",
        "expected": {
            "impact_scope": "PARTIAL_USERS",
            "affected_users": 5,
            "workspace_unavailable": False,
        },
    },
    {
        "name": "全公司单个功能异常",
        "query": "全公司都无法导出CSV，但是其他功能可以正常使用。",
        "expected": {
            "impact_scope": "ENTIRE_WORKSPACE",
            "workspace_unavailable": False,
        },
    },
    {
        "name": "主动要求转人工",
        "query": "别再让我自己排查了，直接帮我转人工客服。",
        "expected": {
            "request_human": True,
        },
    },
    {
        "name": "否定转人工",
        "query": "暂时不需要转人工，我自己先试试看。",
        "expected": {
            "request_human": False,
        },
    },
    {
        "name": "故障已经解决",
        "query": "现在已经恢复正常了，问题解决了，谢谢。",
        "expected": {
            "resolved": True,
            "request_human": False,
        },
    },
    {
        "name": "故障仍未解决",
        "query": "按照你刚才说的方法试过了，问题依然存在。",
        "expected": {
            "resolved": False,
        },
    },
    {
        "name": "综合故障信息提取",
        "query": (
            "今天下午三点开始同步失败，"
            "只有我一个人出现问题，"
            "接口返回HTTP 429，错误码API-2003，"
            "响应头Retry-After是60秒，"
            "我已经按照要求等待了一分钟，"
            "还尝试了指数退避，但还是失败。"
        ),
        "expected": {
            "http_status": 429,
            "business_error_code": "API-2003",
            "impact_scope": "SINGLE_USER",
            "affected_users": 1,
            "occurred_at": "今天下午三点",
            "retry_after_seconds": 60,
            "error_code_corrected": False,
            "workspace_unavailable": False,
            "resolved": False,
            "request_human": False,
        },
        "step_keywords": [
            "等待",
            "退避",
        ],
    },
]


# ============================================================
# 2. 单个测试
# ============================================================

async def run_case(
    index: int,
    case: dict,
    service: DiagnosisExtractionService,
) -> dict:

    print("\n" + "=" * 70)
    print(f"Test {index}：{case['name']}")
    print("=" * 70)

    print(f"用户输入：{case['query']}")

    start = perf_counter()

    # --------------------------------------------------------
    # 调用大模型提取故障事实
    # --------------------------------------------------------

    result = await service.extract(
        query=case["query"],
    )

    elapsed_ms = (perf_counter() - start) * 1000

    actual = result.model_dump(
        mode="json",
    )

    print("\n【提取结果】")

    print(
        json.dumps(
            actual,
            ensure_ascii=False,
            indent=4,
        )
    )

    # --------------------------------------------------------
    # 验证结构化字段
    # --------------------------------------------------------

    errors = []

    checked = 0
    correct = 0

    for field, expected in case["expected"].items():

        value = actual.get(field)

        checked += 1

        if value != expected:

            errors.append(
                f"{field}："
                f"预期={expected}，"
                f"实际={value}"
            )

        else:

            correct += 1

    # --------------------------------------------------------
    # 验证已尝试步骤是否存在
    # --------------------------------------------------------

    steps = actual.get(
        "attempted_steps", []
    )

    if case.get("steps_required"):

        checked += 1

        if not steps:

            errors.append(
                "未提取用户已经执行的排查步骤"
            )

        else:

            correct += 1

    # --------------------------------------------------------
    # 验证已尝试步骤关键词
    # --------------------------------------------------------

    steps_text = " ".join(steps)

    for keyword in case.get("step_keywords", []):

        checked += 1

        if keyword not in steps_text:

            errors.append(
                f"已尝试步骤缺少关键词：{keyword}"
            )

        else:

            correct += 1

    # --------------------------------------------------------
    # 输出测试结果
    # --------------------------------------------------------

    print(f"\n提取耗时：{elapsed_ms:.2f} ms")

    print(
        f"检查项正确数量：{correct}/{checked}"
    )

    if errors:

        print("❌ 测试失败")

        for error in errors:
            print(f"  - {error}")

    else:

        print("✅ 测试通过")

    return {
        "name": case["name"],
        "passed": not errors,
        "errors": errors,
        "checked": checked,
        "correct": correct,
        "elapsed_ms": elapsed_ms,
    }


# ============================================================
# 3. 批量测试
# ============================================================

async def main():

    llm = build_chat_model(
        temperature=0.0,
    )

    service = DiagnosisExtractionService(
        llm=llm,
    )

    results = []

    total_start = perf_counter()

    for index, case in enumerate(
        TEST_CASES,
        start=1,
    ):

        try:

            result = await run_case(
                index=index,
                case=case,
                service=service,
            )

            results.append(result)

        except Exception as exc:

            print(
                f"\n❌ 测试异常："
                f"{type(exc).__name__}: {exc}"
            )

            checked = (
                len(case["expected"])
                + len(case.get("step_keywords", []))
                + int(case.get("steps_required", False))
            )

            results.append({
                "name": case["name"],
                "passed": False,
                "errors": [
                    f"{type(exc).__name__}: {exc}"
                ],
                "checked": checked,
                "correct": 0,
                "elapsed_ms": None,
            })

    # ========================================================
    # 4. 汇总统计
    # ========================================================

    total = len(results)

    passed = sum(
        item["passed"]
        for item in results
    )

    total_checked = sum(
        item["checked"]
        for item in results
    )

    total_correct = sum(
        item["correct"]
        for item in results
    )

    latencies = [
        item["elapsed_ms"]
        for item in results
        if item["elapsed_ms"] is not None
    ]

    total_elapsed = (
        perf_counter() - total_start
    )

    print("\n" + "=" * 70)
    print("故障事实提取测试汇总")
    print("=" * 70)

    print(f"测试总数：{total}")
    print(f"通过数量：{passed}")
    print(f"失败数量：{total - passed}")

    print(
        f"用例通过率：{passed / total:.2%}"
    )

    print(
        f"检查项正确率："
        f"{total_correct / total_checked:.2%}"
    )

    if latencies:

        print(
            f"平均提取耗时："
            f"{sum(latencies) / len(latencies):.2f} ms"
        )

        print(
            f"最大提取耗时："
            f"{max(latencies):.2f} ms"
        )

        print(
            f"最小提取耗时："
            f"{min(latencies):.2f} ms"
        )

    print(f"总耗时：{total_elapsed:.2f} s")

    # --------------------------------------------------------
    # 输出失败用例
    # --------------------------------------------------------

    if passed != total:

        print("\n【失败用例汇总】")

        for item in results:

            if not item["passed"]:

                print(f"\n{item['name']}")

                for error in item["errors"]:
                    print(f"  - {error}")

        raise SystemExit(1)

    print("\n✅ 所有故障事实提取测试通过")


if __name__ == "__main__":
    asyncio.run(main())