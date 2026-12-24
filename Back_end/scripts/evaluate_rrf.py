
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
REPORT_PATH = REPORT_DIR / "rrf_evaluation.csv"


# ============================================================
# 检索配置
# ============================================================

WORKSPACE_ID = 0
VISIBILITY = "INTERNAL"

RECALL_K = 20
EVALUATION_K = 5

RRF_K = 60


# ============================================================
# 读取评测集
# ============================================================

def load_gold_set() -> list[dict[str, Any]]:

    if not GOLD_SET_PATH.exists():
        raise FileNotFoundError(
            f"评测集不存在：{GOLD_SET_PATH}"
        )

    with open(
        GOLD_SET_PATH,
        "r",
        encoding="utf-8",
    ) as f:
        data = json.load(f)

    if isinstance(data, dict):
        queries = data.get("queries")

        if not isinstance(queries, list):
            raise ValueError(
                "评测集缺少 queries 数组"
            )

        return queries

    if isinstance(data, list):
        return data

    raise ValueError("不支持的评测集格式")


# ============================================================
# RRF 融合
# ============================================================

def rrf_fusion(
    dense_results: list[dict[str, Any]],
    sparse_results: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """
    按 chunk_id 执行 RRF 融合。

    同一个 Chunk 在 Dense 和 BM25 中都出现时，
    累加两路 RRF 分数。

    最终按照 RRF Score 降序排列。
    """

    fused_results = {}

    retrieval_lists = [
        dense_results,
        sparse_results,
    ]

    for results in retrieval_lists:

        for rank, result in enumerate(
            results,
            start=1,
        ):

            chunk_id = result["chunk_id"]

            if chunk_id not in fused_results:

                fused_results[chunk_id] = {
                    **result,
                    "rrf_score": 0.0,
                    "dense_rank": None,
                    "sparse_rank": None,
                }

            fused_results[chunk_id]["rrf_score"] += (
                1.0 / (RRF_K + rank)
            )

    # 恢复两路原始排名
    for rank, result in enumerate(
        dense_results,
        start=1,
    ):
        fused_results[
            result["chunk_id"]
        ]["dense_rank"] = rank

    for rank, result in enumerate(
        sparse_results,
        start=1,
    ):
        fused_results[
            result["chunk_id"]
        ]["sparse_rank"] = rank

    # 按融合分数排序
    return sorted(
        fused_results.values(),
        key=lambda x: x["rrf_score"],
        reverse=True,
    )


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
# 评价指标
# ============================================================

def calculate_metrics(
    retrieved_doc_ids: list[str],
    expected_doc_ids: list[str],
) -> tuple[float, float]:

    expected_set = set(expected_doc_ids)

    if not expected_set:
        raise ValueError(
            "expected_doc_ids 不能为空"
        )

    top_results = retrieved_doc_ids[
        :EVALUATION_K
    ]

    hit_count = len(
        set(top_results) & expected_set
    )

    recall = hit_count / len(expected_set)

    reciprocal_rank = 0.0

    for rank, doc_id in enumerate(
        top_results,
        start=1,
    ):

        if doc_id in expected_set:
            reciprocal_rank = 1.0 / rank
            break

    return recall, reciprocal_rank


# ============================================================
# 单题评测
# ============================================================


async def evaluate_one_query(
    service: RetrievalService,
    item: dict[str, Any],
) -> dict[str, Any]:

    query_id = item["query_id"]
    query = item["question"]
    expected_doc_ids = item["expected_doc_ids"]

    print("\n" + "=" * 65)
    print(f"Query ID：{query_id}")
    print(f"问题：{query}")

    # 1. Dense Search
    start_time = time.perf_counter()

    dense_results = await service.dense_search(
        query=query,
        workspace_id=WORKSPACE_ID,
        visibility=VISIBILITY,
        top_k=RECALL_K,
    )

    dense_elapsed_ms = (
        time.perf_counter() - start_time
    ) * 1000

    # 2. BM25 Search
    start_time = time.perf_counter()

    sparse_results = await service.sparse_search(
        query=query,
        workspace_id=WORKSPACE_ID,
        visibility=VISIBILITY,
        top_k=RECALL_K,
    )

    sparse_elapsed_ms = (
        time.perf_counter() - start_time
    ) * 1000

    # 3. RRF Fusion
    start_time = time.perf_counter()

    fused_results = rrf_fusion(
        dense_results=dense_results,
        sparse_results=sparse_results,
    )

    fusion_elapsed_ms = (
        time.perf_counter() - start_time
    ) * 1000

    # 4. 文档级去重
    unique_results = deduplicate_by_doc_id(
        fused_results
    )

    # 5. 取文档级 Top 5
    top_results = unique_results[:EVALUATION_K]

    retrieved_doc_ids = [
        result["doc_id"]
        for result in top_results
    ]

    # 6. 计算指标
    recall, mrr = calculate_metrics(
        retrieved_doc_ids=retrieved_doc_ids,
        expected_doc_ids=expected_doc_ids,
    )

    expected_set = set(expected_doc_ids)

    hit_doc_ids = [
        doc_id
        for doc_id in retrieved_doc_ids
        if doc_id in expected_set
    ]

    # 7. 输出统计
    print("\n========== 检索统计 ==========")

    print(f"Dense Chunk 数量：{len(dense_results)}")
    print(f"BM25 Chunk 数量：{len(sparse_results)}")
    print(f"融合后 Chunk 数量：{len(fused_results)}")
    print(f"去重后 Document 数量：{len(unique_results)}")

    print("\n========== 文档级 RRF Top 5 ==========")

    for rank, result in enumerate(
        top_results,
        start=1,
    ):

        print(
            f"Rank {rank} | "
            f"Doc ID: {result['doc_id']} | "
            f"代表 Chunk: {result['chunk_id']} | "
            f"RRF Score: {result['rrf_score']:.6f} | "
            f"Dense Rank: {result['dense_rank']} | "
            f"BM25 Rank: {result['sparse_rank']}"
        )

    print("\n========== 评测指标 ==========")

    print(f"Expected：{expected_doc_ids}")
    print(f"Retrieved：{retrieved_doc_ids}")
    print(f"Hit：{hit_doc_ids}")
    print(f"Recall@5：{recall:.4f}")
    print(f"MRR@5：{mrr:.4f}")

    print("\n========== 耗时 ==========")

    print(f"Dense：{dense_elapsed_ms:.3f} ms")
    print(f"BM25：{sparse_elapsed_ms:.3f} ms")
    print(f"RRF：{fusion_elapsed_ms:.3f} ms")

    return {
        "query_id": query_id,
        "query": query,
        "expected_doc_ids": expected_doc_ids,
        "retrieved_doc_ids": retrieved_doc_ids,
        "hit_doc_ids": hit_doc_ids,
        "dense_chunk_count": len(dense_results),
        "sparse_chunk_count": len(sparse_results),
        "fused_chunk_count": len(fused_results),
        "unique_doc_count": len(unique_results),
        "recall_at_5": recall,
        "mrr_at_5": mrr,
        "dense_elapsed_ms": round(dense_elapsed_ms, 3),
        "sparse_elapsed_ms": round(sparse_elapsed_ms, 3),
        "fusion_elapsed_ms": round(fusion_elapsed_ms, 3),
        "total_elapsed_ms": round(
            dense_elapsed_ms
            + sparse_elapsed_ms
            + fusion_elapsed_ms,
            3,
        ),
    }



# ============================================================
# CSV 导出
# ============================================================

def save_report(
    results: list[dict[str, Any]],
):

    REPORT_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    fieldnames = [
        "query_id",
        "query",
        "expected_doc_ids",
        "retrieved_doc_ids",
        "hit_doc_ids",
        "dense_chunk_count",
        "sparse_chunk_count",
        "fused_chunk_count",
        "unique_doc_count",
        "recall_at_5",
        "mrr_at_5",
        "dense_elapsed_ms",
        "sparse_elapsed_ms",
        "fusion_elapsed_ms",
        "total_elapsed_ms",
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

        for result in results:

            row = result.copy()

            row["expected_doc_ids"] = "|".join(
                row["expected_doc_ids"]
            )

            row["retrieved_doc_ids"] = "|".join(
                row["retrieved_doc_ids"]
            )

            row["hit_doc_ids"] = "|".join(
                row["hit_doc_ids"]
            )

            writer.writerow(row)


# ============================================================
# 主函数
# ============================================================

async def main():

    print("=" * 65)
    print("ServicePilot RRF Evaluation")
    print("=" * 65)

    gold_set = load_gold_set()

    print(f"评测问题数量：{len(gold_set)}")
    print(f"Dense Top-K：{RECALL_K}")
    print(f"BM25 Top-K：{RECALL_K}")
    print(f"RRF K：{RRF_K}")
    print(f"最终评价 Top-K：{EVALUATION_K}")
    print(f"Workspace ID：{WORKSPACE_ID}")
    print(f"Visibility：{VISIBILITY}")

    service = RetrievalService()

    evaluation_results = []

    try:

        for index, item in enumerate(
            gold_set,
            start=1,
        ):

            print(
                f"\n[{index}/{len(gold_set)}]"
            )

            result = await evaluate_one_query(
                service=service,
                item=item,
            )

            evaluation_results.append(result)

        # 保存 CSV
        save_report(evaluation_results)

        # ----------------------------------------------------
        # 整体指标统计
        # ----------------------------------------------------

        avg_recall = sum(
            item["recall_at_5"]
            for item in evaluation_results
        ) / len(evaluation_results)

        avg_mrr = sum(
            item["mrr_at_5"]
            for item in evaluation_results
        ) / len(evaluation_results)

        avg_elapsed = sum(
            item["total_elapsed_ms"]
            for item in evaluation_results
        ) / len(evaluation_results)

        print("\n" + "=" * 65)
        print("========== RRF 最终评测结果 ==========")

        print(f"评测问题数量：{len(evaluation_results)}")
        print(f"平均 Recall@5：{avg_recall:.4f}")
        print(f"平均 MRR@5：{avg_mrr:.4f}")
        print(f"平均总耗时：{avg_elapsed:.3f} ms")

        print(f"\nCSV 报告：{REPORT_PATH}")

        print("\nRRF 评测完成！")

    finally:
        await service.close()


if __name__ == "__main__":
    asyncio.run(main())
