from langchain_core.tools import BaseTool, tool
from pydantic import BaseModel, ConfigDict

from services.subscription_service import (
    query_subscription,
)


# ============================================================
# 1. 工具输入参数
# ============================================================

class SubscriptionArgs(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
    )


# ============================================================
# 2. 创建订阅查询工具
# ============================================================

def build_subscription_tool(
    *,
    user_id: int,
    workspace_id: int,
) -> BaseTool:

    @tool(
        "get_subscription",
        args_schema=SubscriptionArgs,
    )
    async def get_subscription() -> dict:
        """
        查询当前企业的订阅信息。

        适用场景：
        - 查询当前使用的套餐
        - 查询订阅到期时间
        - 查询当前订阅状态

        仅支持查询，不支持退款、取消订阅、
        套餐变更等业务操作。
        """

        result = await query_subscription(
            user_id=user_id,
            workspace_id=workspace_id,
        )

        return result.model_dump(mode="json")

    return get_subscription