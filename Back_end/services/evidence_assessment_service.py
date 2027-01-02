import json

from openai.types.chat import ChatCompletionMessageParam
from pydantic import ValidationError

from prompts.evidence_assessment import EVIDENCE_ASSESSMENT_PROMPT
from schemas.evidence import EvidenceAssessment
from services.llm_service import LLMService


class EvidenceAssessmentError(RuntimeError):
    """无法获得可信的证据评估结果。"""


class EvidenceAssessmentService:
    """知识证据评估服务"""

    def __init__(self, llm_service: LLMService):
        self.llm_service = llm_service

    async def assess(
        self,
        query: str,
        *,
        context: str,
        citations: list[dict],
    ) -> EvidenceAssessment:
        """
        评估当前知识片段是否足以回答用户问题。

        首次结构化输出校验失败时允许纠正一次。
        再次失败时抛出 EvidenceAssessmentError。
        """

        # ====================================================
        # 1. 输入校验
        # ====================================================

        if not query.strip():
            raise ValueError("原始问题不能为空")

        if not context.strip() or not citations:
            raise EvidenceAssessmentError("没有可用证据")

        # ====================================================
        # 2. 获取本次允许使用的引用编号
        # ====================================================

        allowed_refs = {
            item["ref"]
            for item in citations
        }

        # ====================================================
        # 3. 从 Pydantic 模型生成 JSON Schema
        # ====================================================

        schema = json.dumps(
            EvidenceAssessment.model_json_schema(),
            ensure_ascii=False,
        )

        # ====================================================
        # 4. 构建模型输入
        # ====================================================

        messages: list[ChatCompletionMessageParam] = [
            {
                "role": "system",
                "content": EVIDENCE_ASSESSMENT_PROMPT + "\n" + schema,
            },
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "question": query,
                        "context": context,
                    },
                    ensure_ascii=False,
                ),
            },
        ]

        # ====================================================
        # 5. 调用模型，最多允许一次结构化输出纠错
        # ====================================================

        for attempt in range(2):

            try:
                raw = await self.llm_service.chat(
                    messages=messages,
                    temperature=0.0,
                    max_tokens=1024,
                )

            except Exception as exc:
                raise EvidenceAssessmentError(
                    "证据评估模型调用失败"
                ) from exc

            try:
                # 6. Pydantic 结构及业务一致性校验
                result = EvidenceAssessment.model_validate_json(
                    raw,
                    strict=True,
                )

                # 7. 检查引用是否真实存在于本次候选中
                if any(
                    f"[{n}]" not in allowed_refs
                    for n in result.supporting_refs
                ):
                    raise ValueError(
                        "引用编号不在本次候选中"
                    )

                # 8. 返回通过全部校验的评估结果
                return result

            except ValueError as exc:

                # 第二次仍然失败，不允许继续调用
                if attempt == 1:
                    raise EvidenceAssessmentError(
                        "纠正后评估结果仍无效"
                    ) from exc

                # 9. 提取校验错误信息
                if isinstance(exc, ValidationError):

                    errors = exc.errors(
                        include_input=False,
                        include_context=False,
                        include_url=False,
                    )

                    feedback = json.dumps(
                        errors,
                        ensure_ascii=False,
                    )

                else:
                    feedback = str(exc)

                # 10. 将校验错误反馈给模型
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            "上次输出未通过校验。"
                            "请重新输出完整 JSON。"
                            f"合法引用为 {sorted(allowed_refs)}。"
                            f"错误为 {feedback}"
                        ),
                    }
                )

        raise EvidenceAssessmentError("证据评估失败")