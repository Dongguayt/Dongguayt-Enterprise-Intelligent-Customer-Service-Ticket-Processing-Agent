
import asyncio

from config.milvus_config import create_milvus_client


DATABASE_NAME = "servicepilot"
COLLECTION_NAME = "knowledge_chunks"


async def main():
    client = create_milvus_client()

    try:
        # 1. 切换 Database
        await client.use_database(
            db_name=DATABASE_NAME
        )

        # 2. 检查现有索引，避免重复创建
        existing_indexes = await client.list_indexes(
            collection_name=COLLECTION_NAME
        )

        print("现有索引：", existing_indexes)

        index_params = client.prepare_index_params()

        # 3. 创建 Dense Vector 索引
        if "dense_vector" not in existing_indexes:
            index_params.add_index(
                field_name="dense_vector",
                index_name="dense_vector_index",
                index_type="AUTOINDEX",
                metric_type="COSINE",
            )

        # 4. 创建 Sparse Vector 索引
        if "sparse_vector" not in existing_indexes:
            index_params.add_index(
                field_name="sparse_vector",
                index_name="sparse_vector_index",
                index_type="SPARSE_INVERTED_INDEX",
                metric_type="BM25",
                params={
                    "inverted_index_algo": "DAAT_MAXSCORE"
                },
            )

        # 5. 执行索引创建
        if len(index_params) > 0:
            await client.create_index(
                collection_name=COLLECTION_NAME,
                index_params=index_params,
            )
            print("向量索引创建成功！")
        else:
            print("所需向量索引均已存在，无需重复创建。")

        # 6. 查看索引
        indexes = await client.list_indexes(
            collection_name=COLLECTION_NAME
        )

        print("\n========== 索引创建结果 ==========")
        for index_name in indexes:
            print("Index:", index_name)

    finally:
        await client.close()


if __name__ == "__main__":
    asyncio.run(main())
