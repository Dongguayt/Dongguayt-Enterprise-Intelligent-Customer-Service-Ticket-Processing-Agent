import json
import logging

from langchain_core.messages import BaseMessage
from openai.types.chat import ChatCompletionMessageParam
from pydantic import ValidationError

from prompts.agent_analysis import AGENT_ANALYSIS_PROMPT
from schemas.agent_analysis import AgentAnalysis
from services.llm_service import LLMService


logger = logging.getLogger(__name__)


class AgentAnalysisError(Exception):
    """Agent 结构化分析失败"""


class AgentAnalysisService:
    """Agent 工单分析与意图识别服务"""

    def __init__(self, llm_service: LLMService | None = None):
        self.llm_service = (
            llm_service if llm_service is not None else LLMService()
        )
        self._owns_llm_service = llm_service is None

    async def analyze(
        self,
        query: str,
        *,
        history_summary: str = "",
        history_messages: list[BaseMessage] | None = None,
        error_code: str | None = None,
        impact_scope: str | None = None,
        attempted_steps: list[str] | None = None,
    ) -> AgentAnalysis:
        """
        分析当前用户问题。

        首次结构化输出校验失败时允许纠正一次。
        再次失败时抛出 AgentAnalysisError，
        由上层工作流执行人工交接。
        """

        if not query or not query.strip():
            raise ValueError("用户问题不能为空")

        messages = self._build_messages(
            query=query,
            history_summary=history_summary,
            history_messages=history_messages or [],
            error_code=error_code,
            impact_scope=impact_scope,
            attempted_steps=attempted_steps or [],
        )

        for attempt in range(2):
            try:
                response = await self.llm_service.chat(
                    messages=messages,
                    temperature=0.0,
                    max_tokens=1024,
                )
            except Exception as exc:
                logger.error(
                    "Agent 分析模型调用失败，异常类型：%s",
                    type(exc).__name__,
                )

                raise AgentAnalysisError(
                    "工单分析模型调用失败"
                ) from exc

            try:
                return AgentAnalysis.model_validate_json(response)

            except ValidationError as exc:
                logger.warning(
                    "Agent 分析结果校验失败，当前尝试次数：%s",
                    attempt + 1,
                )

                if attempt == 1:
                    raise AgentAnalysisError(
                        "工单分析结果经过一次纠正后仍不符合规范"
                    ) from exc

                validation_errors = exc.errors(
                    include_url=False,
                    include_input=False,
                    include_context=False,
                )

                messages.append(
                    {
                        "role": "user",
                        "content": (
                            "上一次返回的 JSON 未通过结构校验。"
                            "请根据以下字段错误重新分析原始问题，"
                            "并返回完整、合法的 JSON 对象。"
                            "不得输出其他内容。\n"
                            + json.dumps(
                                validation_errors,
                                ensure_ascii=False,
                            )
                        ),
                    }
                )

        raise AgentAnalysisError("工单分析失败")

    @staticmethod
    def _build_messages(
        query: str,
        history_summary: str,
        history_messages: list[BaseMessage],
        error_code: str | None,
        impact_scope: str | None,
        attempted_steps: list[str],
    ) -> list[ChatCompletionMessageParam]:
        """构建发送给大模型的消息"""

        output_schema = AgentAnalysis.model_json_schema()

        system_prompt = (
            AGENT_ANALYSIS_PROMPT
            + "\n\n输出 JSON Schema：\n"
            + json.dumps(
                output_schema,
                ensure_ascii=False,
            )
        )

        recent_messages = [
            {
                "role": message.type,
                "content": message.content,
            }
            for message in history_messages
            if message.type in {"human", "ai"}
        ]

        user_context = {
            "history_summary": history_summary,
            "recent_messages": recent_messages,
            "known_information": {
                "error_code": error_code,
                "impact_scope": impact_scope,
                "attempted_steps": attempted_steps,
            },
            "current_query": query,
        }

        return [
            {
                "role": "system",
                "content": system_prompt,
            },
            {
                "role": "user",
                "content": json.dumps(
                    user_context,
                    ensure_ascii=False,
                ),
            },
        ]

    async def close(self) -> None:
        """释放当前服务自行创建的模型客户端"""

        if self._owns_llm_service:
            await self.llm_service.close()