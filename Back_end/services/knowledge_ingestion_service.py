
import json
from pathlib import Path

from langchain_core.documents import Document

from services.embedding_service import EmbeddingService
from config.milvus_config import create_milvus_client


# 项目路径
BACKEND_DIR = Path(__file__).resolve().parents[1]

# 白名单路径
WHITELIST_PATH = (
    BACKEND_DIR
    / "knowledge"
    / "public_whitelist.json"
)

# Milvus 配置
DATABASE_NAME = "servicepilot"
COLLECTION_NAME = "knowledge_chunks"

# 平台公共知识
PLATFORM_WORKSPACE_ID = 0

# Milvus 批量写入大小
MILVUS_BATCH_SIZE = 50


class KnowledgeIngestionService:
    """知识库批量向量化与入库服务"""

    def __init__(self):
        self.embedding_service = EmbeddingService()
        self.whitelist = self._load_whitelist()

    def _load_whitelist(self) -> list[dict]:
        """读取客户公开知识审批清单"""

        if not WHITELIST_PATH.is_file():
            raise FileNotFoundError(
                f"白名单文件不存在：{WHITELIST_PATH}"
            )

        with WHITELIST_PATH.open(
            "r",
            encoding="utf-8",
        ) as file:
            whitelist = json.load(file)

        if not isinstance(whitelist, list):
            raise ValueError("白名单格式错误，根节点必须是列表")

        return whitelist

    def _build_visibility_map(self) -> dict[str, str]:
        """根据白名单构建 Chunk ID 与可见性映射"""

        visibility_map = {}

        for item in self.whitelist:
            if item.get("review_status") != "APPROVED":
                continue

            if item.get("visibility") != "CUSTOMER":
                continue

            source_chunk_ids = item.get("source_chunk_ids", [])

            if not source_chunk_ids:
                raise ValueError(
                    f"白名单记录缺少 source_chunk_ids："
                    f"{item.get('approval_id')}"
                )

            for chunk_id in source_chunk_ids:
                if chunk_id in visibility_map:
                    raise ValueError(
                        f"Chunk 重复出现在公开白名单中：{chunk_id}"
                    )

                visibility_map[chunk_id] = "CUSTOMER"

        return visibility_map

    def prepare_documents(
        self,
        documents: list[Document],
    ) -> list[dict]:
        """将 LangChain Document 转换为 Milvus 数据"""

        visibility_map = self._build_visibility_map()

        records = []
        found_chunk_ids = set()

        for document in documents:
            metadata = document.metadata
            chunk_id = metadata["chunk_id"]

            if chunk_id in found_chunk_ids:
                raise ValueError(
                    f"发现重复 Chunk ID：{chunk_id}"
                )

            found_chunk_ids.add(chunk_id)

            # 默认 INTERNAL，审批通过后设置为 CUSTOMER
            visibility = visibility_map.get(
                chunk_id,
                "INTERNAL",
            )

            records.append({
                "chunk_id": chunk_id,
                "doc_id": metadata["doc_id"],
                "content": document.page_content,
                "workspace_id": PLATFORM_WORKSPACE_ID,
                "visibility": visibility,
                "version": metadata["version"],
                "title": metadata["title"],
                "module": metadata["module"],
                "doc_type": metadata["doc_type"],
                "source": metadata["source"],
                "chunk_index": metadata["chunk_index"],
            })

        # 检查白名单中的 Chunk 是否全部存在
        missing_chunk_ids = (
            set(visibility_map.keys()) - found_chunk_ids
        )

        if missing_chunk_ids:
            raise ValueError(
                f"以下公开 Chunk 未在切分结果中找到："
                f"{sorted(missing_chunk_ids)}"
            )

        return records

    async def ingest_documents(
        self,
        documents: list[Document],
    ) -> dict:
        """批量生成 Dense Vector 并写入 Milvus"""

        if not documents:
            raise ValueError("没有可入库的 Document")

        client = create_milvus_client()

        try:
            # 1. 切换到目标 Database
            await client.use_database(
                db_name=DATABASE_NAME
            )

            # 2. 转换 Document 为 Milvus records
            records = self.prepare_documents(documents)

            print(f"待入库 Chunk 数量：{len(records)}")

            # 3. 提取文本
            texts = [
                record["content"]
                for record in records
            ]

            # 4. 批量生成 Dense Vector
            print("\n开始生成 Dense Vector...")

            embeddings = self.embedding_service.embed_texts(
                texts=texts,
                batch_size=10,
            )

            if len(embeddings) != len(records):
                raise RuntimeError(
                    "Embedding 数量与 Chunk 数量不一致"
                )

            print(f"Dense Vector 生成成功：{len(embeddings)}")

            # 5. 将 Dense Vector 写入对应记录
            for record, embedding in zip(records, embeddings):
                record["dense_vector"] = embedding

            # 6. 批量 Upsert 到 Milvus
            # sparse_vector 由 Milvus BM25 Function 自动生成
            total = len(records)
            batch_count = 0

            print("\n开始写入 Milvus...")

            for start in range(0, total, MILVUS_BATCH_SIZE):
                batch = records[
                    start:start + MILVUS_BATCH_SIZE
                ]

                result = await client.upsert(
                    collection_name=COLLECTION_NAME,
                    data=batch,
                )

                batch_count += 1

                print(
                    f"第 {batch_count} 批写入完成："
                    f"{len(batch)} 条"
                )

            print("\n========== 入库完成 ==========")
            print(f"总 Chunk 数量：{total}")
            print(f"Dense Vector 数量：{len(embeddings)}")
            print(f"Milvus 写入批次：{batch_count}")

            return {
                "total": total,
                "embedding_count": len(embeddings),
                "batch_count": batch_count,
            }

        finally:
            await client.close()

    def close(self):
        """释放 Embedding 客户端"""

        self.embedding_service.close()
