
import os
from typing import Any

import httpx
from dotenv import load_dotenv
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parents[2]
load_dotenv(BASE_DIR / ".env")


class RerankService:
    """DashScope Rerank 服务"""

    def __init__(self):
        self.api_key = os.getenv("DASHSCOPE_API_KEY")

        self.model = os.getenv(
            "RERANKING_MODEL",
            "qwen3.7-text-rerank",
        )

        base_url = os.getenv("DASHSCOPE_BASE_URL")

        if not self.api_key or not base_url:
            raise ValueError("缺少 DashScope API 配置")

        # 从现有 MaaS Base URL 获取 Workspace 地址
        workspace_url = base_url.split("/compatible-mode/")[0]

        self.api_url = (
            f"{workspace_url}/compatible-api/v1/reranks"
        )

        self.client = httpx.Client(
            timeout=60.0,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
        )

    def rerank(
        self,
        query: str,
        documents: list[str],
        top_n: int = 5,
    ) -> list[dict[str, Any]]:
        """对候选文档进行相关性重排序"""

        if not query.strip():
            raise ValueError("Query 不能为空")

        if not documents:
            return []

        if top_n <= 0:
            raise ValueError("top_n 必须大于 0")

        if any(not isinstance(doc, str) or not doc.strip()
               for doc in documents):
            raise ValueError("Documents 不能包含空文本")

        response = self.client.post(
            self.api_url,
            json={
                "model": self.model,
                "query": query,
                "documents": documents,
                "top_n": min(top_n, len(documents)),
                "return_documents": False,
            },
        )

        response.raise_for_status()

        result = response.json()

        ranked_results = result.get("results")

        if not isinstance(ranked_results, list):
            raise RuntimeError(
                f"Rerank API 返回格式异常：{result}"
            )

        # 根据 API 返回的原始索引获取文档
        formatted_results = []

        for item in ranked_results:
            index = item["index"]
            score = item["relevance_score"]

            if not isinstance(index, int) or not 0 <= index < len(documents):
                raise RuntimeError(
                    f"Rerank 返回非法文档索引：{index}"
                )

            formatted_results.append({
                "index": index,
                "relevance_score": score,
                "document": documents[index],
            })

        return formatted_results

    def close(self):
        """释放 HTTP 客户端"""

        self.client.close()
