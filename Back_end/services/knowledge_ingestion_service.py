
import hashlib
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

    @staticmethod
    def _review_index(whitelist: list[dict]) -> dict[str, dict]:
        index = {}
        approvals = set()
        for item in whitelist:
            if not isinstance(item, dict):
                raise ValueError("审批记录必须是对象")
            ids = item.get("source_chunk_ids")
            approval = item.get("approval_id")
            if not isinstance(ids, list) or len(ids) != 1 or not isinstance(ids[0], str):
                raise ValueError("新版清单每条记录须绑定一个片段")
            key = ids[0]
            if not isinstance(approval, str) or not approval.strip() or approval in approvals or key in index:
                raise ValueError(f"审批 ID 无效或记录重复 {key}")
            if item.get("visibility") != "CUSTOMER" or item.get("review_status") not in ("APPROVED", "PENDING", "REJECTED"):
                raise ValueError(f"审批范围或状态无效 {key}")
            mode = item.get("mode")
            if mode not in ("PUBLIC", "SANITIZED"):
                raise ValueError(f"未知公开方式 {key}")
            if mode == "SANITIZED":
                body = item.get("public_content")
                if not isinstance(body, str) or not body.strip():
                    raise ValueError(f"缺少对外正文 {key}")
            elif "public_content" in item:
                raise ValueError(f"原文模式不能携带改写正文 {key}")
            if not isinstance(item.get("title"), str) or not item["title"].strip():
                raise ValueError(f"缺少对外标题 {key}")
            approvals.add(approval)
            index[key] = item
        return index

    def prepare_documents(self, documents: list[Document]) -> list[dict]:
        """完整批次校验通过后才允许调用 Embedding。"""
        review = self._review_index(self.whitelist)
        records = []
        seen = set()
        for document in documents:
            m = document.metadata
            key = m["chunk_id"]
            if key in seen or key.endswith("-PUBLIC"):
                raise ValueError(f"重复或保留的片段 ID {key}")
            seen.add(key)
            record = {field: m[field] for field in (
                "chunk_id", "doc_id", "version", "title", "module",
                "doc_type", "source", "chunk_index",
            )}
            record.update(content=document.page_content,
                          workspace_id=PLATFORM_WORKSPACE_ID, visibility="INTERNAL")
            records.append(record)
            item = review.get(key)
            if item is None:
                continue
            digest = hashlib.sha256(document.page_content.encode("utf-8")).hexdigest()
            if (item.get("doc_id") != m["doc_id"]
                    or item.get("version") != str(m["version"])
                    or item.get("source_sha256") != digest):
                raise ValueError(f"来源、版本或正文已变化，请重新审核 {key}")
            if item["review_status"] != "APPROVED":
                continue
            if item["mode"] == "PUBLIC":
                record["visibility"] = "CUSTOMER"
            else:
                # 保留内部原文。公开副本只携带批准正文和可展示的来源标识。
                records.append(dict(record, chunk_id=key + "-PUBLIC",
                                    title=item["title"], source=key,
                                    content=item["public_content"].strip(),
                                    visibility="CUSTOMER"))
        missing = review.keys() - seen
        if missing:
            raise ValueError(f"清单引用缺失 {sorted(missing)}")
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
