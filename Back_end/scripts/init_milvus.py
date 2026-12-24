
import asyncio

from config.milvus_config import create_milvus_client


async def main():
    client = create_milvus_client()

    try:
        # 查看现有 Database
        databases = await client.list_databases()
        print("现有 Database：", databases)

        # 不存在时创建
        if "servicepilot" not in databases:
            await client.create_database(
                db_name="servicepilot"
            )
            print("Database servicepilot 创建成功")
        else:
            print("Database servicepilot 已存在")

    finally:
        await client.close()


if __name__ == "__main__":
    asyncio.run(main())
