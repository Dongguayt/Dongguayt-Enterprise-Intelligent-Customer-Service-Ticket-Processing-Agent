import json
import re
import unicodedata

from pydantic import ValidationError

from prompts.query_rewrite import QUERY_REWRITE_PROMPT
from schemas.query_rewrite import QueryRewriteResult
from services.llm_service import LLMService


# ============================================================
# 查询改写异常
# ============================================================

class QueryRewriteError(RuntimeError):
    """查询改写失败或改写结果不符合业务约束"""

    pass


# ============================================================
# 文本标准化
# ============================================================

def normalize(text: str) -> str:
    """统一全半角及英文字母大小写"""

    return unicodedata.normalize(
        "NFKC",
        text,
    ).upper()


# ============================================================
# 提取需要保护的错误码和业务编号
# ============================================================

def protected_ids(text: str) -> set[str]:
    """
    提取查询中的错误码、业务编号及常见 HTTP 状态码。

    支持示例：
        E-1006
        API-2003
        AUTH-1001
        IAM-2002
        WEB-3001
        ORD-00881
        HTTP 429
        HTTP429
        429
    """

    pattern = (
        r"(?<![A-Z0-9])"
        r"(?:"
        r"[A-Z]+-\d+"
        r"|(?:HTTP\s*)?[1-5]\d{2}"
        r")"
        r"(?![A-Z0-9])"
    )

    return {
        re.sub(r"^HTTP\s*", "", token)
        for token in re.findall(
            pattern,
            normalize(text),
        )
    }


# ============================================================
# Query Rewrite 服务
# ============================================================

class QueryRewriteService:
    """知识检索查询改写服务"""

    def __init__(
        self,
        llm_service: LLMService,
    ):

        self.llm = llm_service

    async def rewrite(
        self,
        original_query: str,
        *,
        assessment_reason: str = "",
    ) -> QueryRewriteResult:
        """
        根据用户原始问题及证据评估理由，
        生成用于下一次知识检索的查询文本。
        """

        # ====================================================
        # 1. 校验原始问题
        # ====================================================

        original = original_query.strip()

        if not original:
            raise ValueError("原始问题不能为空")

        # ====================================================
        # 2. 构建模型输入
        # ====================================================

        payload = json.dumps(
            {
                "original_query": original,
                "assessment_reason": assessment_reason,
            },
            ensure_ascii=False,
        )

        # ====================================================
        # 3. 调用大模型执行改写
        # ====================================================

        try:

            raw = await self.llm.chat(
                messages=[
                    {
                        "role": "system",
                        "content": QUERY_REWRITE_PROMPT,
                    },
                    {
                        "role": "user",
                        "content": payload,
                    },
                ],
                temperature=0.0,
                max_tokens=512,
            )

        except Exception as exc:

            raise QueryRewriteError(
                "REWRITE_CALL_FAILED"
            ) from exc

        # ====================================================
        # 4. Pydantic 结构化输出校验
        # ====================================================

        try:

            result = QueryRewriteResult.model_validate_json(
                raw,
                strict=True,
            )

        except ValidationError as exc:

            raise QueryRewriteError(
                "REWRITE_INVALID_OUTPUT"
            ) from exc

        rewritten = result.rewritten_query

        # ====================================================
        # 5. 校验错误码和业务编号的一致性
        # ====================================================

        if protected_ids(original) != protected_ids(rewritten):

            raise QueryRewriteError(
                "REWRITE_ID_MISMATCH"
            )

        # ====================================================
        # 6. 检查查询是否发生有效变化
        # ====================================================

        def compact(text: str) -> str:
            """去除标点、空白及下划线后进行比较"""

            return re.sub(
                r"[\W_]+",
                "",
                normalize(text),
            )

        if (
            not compact(rewritten)
            or compact(original) == compact(rewritten)
        ):

            raise QueryRewriteError(
                "REWRITE_NO_CHANGE"
            )

        # ====================================================
        # 7. 返回合法改写结果
        # ====================================================

        return result