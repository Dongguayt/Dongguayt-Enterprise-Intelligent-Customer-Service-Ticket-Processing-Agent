
import asyncio

from scripts.split_knowledge_base import split_all_documents
from services.knowledge_ingestion_service import (
    KnowledgeIngestionService,
)


async def main():
    service = KnowledgeIngestionService()

    try:
        # 1. 切分知识库
        print("========== 知识库切分 ==========")

        documents = split_all_documents()

        print(f"\n原始 Chunk 数量：{len(documents)}")

        # 2. 批量 Embedding 并写入 Milvus
        print("\n========== 开始知识库入库 ==========")

        result = await service.ingest_documents(documents)

        print("\n========== 最终入库统计 ==========")
        print(f"总 Chunk 数量：{result['total']}")
        print(f"Embedding 数量：{result['embedding_count']}")
        print(f"Milvus 写入批次：{result['batch_count']}")

        print("\n知识库入库任务执行完成！")

    finally:
        service.close()


if __name__ == "__main__":
    asyncio.run(main())
