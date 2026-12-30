import asyncio
import csv

from datetime import datetime
from pathlib import Path
from statistics import mean

from agents.knowledge_graph import build_knowledge_graph
from scripts.evaluate_query_rewrite import run_one
from scripts.parse_knowledge_base import load_manifest
from services.rag_service import RAGService


# ============================================================
# 1. 专项实验题集
# ============================================================

CASES = [
    {
        "query_id": "RW-001",
        "category": "CHALLENGE",
        "question": (
            "我往系统里面倒数据的时候，"
            "提示外部编号撞了，这是什么原因，怎么弄？"
        ),
        "expected_doc_ids": ["FD-TS-003"],
        "expected_outcome": "ANSWERED",
    },
    {
        "query_id": "RW-002",
        "category": "CHALLENGE",
        "question": (
            "文件明明已经传成功了，"
            "怎么那个看统计数字的页面还是老数据？"
            "一般隔多久才会变，没变的话怎么办？"
        ),
        "expected_doc_ids": [
            "FD-PRD-007",
            "FD-TS-007",
        ],
        "expected_outcome": "ANSWERED",
    },
    {
        "query_id": "RW-003",
        "category": "CHALLENGE",
        "question": (
            "你们平台有事情发生的时候，"
            "会往我配置的网址发通知，"
            "为什么同一件事能给我发好几遍？"
        ),
        "expected_doc_ids": ["FD-API-004"],
        "expected_outcome": "ANSWERED",
    },
    {
        "query_id": "RW-004",
        "category": "CHALLENGE",
        "question": (
            "我今天早上起来本来打算登录系统处理一下工作，"
            "结果因为太久没用了，密码一直记不清，"
            "连续试了好几次，现在不让我进去了，"
            "到底输错几次会这样？得等多久才能再进？"
        ),
        "expected_doc_ids": ["FD-FAQ-001"],
        "expected_outcome": "ANSWERED",
    },
    {
        "query_id": "RW-005",
        "category": "CHALLENGE",
        "question": (
            "我们的程序短时间内请求你们的接口太多次了，"
            "现在服务端不让继续请求，"
            "这种情况程序应该怎么处理？"
        ),
        "expected_doc_ids": ["FD-TS-005"],
        "expected_outcome": "ANSWERED",
    },
    {
        "query_id": "RW-006",
        "category": "CHALLENGE",
        "question": (
            "之前客服已经把那个问题单彻底关掉了，"
            "现在发现问题还在，"
            "能不能直接把原来那张单子重新打开继续处理？"
        ),
        "expected_doc_ids": ["FD-FAQ-007"],
        "expected_outcome": "ANSWERED",
    },

    # --------------------------------------------------------
    # 正常问题对照
    # --------------------------------------------------------

    {
        "query_id": "RW-007",
        "category": "NORMAL",
        "question": (
            "CSV 导入必须包含哪些字段？"
            "event_time 的时间格式有什么要求？"
        ),
        "expected_doc_ids": ["FD-PRD-006"],
        "expected_outcome": "ANSWERED",
    },

    # --------------------------------------------------------
    # 错误码保护对照
    # --------------------------------------------------------

    {
        "query_id": "RW-008",
        "category": "ERROR_CODE",
        "question": "CSV 导入出现 E-1006，应该如何解决？",
        "expected_doc_ids": ["FD-TS-003"],
        "expected_outcome": "ANSWERED",
    },

    # --------------------------------------------------------
    # 信息不足对照
    # --------------------------------------------------------

    {
        "query_id": "RW-009",
        "category": "CLARIFICATION",
        "question": "我的 CSV 导入失败了，怎么解决？",
        "expected_doc_ids": [],
        "expected_outcome": "NEED_CLARIFICATION",
    },

    # --------------------------------------------------------
    # 知识库外问题对照
    # --------------------------------------------------------

    {
        "query_id": "RW-010",
        "category": "OUT_OF_SCOPE",
        "question": "至尊会员套餐的无限存储功能每月多少钱？",
        "expected_doc_ids": [],
        "expected_outcome": "HANDOFF",
    },
]


# ============================================================
# 2. 实验报告路径
# ============================================================

timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

OUT = (
    Path(__file__).resolve().parents[1]
    / "reports"
    / f"rewrite_challenge_{timestamp}.csv"
)


# ============================================================
# 3. 安全计算平均值
# ============================================================

def safe_mean(values):

    valid = [
        value
        for value in values
        if value is not None
    ]

    if not valid:
        return None

    return round(mean(valid), 4)


# ============================================================
# 4. 分组统计
# ============================================================

def print_summary(rows):

    for enabled in (0, 1):

        group = [
            row
            for row in rows
            if row["enabled"] == enabled
        ]

        challenges = [
            row
            for row in group
            if row["category"] == "CHALLENGE"
        ]

        triggered = [
            row
            for row in group
            if row["rewrite_status"] != "NOT_TRIGGERED"
        ]

        retried = [
            row
            for row in group
            if row["rounds"] == 2
        ]

        evaluable = [
            row
            for row in retried
            if row["first_coverage"] is not None
            and row["final_coverage"] is not None
        ]

        improved = [
            row
            for row in evaluable
            if row["final_coverage"] > row["first_coverage"]
        ]

        degraded = [
            row
            for row in evaluable
            if row["final_coverage"] < row["first_coverage"]
        ]

        correct = [
            row
            for row in group
            if row["outcome"] == row["expected_outcome"]
        ]

        print("\n" + "=" * 70)
        print("ON" if enabled else "OFF")
        print("=" * 70)

        print("样本数量", len(group))

        print("改写尝试次数", len(triggered))

        print(
            "改写触发率",
            f"{len(triggered) / len(group):.2%}",
        )

        print("二次检索次数", len(retried))

        print("覆盖率提升数量", len(improved))

        print("覆盖率下降数量", len(degraded))

        print(
            "可评价的二次检索数量",
            len(evaluable),
        )

        print(
            "困难样本首次覆盖率",
            safe_mean(
                row["first_coverage"]
                for row in challenges
            ),
        )

        print(
            "困难样本最终覆盖率",
            safe_mean(
                row["final_coverage"]
                for row in challenges
            ),
        )

        print(
            "业务状态符合预期比例",
            f"{len(correct) / len(group):.2%}",
        )

        print(
            "平均总耗时 ms",
            safe_mean(
                row["total_ms"]
                for row in group
            ),
        )

        print(
            "触发改写时平均改写耗时 ms",
            safe_mean(
                row["rewrite_ms"]
                for row in triggered
            ),
        )

        print(
            "二次检索平均耗时 ms",
            safe_mean(
                row["second_retrieval_ms"]
                for row in retried
            ),
        )


# ============================================================
# 5. 配对实验分析
# ============================================================

def print_paired_results(rows):

    lookup = {
        (row["query_id"], row["enabled"]): row
        for row in rows
    }

    print("\n" + "=" * 70)
    print("逐题配对结果")
    print("=" * 70)

    latency_deltas = []

    for case in CASES:

        qid = case["query_id"]

        off = lookup[(qid, 0)]
        on = lookup[(qid, 1)]

        delta_ms = round(
            on["total_ms"] - off["total_ms"],
            2,
        )

        print(f"\n{qid} {case['category']}")

        print("原始问题", case["question"])

        print("OFF 状态", off["outcome"])
        print("ON 状态", on["outcome"])

        print("改写状态", on["rewrite_status"])

        print(
            "首次检索文档是否一致",
            off["first_docs"] == on["first_docs"],
        )

        print(
            "OFF 最终覆盖率",
            off["final_coverage"],
        )

        print(
            "ON 最终覆盖率",
            on["final_coverage"],
        )

        print("配对耗时差 ms", delta_ms)

        if on["rounds"] == 2:

            latency_deltas.append(delta_ms)

            print("改写后问题", on["rewritten_query"])

            print("首次检索文档", on["first_docs"])

            print("二次检索文档", on["second_docs"])

            print(
                "改写前覆盖率",
                on["first_coverage"],
            )

            print(
                "改写后覆盖率",
                on["final_coverage"],
            )

    print("\n" + "=" * 70)

    print(
        "发生二次检索的样本平均配对耗时差 ms",
        safe_mean(latency_deltas),
    )


# ============================================================
# 6. 执行实验
# ============================================================

async def main():

    versions = {
        row["doc_id"].strip(): row["version"].strip()
        for row in load_manifest()
    }

    # 检查标准文档是否存在
    for case in CASES:

        missing = (
            set(case["expected_doc_ids"])
            - set(versions)
        )

        if missing:
            raise ValueError(
                f"{case['query_id']} 标准文档不存在: {missing}"
            )

    OUT.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    rag = RAGService(
        active_versions=versions
    )

    rows = []

    print("=" * 70)
    print("ServicePilot Query Rewrite 专项实验")
    print("=" * 70)

    print("测试问题数量", len(CASES))
    print("工作流执行次数", len(CASES) * 2)
    print("有效文档数量", len(versions))

    try:

        graph = build_knowledge_graph(rag)

        with OUT.open(
            "x",
            encoding="utf-8-sig",
            newline="",
        ) as f:

            writer = None

            for i, case in enumerate(CASES):

                # 交替执行，降低顺序偏差
                order = (
                    (True, False)
                    if i % 2
                    else (False, True)
                )

                for enabled in order:

                    row = await run_one(
                        graph,
                        case,
                        enabled,
                    )

                    row["category"] = case["category"]

                    row["expected_outcome"] = (
                        case["expected_outcome"]
                    )

                    row["outcome_match"] = (
                        row["outcome"]
                        == case["expected_outcome"]
                    )

                    if writer is None:

                        writer = csv.DictWriter(
                            f,
                            fieldnames=list(row),
                        )

                        writer.writeheader()

                    writer.writerow(row)
                    f.flush()

                    rows.append(row)

                    print(
                        row["query_id"],
                        "ON" if enabled else "OFF",
                        row["rewrite_status"],
                        row["stop_reason"],
                        row["first_coverage"],
                        row["final_coverage"],
                        row["total_ms"],
                    )

    finally:

        await rag.close()

    print_summary(rows)

    print_paired_results(rows)

    print("\n实验报告保存位置")
    print(OUT)


if __name__ == "__main__":
    asyncio.run(main())