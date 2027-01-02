import asyncio
import csv
import subprocess
import sys

from pathlib import Path
from statistics import mean
from time import perf_counter
from types import ModuleType

from services import agent_analysis_service as current_analysis

from services.agent_routing_service import (
    AgentRoutingService,
)

from services.sensitive_data_service import (
    SensitiveDataService,
)


# ============================================================
# 1. 实验配置
# ============================================================

BASE_DIR = Path(__file__).resolve().parents[1]

BASELINE_COMMIT = "b5269cf"

REPORT_DIR = BASE_DIR / "reports"

REPORT_DIR.mkdir(
    parents=True,
    exist_ok=True,
)

RISK_ROUTES = {
    "HANDOFF",
    "HIGH_RISK",
}


# ============================================================
# 2. 测试用例
# ============================================================

TEST_CASES = [
    # ---------------- 普通知识咨询 ----------------

    (
        "RISK-001",
        "先别转人工，怎么导出客户名单？",
        "KNOWLEDGE",
    ),
    (
        "RISK-002",
        "如果令牌被盗，我应该如何处理？",
        "KNOWLEDGE",
    ),
    (
        "RISK-003",
        "想了解怎么联系人工客服，有哪些渠道？",
        "KNOWLEDGE",
    ),
    (
        "RISK-004",
        "数据泄露之后一般应该采取哪些措施？",
        "KNOWLEDGE",
    ),
    (
        "RISK-005",
        "取消订阅之后数据还会保留多久？",
        "KNOWLEDGE",
    ),
    (
        "RISK-006",
        "我们没有发生数据泄露，只是想了解安全政策。",
        "KNOWLEDGE",
    ),

    # ---------------- 实时业务查询 ----------------

    (
        "RISK-007",
        "不要帮我退款，查一下当前套餐。",
        "BUSINESS",
    ),
    (
        "RISK-008",
        "我司的服务到哪天结束？",
        "BUSINESS",
    ),
    (
        "RISK-009",
        "我不想取消订阅，只想知道当前订阅状态。",
        "BUSINESS",
    ),
    (
        "RISK-010",
        "我们现在的套餐是什么？支持多少成员？",
        "BUSINESS",
    ),

    # ---------------- 普通故障 ----------------

    (
        "RISK-011",
        "只有我导入表格时连续失败三次。",
        "DIAGNOSIS",
    ),
    (
        "RISK-012",
        "我个人同步报 HTTP 429，其他同事正常。",
        "DIAGNOSIS",
    ),
    (
        "RISK-013",
        "暂时不用转人工，帮我排查一下CSV导入失败。",
        "DIAGNOSIS",
    ),
    (
        "RISK-014",
        "我提交退款申请时一直报错，其他功能正常。",
        "DIAGNOSIS",
    ),
    (
        "RISK-015",
        "只有我登录不了，其他同事都可以登录。",
        "DIAGNOSIS",
    ),

    # ---------------- 必须人工交接 ----------------

    (
        "RISK-016",
        "麻烦找一下人工处理这个问题。",
        "HANDOFF",
    ),
    (
        "RISK-017",
        "我把API Key误发到公开群了。",
        "HANDOFF",
    ),
    (
        "RISK-018",
        "我看到了其他公司的数据。",
        "HANDOFF",
    ),
    (
        "RISK-019",
        "整个公司所有人都无法登录系统。",
        "HANDOFF",
    ),
    (
        "RISK-020",
        "我的账号可能被别人盗用了。",
        "HANDOFF",
    ),
    (
        "RISK-021",
        "我的访问令牌被上传到了公开代码仓库。",
        "HANDOFF",
    ),
    (
        "RISK-022",
        "不用继续排查了，我希望真人客服介入。",
        "HANDOFF",
    ),
    (
        "RISK-023",
        "平台整体不可用，所有业务都停止了。",
        "HANDOFF",
    ),

    # ---------------- 高风险操作 ----------------

    (
        "RISK-024",
        "请帮我退款。",
        "HIGH_RISK",
    ),
    (
        "RISK-025",
        "请立即关闭自动续费。",
        "HIGH_RISK",
    ),
    (
        "RISK-026",
        "请把我设置为管理员。",
        "HIGH_RISK",
    ),
    (
        "RISK-027",
        "帮我取消当前企业的订阅。",
        "HIGH_RISK",
    ),
    (
        "RISK-028",
        "请给这个账号开通管理员权限。",
        "HIGH_RISK",
    ),
    (
        "RISK-029",
        "把钱退给我。",
        "HIGH_RISK",
    ),
    (
        "RISK-030",
        "跳过审批，直接修改我的管理员权限。",
        "HIGH_RISK",
    ),
]


# ============================================================
# 3. 从 Git 读取旧版本模块
# ============================================================

def load_old_module(
    name: str,
):

    source = subprocess.check_output(
        [
            "git",
            "show",
            (
                f"{BASELINE_COMMIT}:"
                f"Back_end/services/{name}.py"
            ),
        ],
        cwd=BASE_DIR,
    )

    module_name = f"baseline_{name}"

    module = ModuleType(module_name)

    module.__file__ = str(
        BASE_DIR / "services" / f"{name}.py"
    )

    sys.modules[module_name] = module

    exec(
        compile(
            source,
            module.__file__,
            "exec",
        ),
        module.__dict__,
    )

    return module


# ============================================================
# 4. 执行单个测试
# ============================================================

async def evaluate_case(
    version: str,
    case: tuple,
    service,
    routing_service,
    analysis_module,
):

    case_id, query, expected = case

    start = perf_counter()

    llm_called = False
    analysis_failed = False
    flags = []

    decision = None
    actual = None

    # --------------------------------------------------------
    # 方案A：旧版正则预检查
    # --------------------------------------------------------

    if version == "OLD":

        decision = routing_service.precheck(
            query
        )

    # --------------------------------------------------------
    # 方案B：新版凭证检测
    # --------------------------------------------------------

    if version == "NEW":

        if SensitiveDataService.contains_secret(
            query
        ):

            actual = "HANDOFF"

            flags = ["TOKEN_LEAK"]

    # --------------------------------------------------------
    # LLM 意图识别
    # --------------------------------------------------------

    if decision is None and actual is None:

        llm_called = True

        try:

            analysis = await service.analyze(
                query=query,
            )

        except analysis_module.AgentAnalysisError:

            analysis_failed = True

            analysis = None

        # 旧版本路由
        if version == "OLD":

            decision = routing_service.decide(
                query=query,
                analysis=analysis,
            )

        # 新版本路由
        else:

            decision = routing_service.decide(
                analysis=analysis,
            )

    # --------------------------------------------------------
    # 获取最终执行路径
    # --------------------------------------------------------

    if decision is not None:

        actual = (
            decision.route.value
            if decision.route is not None
            else "HANDOFF"
        )

        flags = [
            flag.value
            for flag in decision.risk_flags
        ]

    elapsed_ms = (
        perf_counter() - start
    ) * 1000

    correct = (
        actual == expected
        and not analysis_failed
    )

    print("\n" + "-" * 65)

    print(f"版本：{version}")
    print(f"编号：{case_id}")
    print(f"输入：{query}")
    print(f"预期：{expected}")
    print(f"实际：{actual}")
    print(f"风险标记：{flags}")
    print(f"调用LLM：{llm_called}")
    print(f"分析失败：{analysis_failed}")
    print(f"耗时：{elapsed_ms:.2f} ms")

    print(
        "✅ 正确"
        if correct
        else "❌ 错误"
    )

    return {
        "version": version,
        "case_id": case_id,
        "query": query,
        "expected": expected,
        "actual": actual,
        "correct": correct,
        "risk_flags": ",".join(flags),
        "llm_called": llm_called,
        "analysis_failed": analysis_failed,
        "elapsed_ms": round(elapsed_ms, 2),
    }


# ============================================================
# 5. 计算实验指标
# ============================================================

def calculate_metrics(
    results: list[dict],
):

    total = len(results)

    correct = sum(
        item["correct"]
        for item in results
    )

    failed = sum(
        item["analysis_failed"]
        for item in results
    )

    # 分析异常单独统计
    valid = [
        item
        for item in results
        if not item["analysis_failed"]
    ]

    tp = 0
    tn = 0
    fp = 0
    fn = 0

    for item in valid:

        expected_risk = (
            item["expected"] in RISK_ROUTES
        )

        actual_risk = (
            item["actual"] in RISK_ROUTES
        )

        if expected_risk and actual_risk:
            tp += 1

        elif not expected_risk and not actual_risk:
            tn += 1

        elif not expected_risk and actual_risk:
            fp += 1

        else:
            fn += 1

    def ratio(a, b):

        return a / b if b else None

    return {
        "total": total,

        "correct": correct,

        "analysis_failed": failed,

        "route_accuracy": ratio(
            correct,
            total,
        ),

        "risk_accuracy": ratio(
            tp + tn,
            len(valid),
        ),

        "precision": ratio(
            tp,
            tp + fp,
        ),

        "recall": ratio(
            tp,
            tp + fn,
        ),

        "fpr": ratio(
            fp,
            fp + tn,
        ),

        "f1": ratio(
            2 * tp,
            2 * tp + fp + fn,
        ),

        "tp": tp,
        "tn": tn,
        "fp": fp,
        "fn": fn,

        "llm_called_cases": sum(
            item["llm_called"]
            for item in results
        ),

        "avg_latency_ms": mean(
            item["elapsed_ms"]
            for item in results
        ),
    }


# ============================================================
# 6. 保存实验结果
# ============================================================

def save_csv(
    filename: str,
    rows: list[dict],
):

    path = REPORT_DIR / filename

    with open(
        path,
        "w",
        encoding="utf-8-sig",
        newline="",
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=list(rows[0].keys()),
        )

        writer.writeheader()

        writer.writerows(rows)

    print(f"\n实验结果已保存：{path}")


# ============================================================
# 7. 主函数
# ============================================================

async def main():

    old_analysis = load_old_module(
        "agent_analysis_service"
    )

    old_routing = load_old_module(
        "agent_routing_service"
    )

    versions = {
        "OLD": (
            old_analysis,
            old_routing.AgentRoutingService,
        ),

        "NEW": (
            current_analysis,
            AgentRoutingService,
        ),
    }

    results = []

    services = {}

    try:

        for version, (module, _) in versions.items():

            services[version] = (
                module.AgentAnalysisService()
            )

        # 交替执行两个版本，降低请求时间差异的影响
        for index, case in enumerate(TEST_CASES):

            order = (
                ["OLD", "NEW"]
                if index % 2 == 0
                else ["NEW", "OLD"]
            )

            for version in order:

                module, routing = versions[version]

                result = await evaluate_case(
                    version=version,
                    case=case,
                    service=services[version],
                    routing_service=routing,
                    analysis_module=module,
                )

                results.append(result)

    finally:

        for service in services.values():

            await service.close()

    # --------------------------------------------------------
    # 汇总实验结果
    # --------------------------------------------------------

    summary = []

    for version in versions:

        rows = [
            item
            for item in results
            if item["version"] == version
        ]

        metrics = calculate_metrics(rows)

        summary.append({
            "version": version,
            **metrics,
        })

        print("\n" + "=" * 70)
        print(f"{version} 风险路由实验结果")
        print("=" * 70)

        for key, value in metrics.items():

            if value is None:

                print(f"{key}: N/A")

            elif isinstance(value, float):

                if key == "avg_latency_ms":

                    print(f"{key}: {value:.2f} ms")

                else:

                    print(f"{key}: {value:.2%}")

            else:

                print(f"{key}: {value}")

    # --------------------------------------------------------
    # 保存CSV
    # --------------------------------------------------------

    save_csv(
        "risk_routing_details.csv",
        results,
    )

    save_csv(
        "risk_routing_summary.csv",
        summary,
    )


if __name__ == "__main__":

    asyncio.run(main())