
import asyncio
import csv
import json
import time
from pathlib import Path
from typing import Any

from services.retrieval_service import RetrievalService
from services.rerank_service import RerankService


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

RANK_CHANGE_REPORT_PATH = (
    REPORT_DIR / "rerank_rank_changes.csv"
)


# ============================================================
# 实验配置
# ============================================================

WORKSPACE_ID = 0
VISIBILITY = "INTERNAL"

RECALL_K = 20

RRF_K = 60

RERANK_CANDIDATE_K = 20

EVALUATION_K = 5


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

    raise ValueError(
        "不支持的评测集格式"
    )


# ============================================================
# RRF 融合
# ============================================================

def rrf_fusion(
    dense_results: list[dict[str, Any]],
    sparse_results: list[dict[str, Any]],
) -> list[dict[str, Any]]:

    fused_results = {}

    retrieval_lists = [
        ("dense_rank", dense_results),
        ("sparse_rank", sparse_results),
    ]

    for rank_field, results in retrieval_lists:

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

            fused_results[chunk_id][rank_field] = rank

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

    top_results = retrieved_doc_ids[:EVALUATION_K]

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
    retrieval_service: RetrievalService,
    rerank_service: RerankService,
    item: dict[str, Any],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:

    query_id = item["query_id"]

    query = item["question"]

    expected_doc_ids = item["expected_doc_ids"]

    print("\n" + "=" * 65)

    print(f"Query ID：{query_id}")

    print(f"问题：{query}")

    # --------------------------------------------------------
    # 1. Dense Search
    # --------------------------------------------------------

    start_time = time.perf_counter()

    dense_results = await retrieval_service.dense_search(
        query=query,
        workspace_id=WORKSPACE_ID,
        visibility=VISIBILITY,
        top_k=RECALL_K,
    )

    dense_elapsed_ms = (
        time.perf_counter() - start_time
    ) * 1000

    # --------------------------------------------------------
    # 2. BM25 Search
    # --------------------------------------------------------

    start_time = time.perf_counter()

    sparse_results = await retrieval_service.sparse_search(
        query=query,
        workspace_id=WORKSPACE_ID,
        visibility=VISIBILITY,
        top_k=RECALL_K,
    )

    sparse_elapsed_ms = (
        time.perf_counter() - start_time
    ) * 1000

    # --------------------------------------------------------
    # 3. RRF Fusion
    # --------------------------------------------------------

    start_time = time.perf_counter()

    fused_results = rrf_fusion(
        dense_results=dense_results,
        sparse_results=sparse_results,
    )

    fusion_elapsed_ms = (
        time.perf_counter() - start_time
    ) * 1000

    # 仅保留融合后的 Chunk Top-20
    candidates = fused_results[:RERANK_CANDIDATE_K]

    if not candidates:

        raise RuntimeError(
            f"{query_id} 没有检索到候选 Chunk"
        )

    # --------------------------------------------------------
    # 4. RRF 原始排名
    # --------------------------------------------------------

    rrf_ranked_results = candidates

    rrf_doc_results = deduplicate_by_doc_id(
        rrf_ranked_results
    )

    rrf_retrieved_doc_ids = [
        result["doc_id"]
        for result in rrf_doc_results[:EVALUATION_K]
    ]

    rrf_recall, rrf_mrr = calculate_metrics(
        retrieved_doc_ids=rrf_retrieved_doc_ids,
        expected_doc_ids=expected_doc_ids,
    )

    # --------------------------------------------------------
    # 5. Reranker
    # --------------------------------------------------------

    documents = [
        result["content"]
        for result in candidates
    ]

    start_time = time.perf_counter()

    rerank_results = await asyncio.to_thread(
        rerank_service.rerank,
        query=query,
        documents=documents,
        top_n=len(documents),
    )

    rerank_elapsed_ms = (
        time.perf_counter() - start_time
    ) * 1000

    # --------------------------------------------------------
    # 6. 恢复 Chunk Metadata
    # --------------------------------------------------------

    reranked_results = []

    for item_result in rerank_results:

        index = item_result["index"]

        candidate = candidates[index]

        reranked_results.append({
            **candidate,
            "rerank_score": item_result["relevance_score"],
        })

    # --------------------------------------------------------
    # 7. Reranker 文档级评价
    # --------------------------------------------------------

    rerank_doc_results = deduplicate_by_doc_id(
        reranked_results
    )

    rerank_retrieved_doc_ids = [
        result["doc_id"]
        for result in rerank_doc_results[:EVALUATION_K]
    ]

    rerank_recall, rerank_mrr = calculate_metrics(
        retrieved_doc_ids=rerank_retrieved_doc_ids,
        expected_doc_ids=expected_doc_ids,
    )

    # --------------------------------------------------------
    # 8. 逐 Chunk 排名变化
    # --------------------------------------------------------

    original_rank_map = {
        result["chunk_id"]: rank
        for rank, result in enumerate(
            candidates,
            start=1,
        )
    }

    rank_change_results = []

    for rerank_rank, result in enumerate(
        reranked_results,
        start=1,
    ):

        original_rank = original_rank_map[
            result["chunk_id"]
        ]

        rank_change_results.append({

            "query_id": query_id,

            "chunk_id": result["chunk_id"],

            "doc_id": result["doc_id"],

            "rrf_rank": original_rank,

            "rerank_rank": rerank_rank,

            "rank_change": original_rank - rerank_rank,

            "rrf_score": result["rrf_score"],

            "rerank_score": result["rerank_score"],

            "is_relevant": (
                result["doc_id"] in expected_doc_ids
            ),

        })

    # --------------------------------------------------------
    # 9. 输出单题结果
    # --------------------------------------------------------

    print("\n========== RRF ==========")

    print(f"Retrieved：{rrf_retrieved_doc_ids}")

    print(f"Recall@5：{rrf_recall:.4f}")

    print(f"MRR@5：{rrf_mrr:.4f}")

    print("\n========== RERANKER ==========")

    print(f"Retrieved：{rerank_retrieved_doc_ids}")

    print(f"Recall@5：{rerank_recall:.4f}")

    print(f"MRR@5：{rerank_mrr:.4f}")

    print("\n========== 耗时 ==========")

    print(f"Dense：{dense_elapsed_ms:.3f} ms")

    print(f"BM25：{sparse_elapsed_ms:.3f} ms")

    print(f"RRF：{fusion_elapsed_ms:.3f} ms")

    print(f"Reranker：{rerank_elapsed_ms:.3f} ms")

    # --------------------------------------------------------
    # 10. 返回结果
    # --------------------------------------------------------

    evaluation_result = {

        "query_id": query_id,

        "query": query,

        "expected_doc_ids": "|".join(expected_doc_ids),

        "rrf_retrieved_doc_ids": "|".join(
            rrf_retrieved_doc_ids
        ),

        "rerank_retrieved_doc_ids": "|".join(
            rerank_retrieved_doc_ids
        ),

        "rrf_recall_at_5": rrf_recall,

        "rrf_mrr_at_5": rrf_mrr,

        "rerank_recall_at_5": rerank_recall,

        "rerank_mrr_at_5": rerank_mrr,

        "dense_elapsed_ms": round(dense_elapsed_ms, 3),

        "sparse_elapsed_ms": round(sparse_elapsed_ms, 3),

        "fusion_elapsed_ms": round(fusion_elapsed_ms, 3),

        "rerank_elapsed_ms": round(rerank_elapsed_ms, 3),

        "rrf_total_elapsed_ms": round(
            dense_elapsed_ms
            + sparse_elapsed_ms
            + fusion_elapsed_ms,
            3,
        ),

        "rerank_total_elapsed_ms": round(
            dense_elapsed_ms
            + sparse_elapsed_ms
            + fusion_elapsed_ms
            + rerank_elapsed_ms,
            3,
        ),

    }

    return evaluation_result, rank_change_results


# ============================================================
# 保存 CSV
# ============================================================

def save_reports(
    evaluation_results: list[dict[str, Any]],
    rank_change_results: list[dict[str, Any]],
):

    REPORT_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    # 1. 逐题指标报告
    evaluation_path = (
        REPORT_DIR / "rerank_evaluation.csv"
    )

    with open(
        evaluation_path,
        "w",
        encoding="utf-8-sig",
        newline="",
    ) as f:

        writer = csv.DictWriter(
            f,
            fieldnames=list(evaluation_results[0].keys()),
        )

        writer.writeheader()

        writer.writerows(evaluation_results)

    # 2. Chunk 排名变化报告
    with open(
        RANK_CHANGE_REPORT_PATH,
        "w",
        encoding="utf-8-sig",
        newline="",
    ) as f:

        fieldnames = list(
            rank_change_results[0].keys()
        )

        writer = csv.DictWriter(
            f,
            fieldnames=fieldnames,
        )

        writer.writeheader()

        writer.writerows(rank_change_results)

    print("\n========== CSV 报告 ==========")

    print(f"逐题指标：{evaluation_path}")

    print(f"排名变化：{RANK_CHANGE_REPORT_PATH}")


# ============================================================
# 主函数
# ============================================================

async def main():

    print("=" * 65)

    print("ServicePilot Reranker Evaluation")

    print("=" * 65)

    gold_set = load_gold_set()

    print(f"评测问题数量：{len(gold_set)}")

    print(f"Dense Top-K：{RECALL_K}")

    print(f"BM25 Top-K：{RECALL_K}")

    print(f"RRF K：{RRF_K}")

    print(f"Reranker Candidate Top-K：{RERANK_CANDIDATE_K}")

    print(f"Evaluation Top-K：{EVALUATION_K}")

    retrieval_service = RetrievalService()

    rerank_service = RerankService()

    evaluation_results = []

    rank_change_results = []

    try:

        for index, item in enumerate(
            gold_set,
            start=1,
        ):

            print(
                f"\n进度：[{index}/{len(gold_set)}]"
            )

            result, rank_changes = await evaluate_one_query(
                retrieval_service=retrieval_service,
                rerank_service=rerank_service,
                item=item,
            )

            evaluation_results.append(result)

            rank_change_results.extend(rank_changes)

        # 保存报告
        save_reports(
            evaluation_results=evaluation_results,
            rank_change_results=rank_change_results,
        )

        # ----------------------------------------------------
        # 整体指标统计
        # ----------------------------------------------------

        count = len(evaluation_results)

        if count == 0:
            raise ValueError("评测集为空")

        avg_rrf_recall = sum(
            item["rrf_recall_at_5"]
            for item in evaluation_results
        ) / count

        avg_rrf_mrr = sum(
            item["rrf_mrr_at_5"]
            for item in evaluation_results
        ) / count

        avg_rerank_recall = sum(
            item["rerank_recall_at_5"]
            for item in evaluation_results
        ) / count

        avg_rerank_mrr = sum(
            item["rerank_mrr_at_5"]
            for item in evaluation_results
        ) / count

        avg_rrf_elapsed = sum(
            item["rrf_total_elapsed_ms"]
            for item in evaluation_results
        ) / count

        avg_rerank_elapsed = sum(
            item["rerank_total_elapsed_ms"]
            for item in evaluation_results
        ) / count

        # ----------------------------------------------------
        # 最终输出
        # ----------------------------------------------------

        print("\n" + "=" * 65)

        print("========== RRF vs RERANKER 最终评测结果 ==========")

        print(f"评测问题数量：{count}")

        print("\n---------- RRF ----------")

        print(f"平均 Recall@5：{avg_rrf_recall:.4f}")

        print(f"平均 MRR@5：{avg_rrf_mrr:.4f}")

        print(f"平均总耗时：{avg_rrf_elapsed:.3f} ms")

        print("\n---------- RRF + RERANKER ----------")

        print(f"平均 Recall@5：{avg_rerank_recall:.4f}")

        print(f"平均 MRR@5：{avg_rerank_mrr:.4f}")

        print(f"平均总耗时：{avg_rerank_elapsed:.3f} ms")

        print("\n---------- 指标变化 ----------")

        print(
            f"Recall@5 变化："
            f"{avg_rerank_recall - avg_rrf_recall:+.4f}"
        )

        print(
            f"MRR@5 变化："
            f"{avg_rerank_mrr - avg_rrf_mrr:+.4f}"
        )

        print(
            f"耗时增加："
            f"{avg_rerank_elapsed - avg_rrf_elapsed:+.3f} ms"
        )

        print("\nReranker 评测完成！")

    finally:

        await retrieval_service.close()

        rerank_service.close()


if __name__ == "__main__":

    asyncio.run(main())
