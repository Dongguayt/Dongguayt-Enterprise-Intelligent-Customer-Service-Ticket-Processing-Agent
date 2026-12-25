import os
from pathlib import Path

from dotenv import load_dotenv
from openai import AsyncOpenAI
from openai.types.chat import ChatCompletionMessageParam


# 项目根目录
BASE_DIR = Path(__file__).resolve().parents[2]

# 加载环境变量
load_dotenv(BASE_DIR / ".env")


class LLMService:
    """大语言模型服务"""

    def __init__(self):

        # 1. 读取环境变量
        self.api_key = os.getenv(
            "DASHSCOPE_API_KEY", ""
        ).strip()

        self.base_url = os.getenv(
            "DASHSCOPE_BASE_URL", ""
        ).strip()

        self.model = os.getenv(
            "LLM_MODEL", ""
        ).strip()

        # 2. 检查环境变量
        if not self.api_key:
            raise ValueError(
                "未配置 DASHSCOPE_API_KEY"
            )

        if not self.base_url:
            raise ValueError(
                "未配置 DASHSCOPE_BASE_URL"
            )

        if not self.model:
            raise ValueError(
                "未配置 LLM_MODEL"
            )

        # 3. 初始化异步大模型客户端
        self.client = AsyncOpenAI(
            api_key=self.api_key,
            base_url=self.base_url,
            timeout=60.0,
            max_retries=2,
        )

    async def chat(
        self,
        messages: list[ChatCompletionMessageParam],
        temperature: float = 0.2,
        max_tokens: int = 1024,
    ) -> str:
        """
        异步调用大语言模型。

        Args:
            messages: 对话消息列表
            temperature: 模型生成温度
            max_tokens: 最大生成 Token 数量

        Returns:
            大模型生成的文本内容
        """

        # 1. 参数校验
        if not messages:
            raise ValueError("messages 不能为空")

        if not 0 <= temperature <= 2:
            raise ValueError(
                "temperature 必须在 0 到 2 之间"
            )

        if max_tokens <= 0:
            raise ValueError(
                "max_tokens 必须大于 0"
            )

        # 2. 异步调用大语言模型
        response = await self.client.chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            stream=False,
        )

        # 3. 检查模型返回结果
        if not response.choices:
            raise RuntimeError(
                "大语言模型未返回有效结果"
            )

        choice = response.choices[0]

        # 4. 检查生成内容是否被截断
        if choice.finish_reason == "length":
            raise RuntimeError(
                "模型输出达到最大 Token 限制，回答不完整"
            )

        # 5. 提取模型生成的文本
        content = choice.message.content

        if not content or not content.strip():
            raise RuntimeError(
                "大语言模型返回内容为空"
            )

        return content.strip()

    async def close(self):
        """释放大模型客户端资源"""

        await self.client.close()