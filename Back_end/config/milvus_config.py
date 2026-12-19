import os
from pathlib import Path

from dotenv import load_dotenv
from pymilvus import AsyncMilvusClient


# 加载项目根目录下的 .env
BASE_DIR = Path(__file__).resolve().parents[2]
ENV_PATH = BASE_DIR / ".env"

load_dotenv(ENV_PATH)


# Milvus 配置
MILVUS_HOST = os.getenv("MILVUS_HOST", "127.0.0.1")
MILVUS_PORT = int(os.getenv("MILVUS_PORT", "19530"))

MILVUS_URI = f"http://{MILVUS_HOST}:{MILVUS_PORT}"


# 创建异步 Milvus 客户端
def create_milvus_client() -> AsyncMilvusClient:
    return AsyncMilvusClient(
        uri=MILVUS_URI,
        timeout=5,
    )