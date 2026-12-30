from pydantic import BaseModel, ConfigDict, Field


class QueryRewriteResult(BaseModel):
    """知识检索查询改写结果"""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    rewritten_query: str = Field(
        min_length=1,
        max_length=300,
    )