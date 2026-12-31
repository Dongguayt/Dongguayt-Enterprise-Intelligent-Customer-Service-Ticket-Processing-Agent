import os

from pathlib import Path

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI


BASE_DIR = Path(__file__).resolve().parents[2]

load_dotenv(BASE_DIR / ".env")


# ============================================================
# 创建 LangChain ChatModel
# ============================================================

def build_chat_model(
    temperature: float = 0.0,
) -> ChatOpenAI:

    api_key = os.getenv(
        "DASHSCOPE_API_KEY", ""
    ).strip()

    base_url = os.getenv(
        "DASHSCOPE_BASE_URL", ""
    ).strip()

    model = os.getenv(
        "LLM_MODEL", ""
    ).strip()

    if not api_key:
        raise ValueError("未配置 DASHSCOPE_API_KEY")

    if not base_url:
        raise ValueError("未配置 DASHSCOPE_BASE_URL")

    if not model:
        raise ValueError("未配置 LLM_MODEL")

    return ChatOpenAI(
        model=model,
        api_key=api_key,
        base_url=base_url,
        temperature=temperature,
        timeout=60.0,
        max_retries=2,
        streaming=False,
    )