import asyncio
from logging.config import fileConfig

from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncEngine

from alembic import context

# 导入现有数据库配置
from config.db_config import async_engine

# 导入 Base
from models.base import Base

# 导入 models 包，确保所有 Model 被加载
import models


# Alembic Config 对象
config = context.config


# 配置日志
if config.config_file_name is not None:
    fileConfig(config.config_file_name)


# 注册 SQLAlchemy 元数据
target_metadata = Base.metadata


# 离线迁移
def run_migrations_offline() -> None:

    # 直接使用现有 Engine 的 URL
    url = async_engine.url.render_as_string(
        hide_password=False
    )

    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        compare_server_default=True,
    )

    with context.begin_transaction():
        context.run_migrations()


# 在线迁移：同步执行迁移操作
def do_run_migrations(connection: Connection) -> None:

    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
        compare_server_default=True,
    )

    with context.begin_transaction():
        context.run_migrations()


# 在线迁移：异步连接数据库
async def run_async_migrations() -> None:

    # 复用 config/db_config.py 中的 Engine
    async with async_engine.connect() as connection:

        await connection.run_sync(
            do_run_migrations
        )

    # 释放连接池资源
    await async_engine.dispose()


# 在线迁移入口
def run_migrations_online() -> None:

    asyncio.run(run_async_migrations())


# 判断迁移模式
if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()