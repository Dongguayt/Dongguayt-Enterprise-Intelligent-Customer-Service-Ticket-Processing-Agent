import asyncio
import csv

from pathlib import Path
from statistics import mean
from time import perf_counter

from agents.knowledge_graph import build_knowledge_graph

from scripts.evaluate_reranker import load_gold_set
from scripts.parse_knowledge_base import load_manifest

from services.rag_service import RAGService


# ============================================================
# 1. 实验报告保存位置
# ============================================================

OUT = (
    Path(__file__).resolve().parents[1]
    / "reports"
    / "rewrite.csv"
)


# ============================================================
# 2. 单条问题实验
# ============================================================

async def run_one(
    graph,
    item,
    enabled,
):

    # 1. 获取原始问题
    q = item["question"]

    # 2. 开始计时
    start = perf_counter()

    # 3. 执行知识问答子图
    result = await graph.ainvoke(
        {
            "original_query": q,
            "retrieval_query": q,

            # 保持与 Day09 一致的知识访问范围
            "knowledge_workspace_id": 0,
            "visibility": "INTERNAL",

            # 查询改写开关
            "rewrite_enabled": enabled,

            # 执行预算
            "remaining_rewrites": 1,
            "remaining_clarifications": 2,

            # 初始业务状态
            "risk_flags": [],
            "error_code": None,
        }
    )

    # 4. 计算总耗时
    elapsed = round(
        (perf_counter() - start) * 1000,
        2,
    )

    # 5. 获取检索及改写历史
    hist = result["retrieval_history"]

    rw = result.get(
        "rewrite_history", []
    )

    # 6. 获取标准文档集合
    gold = set(
        item["expected_doc_ids"]
    )

    # --------------------------------------------------------
    # 计算上下文文档覆盖率
    # --------------------------------------------------------

    def coverage(ids):
        if not gold:
            return None

        return (
                len(gold.intersection(ids))
                / len(gold)
        )

    # --------------------------------------------------------
    # 记录当前问题的实验结果
    # --------------------------------------------------------

    return {
        # 基础信息
        "query_id": item["query_id"],

        "enabled": int(enabled),

        "question": q,

        "expected_docs": "|".join(
            sorted(gold)
        ),

        # 改写信息
        "rewrite_status": (
            rw[0]["status"]
            if rw
            else "NOT_TRIGGERED"
        ),

        "rewritten_query": (
            result["retrieval_query"]
            if len(hist) == 2
            else ""
        ),

        # 第一次检索结果
        "first_docs": "|".join(
            hist[0]["doc_ids"]
        ),

        # 第二次检索结果
        "second_docs": (
            "|".join(hist[1]["doc_ids"])
            if len(hist) == 2
            else ""
        ),

        # 实际检索次数
        "rounds": len(hist),

        # 第一次上下文覆盖率
        "first_coverage": coverage(
            hist[0]["doc_ids"]
        ),

        # 最终上下文覆盖率
        "final_coverage": coverage(
            hist[-1]["doc_ids"]
        ),

        # 查询改写耗时
        "rewrite_ms": (
            rw[0]["elapsed_ms"]
            if rw
            else 0
        ),

        # 第二次检索耗时
        "second_retrieval_ms": (
            hist[1]["elapsed_ms"]
            if len(hist) == 2
            else 0
        ),

        # 工作流总耗时
        "total_ms": elapsed,

        # 最终业务结果
        "outcome": result["knowledge_outcome"],

        # 工作流停止原因
        "stop_reason": (
            result.get("handoff_reason")
            or result["knowledge_outcome"]
        ),

        # 最终回答或追问内容
        "answer": (
            result.get("answer")
            or result.get("clarification_question")
            or ""
        ),

        # 实际引用的知识片段
        "cited_chunks": "|".join(
            c["chunk_id"]
            for c in result["citations"]
        ),
    }


# ============================================================
# 3. 执行完整对照实验
# ============================================================

async def main():

    # --------------------------------------------------------
    # 加载 Day09 使用的开发评测集
    # --------------------------------------------------------

    items = load_gold_set()

    # --------------------------------------------------------
    # 加载当前有效文档版本
    # --------------------------------------------------------

    versions = {
        r["doc_id"].strip(): r["version"].strip()
        for r in load_manifest()
    }

    # --------------------------------------------------------
    # 创建实验结果目录
    # --------------------------------------------------------

    OUT.parent.mkdir(
        exist_ok=True
    )

    # --------------------------------------------------------
    # 初始化 RAG 服务
    # --------------------------------------------------------

    rag = RAGService(
        active_versions=versions
    )

    groups = {
        False: [],
        True: [],
    }

    print("=" * 70)
    print("ServicePilot Query Rewrite 对照实验")
    print("=" * 70)

    print("测试问题数量", len(items))
    print("工作流执行次数", len(items) * 2)
    print("有效文档数量", len(versions))

    try:

        graph = build_knowledge_graph(rag)

        # ----------------------------------------------------
        # 创建 CSV 报告
        # ----------------------------------------------------

        with OUT.open(
            "x",
            encoding="utf-8-sig",
            newline="",
        ) as f:

            writer = None

            for i, item in enumerate(items):

                # 交替执行开关顺序，降低顺序偏差
                order = (
                    (True, False)
                    if i % 2
                    else (False, True)
                )

                for enabled in order:

                    # 执行单条问题
                    row = await run_one(
                        graph,
                        item,
                        enabled,
                    )

                    # 初始化 CSV 表头
                    if writer is None:

                        writer = csv.DictWriter(
                            f,
                            fieldnames=list(row),
                        )

                        writer.writeheader()

                    # 保存当前实验结果
                    writer.writerow(row)

                    # 每完成一条立即刷新文件缓冲区
                    f.flush()

                    # 保存到对应实验组
                    groups[enabled].append(row)

                    # 输出当前执行情况
                    print(
                        row["query_id"],
                        "ON" if enabled else "OFF",
                        row["rewrite_status"],
                        row["stop_reason"],
                        row["total_ms"],
                    )

    finally:

        await rag.close()

    # ========================================================
    # 4. 汇总实验结果
    # ========================================================

    print("\n" + "=" * 70)
    print("实验结果汇总")
    print("=" * 70)

    for enabled, rows in groups.items():

        print(
            "\n",
            "ON" if enabled else "OFF",

            "\n样本",
            len(rows),

            "\n改写尝试",
            sum(
                r["rewrite_status"] != "NOT_TRIGGERED"
                for r in rows
            ),

            "\n二次检索",
            sum(
                r["rounds"] == 2
                for r in rows
            ),

            "\n回答数",
            sum(
                r["outcome"] == "ANSWERED"
                for r in rows
            ),

            "\n平均覆盖率",
            round(
                mean(
                    r["final_coverage"]
                    for r in rows
                ),
                4,
            ),

            "\n平均耗时 ms",
            round(
                mean(
                    r["total_ms"]
                    for r in rows
                ),
                2,
            ),
        )

    print("\n实验报告保存位置：")
    print(OUT)


if __name__ == "__main__":
    asyncio.run(main())