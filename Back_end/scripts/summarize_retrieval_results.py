
import csv
from pathlib import Path
from collections import defaultdict
from typing import Any


# ============================================================
# 路径配置
# ============================================================

BASE_DIR = Path(__file__).resolve().parents[1]

REPORT_DIR = BASE_DIR / "reports"

BASELINE_PATH = REPORT_DIR / "retrieval_baseline.csv"
RRF_PATH = REPORT_DIR / "rrf_evaluation.csv"
RERANK_PATH = REPORT_DIR / "rerank_evaluation.csv"

COMPARE_PATH = REPORT_DIR / "retrieval_compare.csv"

DETAIL_PATH = (
    REPORT_DIR / "retrieval_comparison_detail.csv"
)


# ============================================================
# 实验配置
# ============================================================

EVALUATION_K = 5

RECALL_K = 20

RRF_K = 60

RERANK_CANDIDATE_K = 20

EXPECTED_QUERY_COUNT = 20


# ============================================================
# CSV 读取
# ============================================================

def load_csv(path: Path) -> list[dict[str, Any]]:

    if not path.exists():
        raise FileNotFoundError(
            f"实验报告不存在：{path}"
        )

    with open(
        path,
        "r",
        encoding="utf-8-sig",
        newline="",
    ) as f:

        reader = csv.DictReader(f)

        return list(reader)


def parse_id_list(value: str) -> list[str]:

    if not value:
        return []

    return [
        item.strip()
        for item in value.split("|")
        if item.strip()
    ]


def validate_unique_query_ids(
    results: list[dict[str, Any]],
    source_name: str,
):

    query_ids = [
        item["query_id"]
        for item in results
    ]

    if len(query_ids) != len(set(query_ids)):

        raise ValueError(
            f"{source_name} 存在重复 Query ID"
        )


# ============================================================
# 数据一致性检查
# ============================================================

def validate_query_consistency(
    baseline_results,
    rrf_results,
    rerank_results,
):

    # Dense / BM25 各有 20 条
    baseline_by_method = defaultdict(dict)

    for item in baseline_results:

        method = item["method"]

        query_id = item["query_id"]

        if query_id in baseline_by_method[method]:

            raise ValueError(
                f"{method} 存在重复题目：{query_id}"
            )

        baseline_by_method[method][query_id] = item

    dense = baseline_by_method["DENSE"]
    bm25 = baseline_by_method["BM25"]

    rrf = {
        item["query_id"]: item
        for item in rrf_results
    }

    rerank = {
        item["query_id"]: item
        for item in rerank_results
    }

    if set(dense) != set(bm25):

        raise ValueError(
            "Dense 和 BM25 的 Query ID 不一致"
        )

    if set(dense) != set(rrf):

        raise ValueError(
            "Baseline 和 RRF 的 Query ID 不一致"
        )

    if set(dense) != set(rerank):

        raise ValueError(
            "Baseline 和 Reranker 的 Query ID 不一致"
        )

    if len(dense) != EXPECTED_QUERY_COUNT:

        raise ValueError(
            f"预期 {EXPECTED_QUERY_COUNT} 道题，"
            f"实际得到 {len(dense)} 道"
        )

    # 逐题检查问题文本和 Ground Truth
    for query_id in dense:

        records = [
            dense[query_id],
            bm25[query_id],
            rrf[query_id],
            rerank[query_id],
        ]

        questions = {
            item["query"]
            for item in records
        }

        if len(questions) != 1:

            raise ValueError(
                f"{query_id} 的 Question 不一致"
            )

        expected_docs = []

        expected_docs.append(
            parse_id_list(
                dense[query_id]["expected_doc_ids"]
            )
        )

        expected_docs.append(
            parse_id_list(
                bm25[query_id]["expected_doc_ids"]
            )
        )

        expected_docs.append(
            parse_id_list(
                rrf[query_id]["expected_doc_ids"]
            )
        )

        expected_docs.append(
            parse_id_list(
                rerank[query_id]["expected_doc_ids"]
            )
        )

        if not all(
            docs == expected_docs[0]
            for docs in expected_docs
        ):

            raise ValueError(
                f"{query_id} 的 Ground Truth 不一致"
            )

        # 验证原始 RRF 与配对 RRF 的 Document Top-5
        original_rrf_docs = parse_id_list(
            rrf[query_id]["retrieved_doc_ids"]
        )[:EVALUATION_K]

        paired_rrf_docs = parse_id_list(
            rerank[query_id]["rrf_retrieved_doc_ids"]
        )[:EVALUATION_K]

        if original_rrf_docs != paired_rrf_docs:

            raise ValueError(
                f"{query_id} 的原始 RRF 与配对 RRF "
                f"Document Top-{EVALUATION_K} 不一致"
            )

    print("Query ID 检查：通过")

    print("Question 检查：通过")

    print("Ground Truth 检查：通过")

    print("RRF Top-5 配对检查：通过")


# ============================================================
# Document 级指标重新计算
# ============================================================

def calculate_metrics(
    retrieved_doc_ids: list[str],
    expected_doc_ids: list[str],
):

    if not expected_doc_ids:

        raise ValueError(
            "expected_doc_ids 不能为空"
        )

    top_results = retrieved_doc_ids[:EVALUATION_K]

    expected_set = set(expected_doc_ids)

    hit_count = len(
        set(top_results) & expected_set
    )

    recall = hit_count / len(expected_set)

    mrr = 0.0

    for rank, doc_id in enumerate(
        top_results,
        start=1,
    ):

        if doc_id in expected_set:

            mrr = 1.0 / rank

            break

    return recall, mrr


def verify_saved_metrics(
    saved_recall: float,
    saved_mrr: float,
    calculated_recall: float,
    calculated_mrr: float,
    query_id: str,
    method: str,
):

    if abs(
        saved_recall - calculated_recall
    ) > 0.00011:

        raise ValueError(
            f"{query_id} {method} Recall 指标不一致"
        )

    if abs(
        saved_mrr - calculated_mrr
    ) > 0.00011:

        raise ValueError(
            f"{query_id} {method} MRR 指标不一致"
        )


# ============================================================
# 统一整理四种方案
# ============================================================

def build_comparison_data(
    baseline_results,
    rrf_results,
    rerank_results,
):

    baseline_by_method = defaultdict(dict)

    for item in baseline_results:

        baseline_by_method[item["method"]][
            item["query_id"]
        ] = item

    rrf_by_id = {
        item["query_id"]: item
        for item in rrf_results
    }

    rerank_by_id = {
        item["query_id"]: item
        for item in rerank_results
    }

    detail_results = []

    for query_id in sorted(rrf_by_id):

        dense = baseline_by_method["DENSE"][query_id]

        bm25 = baseline_by_method["BM25"][query_id]

        rrf = rrf_by_id[query_id]

        rerank = rerank_by_id[query_id]

        expected_docs = parse_id_list(
            dense["expected_doc_ids"]
        )

        methods = {

            "DENSE": {
                "retrieved": parse_id_list(
                    dense["retrieved_doc_ids"]
                ),
                "elapsed_ms": float(
                    dense["elapsed_ms"]
                ),
                "saved_recall": float(
                    dense["doc_recall_at_5"]
                ),
                "saved_mrr": float(
                    dense["doc_mrr_at_5"]
                ),
            },

            "BM25": {
                "retrieved": parse_id_list(
                    bm25["retrieved_doc_ids"]
                ),
                "elapsed_ms": float(
                    bm25["elapsed_ms"]
                ),
                "saved_recall": float(
                    bm25["doc_recall_at_5"]
                ),
                "saved_mrr": float(
                    bm25["doc_mrr_at_5"]
                ),
            },

            "RRF": {
                "retrieved": parse_id_list(
                    rerank["rrf_retrieved_doc_ids"]
                ),
                "elapsed_ms": float(
                    rerank["rrf_total_elapsed_ms"]
                ),
                "saved_recall": float(
                    rerank["rrf_recall_at_5"]
                ),
                "saved_mrr": float(
                    rerank["rrf_mrr_at_5"]
                ),
            },

            "RRF_RERANKER": {
                "retrieved": parse_id_list(
                    rerank["rerank_retrieved_doc_ids"]
                ),
                "elapsed_ms": float(
                    rerank["rerank_total_elapsed_ms"]
                ),
                "saved_recall": float(
                    rerank["rerank_recall_at_5"]
                ),
                "saved_mrr": float(
                    rerank["rerank_mrr_at_5"]
                ),
            },

        }

        row = {

            "query_id": query_id,

            "question": dense["query"],

            "expected_doc_ids": "|".join(
                expected_docs
            ),

        }

        for method, data in methods.items():

            recall, mrr = calculate_metrics(
                retrieved_doc_ids=data["retrieved"],
                expected_doc_ids=expected_docs,
            )

            # 检查 CSV 保存的指标是否正确
            verify_saved_metrics(
                saved_recall=data["saved_recall"],
                saved_mrr=data["saved_mrr"],
                calculated_recall=recall,
                calculated_mrr=mrr,
                query_id=query_id,
                method=method,
            )

            row[f"{method.lower()}_retrieved_doc_ids"] = (
                "|".join(
                    data["retrieved"][:EVALUATION_K]
                )
            )

            row[f"{method.lower()}_recall_at_5"] = recall

            row[f"{method.lower()}_mrr_at_5"] = mrr

            row[f"{method.lower()}_elapsed_ms"] = round(
                data["elapsed_ms"],
                3,
            )

        detail_results.append(row)

    return detail_results


# ============================================================
# 汇总统计
# ============================================================

def build_summary(detail_results):

    methods = [
        "DENSE",
        "BM25",
        "RRF",
        "RRF_RERANKER",
    ]

    summary_results = []

    count = len(detail_results)

    for method in methods:

        prefix = method.lower()

        recalls = [
            row[f"{prefix}_recall_at_5"]
            for row in detail_results
        ]

        mrrs = [
            row[f"{prefix}_mrr_at_5"]
            for row in detail_results
        ]

        latencies = [
            row[f"{prefix}_elapsed_ms"]
            for row in detail_results
        ]

        avg_recall = sum(recalls) / count

        avg_mrr = sum(mrrs) / count

        avg_latency = sum(latencies) / count

        summary_results.append({

            "method": method,

            "query_count": count,

            "evaluation_level": "Document",

            "evaluation_k": EVALUATION_K,

            "avg_recall_at_5": round(
                avg_recall,
                4,
            ),

            "avg_mrr_at_5": round(
                avg_mrr,
                4,
            ),

            "avg_elapsed_ms": round(
                avg_latency,
                3,
            ),

            "workspace_id": 0,

            "visibility": "INTERNAL",

            "dense_top_k": RECALL_K,

            "bm25_top_k": RECALL_K,

            "rrf_k": RRF_K,

            "rerank_candidate_k": (
                RERANK_CANDIDATE_K
                if method == "RRF_RERANKER"
                else ""
            ),

        })

    return summary_results


# ============================================================
# 保存 CSV
# ============================================================

def save_csv(
    path: Path,
    results: list[dict[str, Any]],
):

    if not results:

        raise ValueError(
            f"没有可保存的数据：{path}"
        )

    with open(
        path,
        "w",
        encoding="utf-8-sig",
        newline="",
    ) as f:

        writer = csv.DictWriter(
            f,
            fieldnames=list(results[0].keys()),
        )

        writer.writeheader()

        writer.writerows(results)


# ============================================================
# 打印最终结果
# ============================================================

def print_summary(summary_results):

    print("\n" + "=" * 90)

    print("ServicePilot 四种检索方案对比")

    print("=" * 90)

    print(
        f"{'Method':<18}"
        f"{'Recall@5':<15}"
        f"{'MRR@5':<15}"
        f"{'Latency(ms)':<15}"
    )

    print("-" * 90)

    for item in summary_results:

        print(
            f"{item['method']:<18}"
            f"{item['avg_recall_at_5']:<15.4f}"
            f"{item['avg_mrr_at_5']:<15.4f}"
            f"{item['avg_elapsed_ms']:<15.3f}"
        )

    print("-" * 90)


# ============================================================
# 主函数
# ============================================================

def main():

    print("=" * 90)

    print("ServicePilot Retrieval Comparison")

    print("=" * 90)

    # 1. 加载实验数据

    baseline_results = load_csv(
        BASELINE_PATH
    )

    rrf_results = load_csv(
        RRF_PATH
    )

    rerank_results = load_csv(
        RERANK_PATH
    )

    print(
        f"Baseline 数据量：{len(baseline_results)}"
    )

    print(
        f"RRF 数据量：{len(rrf_results)}"
    )

    print(
        f"Reranker 数据量：{len(rerank_results)}"
    )

    # 2. 检查 Query 和 Ground Truth

    validate_query_consistency(
        baseline_results=baseline_results,
        rrf_results=rrf_results,
        rerank_results=rerank_results,
    )

    # 3. 整理逐题对比数据，并重新计算指标

    detail_results = build_comparison_data(
        baseline_results=baseline_results,
        rrf_results=rrf_results,
        rerank_results=rerank_results,
    )

    print("\n逐题指标重新计算：通过")

    # 4. 汇总平均指标

    summary_results = build_summary(
        detail_results
    )

    # 5. 保存报告

    REPORT_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    save_csv(
        COMPARE_PATH,
        summary_results,
    )

    save_csv(
        DETAIL_PATH,
        detail_results,
    )

    # 6. 输出最终结果

    print_summary(
        summary_results
    )

    print("\n========== 报告生成完成 ==========")

    print(f"汇总报告：{COMPARE_PATH}")

    print(f"逐题报告：{DETAIL_PATH}")


if __name__ == "__main__":

    main()
