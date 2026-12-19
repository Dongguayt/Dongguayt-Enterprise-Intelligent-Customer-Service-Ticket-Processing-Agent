import asyncio

from sqlalchemy import text

from config.db_config import async_engine


async def test_mysql_connection():
    try:
        async with async_engine.connect() as conn:
            result = await conn.execute(
                text("SELECT DATABASE(), VERSION()")
            )

            row = result.fetchone()

            print("MySQL连接成功！")
            print(f"当前数据库：{row[0]}")
            print(f"MySQL版本：{row[1]}")

    finally:
        await async_engine.dispose()


if __name__ == "__main__":
    asyncio.run(test_mysql_connection())