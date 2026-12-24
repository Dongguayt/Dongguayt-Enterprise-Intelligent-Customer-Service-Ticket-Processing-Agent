
import asyncio
import csv
import json
import time
from pathlib import Path
from typing import Any

from services.retrieval_service import RetrievalService


# ============================================================
# 路径配置
# ============================================================

BASE_DIR = Path(__file__).resolve().parents[1]

GOLD_SET_PATH = (
    BASE_DIR.parent
    / "ServicePilot_Knowledge_Base_v1"
    / "ServicePilot_Knowledge_Base_v1"
    / "evaluation"
    / "retrieval_gold_set.json"
)

REPORT_DIR = BASE_DIR / "reports"
REPORT_PATH = REPORT_DIR / "retrieval_baseline.csv"


# ============================================================
# 检索配置
# ============================================================

WORKSPACE_ID = 0
VISIBILITY = "INTERNAL"

RETRIEVAL_TOP_K = 20
EVALUATION_K = 5


# ============================================================
# 读取评测集
# ============================================================

def load_gold_set() -> list[dict[str, Any]]:
    if not GOLD_SET_PATH.exists():
        raise FileNotFoundError(
            f"评测集不存在：{GOLD_SET_PATH}"
        )

    with open(GOLD_SET_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)

    if isinstance(data, dict):
        queries = data.get("queries")

        if not isinstance(queries, list):
            raise ValueError("评测集缺少 queries 数组")

        return queries

    if isinstance(data, list):
        return data

    raise ValueError("不支持的评测集 JSON 结构")


# ============================================================
# 通用评价指标
# ============================================================

def calculate_metrics(
    retrieved_ids: list[str],
    expected_ids: list[str],
) -> tuple[float, float]:

    expected_set = set(expected_ids)

    if not expected_set:
        raise ValueError("Expected IDs 不能为空")

    top_results = retrieved_ids[:EVALUATION_K]

    hit_count = len(
        set(top_results) & expected_set
    )

    recall = hit_count / len(expected_set)

    mrr = 0.0

    for rank, item_id in enumerate(
        top_results,
        start=1,
    ):
        if item_id in expected_set:
            mrr = 1.0 / rank
            break

    return recall, mrr


# ============================================================
# 文档级去重
# ============================================================

def deduplicate_by_doc_id(
    results: list[dict[str, Any]],
) -> list[dict[str, Any]]:

    seen = set()
    unique_results = []

    for result in results:
        doc_id = result["doc_id"]

        if doc_id not in seen:
            seen.add(doc_id)
            unique_results.append(result)

    return unique_results


# ============================================================
# 单题评测
# ============================================================

async def evaluate_one_query(
    service: RetrievalService,
    item: dict[str, Any],
    method: str,
) -> dict[str, Any]:

    query_id = item["query_id"]
    query = item["question"]

    expected_doc_ids = item["expected_doc_ids"]
    expected_chunk_ids = item["expected_chunk_ids"]

    # --------------------------------------------------------
    # 1. 执行检索
    # --------------------------------------------------------

    start_time = time.perf_counter()

    if method == "DENSE":

        results = await service.dense_search(
            query=query,
            workspace_id=WORKSPACE_ID,
            visibility=VISIBILITY,
            top_k=RETRIEVAL_TOP_K,
        )

    elif method == "BM25":

        results = await service.sparse_search(
            query=query,
            workspace_id=WORKSPACE_ID,
            visibility=VISIBILITY,
            top_k=RETRIEVAL_TOP_K,
        )

    else:
        raise ValueError(f"未知检索方法：{method}")

    elapsed_ms = (
        time.perf_counter() - start_time
    ) * 1000

    # --------------------------------------------------------
    # 2. Chunk 级评价
    # --------------------------------------------------------

    retrieved_chunk_ids = [
        result["chunk_id"]
        for result in results
    ]

    chunk_recall, chunk_mrr = calculate_metrics(
        retrieved_chunk_ids,
        expected_chunk_ids,
    )

    hit_chunk_ids = [
        chunk_id
        for chunk_id in retrieved_chunk_ids[:EVALUATION_K]
        if chunk_id in set(expected_chunk_ids)
    ]

    # --------------------------------------------------------
    # 3. Document 级评价
    # --------------------------------------------------------

    unique_results = deduplicate_by_doc_id(results)

    retrieved_doc_ids = [
        result["doc_id"]
        for result in unique_results
    ]

    doc_recall, doc_mrr = calculate_metrics(
        retrieved_doc_ids,
        expected_doc_ids,
    )

    hit_doc_ids = [
        doc_id
        for doc_id in retrieved_doc_ids[:EVALUATION_K]
        if doc_id in set(expected_doc_ids)
    ]

    # --------------------------------------------------------
    # 4. 整理结果
    # --------------------------------------------------------

    return {
        "query_id": query_id,
        "method": method,
        "query": query,

        "expected_doc_ids": expected_doc_ids,
        "retrieved_doc_ids": retrieved_doc_ids,
        "hit_doc_ids": hit_doc_ids,

        "expected_chunk_ids": expected_chunk_ids,
        "retrieved_chunk_ids": retrieved_chunk_ids,
        "hit_chunk_ids": hit_chunk_ids,

        "raw_chunk_count": len(results),
        "unique_doc_count": len(unique_results),

        "doc_recall_at_5": doc_recall,
        "doc_mrr_at_5": doc_mrr,

        "chunk_recall_at_5": chunk_recall,
        "chunk_mrr_at_5": chunk_mrr,

        "elapsed_ms": round(elapsed_ms, 3),
    }


# ============================================================
# CSV 报告
# ============================================================

def save_report(
    evaluation_results: list[dict[str, Any]],
):

    REPORT_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    fieldnames = [
        "query_id",
        "method",
        "query",

        "expected_doc_ids",
        "retrieved_doc_ids",
        "hit_doc_ids",

        "expected_chunk_ids",
        "retrieved_chunk_ids",
        "hit_chunk_ids",

        "raw_chunk_count",
        "unique_doc_count",

        "doc_recall_at_5",
        "doc_mrr_at_5",

        "chunk_recall_at_5",
        "chunk_mrr_at_5",

        "elapsed_ms",
    ]

    with open(
        REPORT_PATH,
        "w",
        encoding="utf-8-sig",
        newline="",
    ) as f:

        writer = csv.DictWriter(
            f,
            fieldnames=fieldnames,
        )

        writer.writeheader()

        for result in evaluation_results:

            row = result.copy()

            for key in [
                "expected_doc_ids",
                "retrieved_doc_ids",
                "hit_doc_ids",
                "expected_chunk_ids",
                "retrieved_chunk_ids",
                "hit_chunk_ids",
            ]:
                row[key] = "|".join(row[key])

            writer.writerow(row)


# ============================================================
# 平均指标统计
# ============================================================

def print_summary(
    evaluation_results: list[dict[str, Any]],
):

    print("\n" + "=" * 70)
    print("========== 最终评测统计 ==========")

    for method in ["DENSE", "BM25"]:

        method_results = [
            result
            for result in evaluation_results
            if result["method"] == method
        ]

        if not method_results:
            continue

        count = len(method_results)

        avg_doc_recall = sum(
            r["doc_recall_at_5"]
            for r in method_results
        ) / count

        avg_doc_mrr = sum(
            r["doc_mrr_at_5"]
            for r in method_results
        ) / count

        avg_chunk_recall = sum(
            r["chunk_recall_at_5"]
            for r in method_results
        ) / count

        avg_chunk_mrr = sum(
            r["chunk_mrr_at_5"]
            for r in method_results
        ) / count

        avg_latency = sum(
            r["elapsed_ms"]
            for r in method_results
        ) / count

        print(f"\n========== {method} ==========")

        print(
            f"Document Recall@5：{avg_doc_recall:.4f}"
        )

        print(
            f"Document MRR@5：{avg_doc_mrr:.4f}"
        )

        print(
            f"Chunk Recall@5：{avg_chunk_recall:.4f}"
        )

        print(
            f"Chunk MRR@5：{avg_chunk_mrr:.4f}"
        )

        print(
            f"平均耗时：{avg_latency:.3f} ms"
        )


# ============================================================
# 主函数
# ============================================================

async def main():

    print("=" * 70)
    print("ServicePilot RAG Retrieval Baseline Evaluation")
    print("=" * 70)

    # 1. 加载 Gold Set
    gold_set = load_gold_set()

    print(f"评测问题数量：{len(gold_set)}")
    print(f"检索身份：{VISIBILITY}")
    print(f"Workspace ID：{WORKSPACE_ID}")
    print(f"Retrieval Top-K：{RETRIEVAL_TOP_K}")
    print(f"Evaluation Top-K：{EVALUATION_K}")

    # 2. 校验评测集
    for item in gold_set:

        required_fields = [
            "query_id",
            "question",
            "expected_doc_ids",
            "expected_chunk_ids",
        ]

        missing = [
            field
            for field in required_fields
            if field not in item
        ]

        if missing:
            raise ValueError(
                f"{item.get('query_id', '未知题目')} "
                f"缺少字段：{missing}"
            )

        if not item["expected_doc_ids"]:
            raise ValueError(
                f"{item['query_id']} 的 expected_doc_ids 为空"
            )

        if not item["expected_chunk_ids"]:
            raise ValueError(
                f"{item['query_id']} 的 expected_chunk_ids 为空"
            )

    # 3. 初始化检索服务
    service = RetrievalService()

    evaluation_results = []

    try:

        # 4. 执行 Dense 和 BM25
        for index, item in enumerate(
            gold_set,
            start=1,
        ):

            print("\n" + "=" * 70)

            print(
                f"[{index}/{len(gold_set)}] "
                f"{item['query_id']}"
            )

            print(f"问题：{item['question']}")

            for method in ["DENSE", "BM25"]:

                result = await evaluate_one_query(
                    service=service,
                    item=item,
                    method=method,
                )

                evaluation_results.append(result)

                print(f"\n========== {method} ==========")

                print(
                    "Expected Chunks：",
                    result["expected_chunk_ids"],
                )

                print(
                    "Retrieved Chunks：",
                    result["retrieved_chunk_ids"][:EVALUATION_K],
                )

                print(
                    f"Chunk Recall@5："
                    f"{result['chunk_recall_at_5']:.4f}"
                )

                print(
                    f"Chunk MRR@5："
                    f"{result['chunk_mrr_at_5']:.4f}"
                )

                print(
                    "Expected Documents：",
                    result["expected_doc_ids"],
                )

                print(
                    "Retrieved Documents：",
                    result["retrieved_doc_ids"][:EVALUATION_K],
                )

                print(
                    f"Document Recall@5："
                    f"{result['doc_recall_at_5']:.4f}"
                )

                print(
                    f"Document MRR@5："
                    f"{result['doc_mrr_at_5']:.4f}"
                )

                print(
                    f"耗时：{result['elapsed_ms']} ms"
                )

        # 5. 保存报告
        save_report(evaluation_results)

        # 6. 统计平均指标
        print_summary(evaluation_results)

        print("\n评测完成！")
        print(f"CSV 报告：{REPORT_PATH}")

    finally:
        await service.close()


if __name__ == "__main__":
    asyncio.run(main())
