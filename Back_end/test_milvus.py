import asyncio

from config.milvus_config import create_milvus_client


async def test_milvus_connection():
    client = create_milvus_client()

    try:
        collections = await client.list_collections()

        print("Milvus 连接成功！")
        print(f"当前 Collection：{collections}")

    finally:
        await client.close()


if __name__ == "__main__":
    asyncio.run(test_milvus_connection())