
import asyncio
from typing import Any

from pymilvus import AnnSearchRequest, RRFRanker

from config.milvus_config import create_milvus_client
from services.embedding_service import EmbeddingService
from services.rerank_service import RerankService


DATABASE_NAME = "servicepilot"
COLLECTION_NAME = "knowledge_chunks"


class RetrievalService:
    """知识库统一检索服务"""

    def __init__(self):
        self.client = create_milvus_client()
        self.embedding_service = EmbeddingService()
        self.rerank_service = RerankService()

    async def retrieve(
        self,
        query: str,
        workspace_id: int,
        visibility: str = "CUSTOMER",
        top_k: int = 5,
        recall_k: int = 10,
    ) -> list[dict[str, Any]]:
        """
        执行 Dense + Sparse + RRF + Reranker 检索
        """

        if not query or not query.strip():
            raise ValueError("Query 不能为空")

        if visibility not in {"CUSTOMER", "INTERNAL"}:
            raise ValueError("不支持的 visibility")

        if workspace_id < 0:
            raise ValueError("workspace_id 不能小于 0")

        if top_k <= 0 or recall_k <= 0:
            raise ValueError("top_k 和 recall_k 必须大于 0")

        # 1. 切换 Database
        await self.client.use_database(
            db_name=DATABASE_NAME
        )

        # 2. 加载 Collection
        await self.client.load_collection(
            collection_name=COLLECTION_NAME
        )

        # 3. 构建权限过滤条件
        if visibility == "CUSTOMER":
            visibility_filter = 'visibility == "CUSTOMER"'
        else:
            visibility_filter = (
                'visibility in ["CUSTOMER", "INTERNAL"]'
            )

        filter_expr = (
            f"workspace_id == {workspace_id} "
            f"and {visibility_filter}"
        )

        # 4. Query Embedding
        query_vectors = self.embedding_service.embed_texts(
            texts=[query]
        )

        query_vector = query_vectors[0]

        # 5. Dense Search Request
        dense_request = AnnSearchRequest(
            data=[query_vector],
            anns_field="dense_vector",
            param={
                "metric_type": "COSINE",
                "params": {},
            },
            limit=recall_k,
            expr=filter_expr,
        )

        # 6. Sparse Search Request
        sparse_request = AnnSearchRequest(
            data=[query],
            anns_field="sparse_vector",
            param={
                "metric_type": "BM25",
                "params": {},
            },
            limit=recall_k,
            expr=filter_expr,
        )

        # 7. RRF 融合
        ranker = RRFRanker(k=60)

        hybrid_results = await self.client.hybrid_search(
            collection_name=COLLECTION_NAME,
            reqs=[
                dense_request,
                sparse_request,
            ],
            ranker=ranker,
            limit=recall_k,
            output_fields=[
                "chunk_id",
                "doc_id",
                "title",
                "content",
                "visibility",
                "workspace_id",
                "version",
                "module",
                "doc_type",
                "source",
                "chunk_index",
            ],
        )

        candidates = [
            {
                "entity": item["entity"],
                "rrf_score": item["distance"],
            }
            for item in hybrid_results[0]
        ]

        if not candidates:
            return []

        # 8. 准备 Reranker 输入
        documents = [
            item["entity"]["content"]
            for item in candidates
        ]

        # 9. 调用 Reranker
        # RerankService 是同步方法，放入线程池执行
        rerank_results = await asyncio.to_thread(
            self.rerank_service.rerank,
            query=query,
            documents=documents,
            top_n=min(top_k, len(documents)),
        )

        # 10. 恢复原始 Chunk Metadata
        final_results = []

        for item in rerank_results:
            index = item["index"]

            candidate = candidates[index]

            final_results.append({
                "chunk_id": candidate["entity"]["chunk_id"],
                "doc_id": candidate["entity"]["doc_id"],
                "title": candidate["entity"]["title"],
                "content": candidate["entity"]["content"],
                "visibility": candidate["entity"]["visibility"],
                "workspace_id": candidate["entity"]["workspace_id"],
                "version": candidate["entity"]["version"],
                "module": candidate["entity"]["module"],
                "doc_type": candidate["entity"]["doc_type"],
                "source": candidate["entity"]["source"],
                "chunk_index": candidate["entity"]["chunk_index"],
                "rrf_score": candidate["rrf_score"],
                "rerank_score": item["relevance_score"],
            })

        return final_results

    async def close(self):
        """释放资源"""

        await self.client.close()
        self.embedding_service.close()
        self.rerank_service.close()

    async def dense_search(
        self,
        query: str,
        workspace_id: int,
        visibility: str = "CUSTOMER",
        top_k: int = 5,
    ) -> list[dict[str, Any]]:
        """仅执行 Dense Vector Search，不进行融合和重排序"""

        if not query or not query.strip():
            raise ValueError("Query 不能为空")

        if visibility not in {"CUSTOMER", "INTERNAL"}:
            raise ValueError("不支持的 visibility")

        if workspace_id < 0:
            raise ValueError("workspace_id 不能小于 0")

        if top_k <= 0:
            raise ValueError("top_k 必须大于 0")

        # 1. 切换 Database
        await self.client.use_database(
            db_name=DATABASE_NAME
        )

        # 2. 加载 Collection
        await self.client.load_collection(
            collection_name=COLLECTION_NAME
        )

        # 3. 构建权限过滤条件
        if visibility == "CUSTOMER":
            visibility_filter = 'visibility == "CUSTOMER"'
        else:
            visibility_filter = (
                'visibility in ["CUSTOMER", "INTERNAL"]'
            )

        filter_expr = (
            f"workspace_id == {workspace_id} "
            f"and {visibility_filter}"
        )

        # 4. 生成 Query Embedding
        query_vectors = self.embedding_service.embed_texts(
            texts=[query]
        )

        query_vector = query_vectors[0]

        # 5. 执行 Dense Search
        search_results = await self.client.search(
            collection_name=COLLECTION_NAME,
            data=[query_vector],
            anns_field="dense_vector",
            search_params={
                "metric_type": "COSINE",
                "params": {},
            },
            limit=top_k,
            filter=filter_expr,
            output_fields=[
                "chunk_id",
                "doc_id",
                "title",
                "content",
                "visibility",
                "workspace_id",
                "version",
                "module",
                "doc_type",
                "source",
                "chunk_index",
            ],
        )

        # 6. 整理检索结果
        results = []

        for item in search_results[0]:
            entity = item["entity"]

            results.append({
                "chunk_id": entity["chunk_id"],
                "doc_id": entity["doc_id"],
                "title": entity["title"],
                "content": entity["content"],
                "visibility": entity["visibility"],
                "workspace_id": entity["workspace_id"],
                "version": entity["version"],
                "module": entity["module"],
                "doc_type": entity["doc_type"],
                "source": entity["source"],
                "chunk_index": entity["chunk_index"],
                "score": item["distance"],
            })

        return results


    async def sparse_search(
        self,
        query: str,
        workspace_id: int,
        visibility: str = "CUSTOMER",
        top_k: int = 5,
    ) -> list[dict[str, Any]]:
        """仅执行 BM25 Sparse Search，不进行融合和重排序"""

        if not query or not query.strip():
            raise ValueError("Query 不能为空")

        if visibility not in {"CUSTOMER", "INTERNAL"}:
            raise ValueError("不支持的 visibility")

        if workspace_id < 0:
            raise ValueError("workspace_id 不能小于 0")

        if top_k <= 0:
            raise ValueError("top_k 必须大于 0")

        # 1. 切换 Database
        await self.client.use_database(
            db_name=DATABASE_NAME
        )

        # 2. 加载 Collection
        await self.client.load_collection(
            collection_name=COLLECTION_NAME
        )

        # 3. 构建权限过滤条件
        if visibility == "CUSTOMER":
            visibility_filter = 'visibility == "CUSTOMER"'
        else:
            visibility_filter = (
                'visibility in ["CUSTOMER", "INTERNAL"]'
            )

        filter_expr = (
            f"workspace_id == {workspace_id} "
            f"and {visibility_filter}"
        )

        # 4. 执行 BM25 Sparse Search
        search_results = await self.client.search(
            collection_name=COLLECTION_NAME,
            data=[query],
            anns_field="sparse_vector",
            search_params={
                "metric_type": "BM25",
                "params": {},
            },
            limit=top_k,
            filter=filter_expr,
            output_fields=[
                "chunk_id",
                "doc_id",
                "title",
                "content",
                "visibility",
                "workspace_id",
                "version",
                "module",
                "doc_type",
                "source",
                "chunk_index",
            ],
        )

        # 5. 整理检索结果
        results = []

        for item in search_results[0]:
            entity = item["entity"]

            results.append({
                "chunk_id": entity["chunk_id"],
                "doc_id": entity["doc_id"],
                "title": entity["title"],
                "content": entity["content"],
                "visibility": entity["visibility"],
                "workspace_id": entity["workspace_id"],
                "version": entity["version"],
                "module": entity["module"],
                "doc_type": entity["doc_type"],
                "source": entity["source"],
                "chunk_index": entity["chunk_index"],
                "score": item["distance"],
            })

        return results
