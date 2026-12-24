
import os
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI


BASE_DIR = Path(__file__).resolve().parents[2]
load_dotenv(BASE_DIR / ".env")


class EmbeddingService:
    """DashScope Embedding 服务"""

    def __init__(self):
        api_key = os.getenv("DASHSCOPE_API_KEY")
        base_url = os.getenv("DASHSCOPE_BASE_URL")

        if not api_key or not base_url:
            raise ValueError("缺少 DashScope API 配置")

        self.model = os.getenv(
            "EMBEDDING_MODEL",
            "text-embedding-v4"
        )

        self.dimension = 1024

        self.client = OpenAI(
            api_key=api_key,
            base_url=base_url,
        )

    def embed_texts(
        self,
        texts: list[str],
        batch_size: int = 10,
    ) -> list[list[float]]:
        """批量生成文本向量"""

        if not texts:
            return []

        if batch_size <= 0:
            raise ValueError("batch_size 必须大于 0")

        embeddings = []

        for start in range(0, len(texts), batch_size):
            batch = texts[start:start + batch_size]

            response = self.client.embeddings.create(
                model=self.model,
                input=batch,
                dimensions=self.dimension,
                encoding_format="float",
            )

            # 按输入顺序整理返回结果
            batch_embeddings = sorted(
                response.data,
                key=lambda item: item.index,
            )

            for item in batch_embeddings:
                vector = item.embedding

                if len(vector) != self.dimension:
                    raise ValueError(
                        f"向量维度错误：{len(vector)}"
                    )

                embeddings.append(vector)

        if len(embeddings) != len(texts):
            raise RuntimeError("Embedding 数量与输入文本数量不一致")

        return embeddings

    def close(self):
        self.client.close()
