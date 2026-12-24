
import asyncio

from pymilvus import DataType, Function, FunctionType

from config.milvus_config import create_milvus_client


DATABASE_NAME = "servicepilot"
COLLECTION_NAME = "knowledge_chunks"

DENSE_DIMENSION = 1024


def build_collection_schema(client):
    """定义混合检索 Collection Schema"""

    schema = client.create_schema(
        auto_id=False,
        enable_dynamic_field=False,
        description="ServicePilot RAG Knowledge Base",
    )

    # 1. 主键
    schema.add_field(
        field_name="chunk_id",
        datatype=DataType.VARCHAR,
        is_primary=True,
        max_length=128,
    )

    # 2. 原始文档元数据
    schema.add_field(
        field_name="doc_id",
        datatype=DataType.VARCHAR,
        max_length=64,
    )

    schema.add_field(
        field_name="content",
        datatype=DataType.VARCHAR,
        max_length=8192,
        enable_analyzer=True,
        analyzer_params={
            "type": "chinese"
        },
    )

    schema.add_field(
        field_name="workspace_id",
        datatype=DataType.INT64,
    )

    schema.add_field(
        field_name="visibility",
        datatype=DataType.VARCHAR,
        max_length=32,
    )

    schema.add_field(
        field_name="version",
        datatype=DataType.VARCHAR,
        max_length=32,
    )

    schema.add_field(
        field_name="title",
        datatype=DataType.VARCHAR,
        max_length=512,
    )

    schema.add_field(
        field_name="module",
        datatype=DataType.VARCHAR,
        max_length=128,
    )

    schema.add_field(
        field_name="doc_type",
        datatype=DataType.VARCHAR,
        max_length=64,
    )

    schema.add_field(
        field_name="source",
        datatype=DataType.VARCHAR,
        max_length=1024,
    )

    schema.add_field(
        field_name="chunk_index",
        datatype=DataType.INT64,
    )

    # 3. 稠密向量
    schema.add_field(
        field_name="dense_vector",
        datatype=DataType.FLOAT_VECTOR,
        dim=DENSE_DIMENSION,
    )

    # 4. 稀疏向量
    schema.add_field(
        field_name="sparse_vector",
        datatype=DataType.SPARSE_FLOAT_VECTOR,
    )

    # 5. 定义 BM25 Function
    bm25_function = Function(
        name="content_bm25",
        input_field_names=["content"],
        output_field_names=["sparse_vector"],
        function_type=FunctionType.BM25,
    )

    schema.add_function(bm25_function)

    return schema


async def main():
    client = create_milvus_client()

    try:
        # 切换到 servicepilot 数据库
        await client.use_database(
            db_name=DATABASE_NAME
        )

        # 检查 Collection 是否已经存在
        collections = await client.list_collections()

        if COLLECTION_NAME in collections:
            print(
                f"Collection 已存在：{COLLECTION_NAME}"
            )
            return

        # 创建 Schema
        schema = build_collection_schema(client)

        # 创建 Collection
        await client.create_collection(
            collection_name=COLLECTION_NAME,
            schema=schema,
        )

        print("Collection 创建成功！")

        # 查看 Collection 信息
        description = await client.describe_collection(
            collection_name=COLLECTION_NAME
        )

        print("\n========== Collection 信息 ==========")
        print(description)

    finally:
        await client.close()


if __name__ == "__main__":
    asyncio.run(main())
