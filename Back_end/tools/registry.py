from langchain_core.tools import BaseTool

from tools.context import ToolContext

from tools.subscription_tool import (
    build_subscription_tool,
)

from tools.knowledge_tool import (
    build_knowledge_tool,
)


# ============================================================
# 1. 工具构建适配器
# ============================================================

def _build_subscription(
    ctx: ToolContext,
) -> BaseTool:

    return build_subscription_tool(
        user_id=ctx.user_id,
        workspace_id=ctx.workspace_id,
    )


def _build_knowledge(
    ctx: ToolContext,
) -> BaseTool | None:

    if ctx.knowledge_graph is None:
        return None

    return build_knowledge_tool(ctx)


# ============================================================
# 2. 统一注册工具
# ============================================================

BUSINESS_TOOL_BUILDERS = (
    _build_subscription,
    _build_knowledge,
)


# ============================================================
# 3. 创建当前请求的工具注册表
# ============================================================

def build_business_tools(
    *,
    ctx: ToolContext | None = None,
    user_id: int | None = None,
    workspace_id: int | None = None,
) -> dict[str, BaseTool]:

    # 兼容之前的订阅工具测试脚本
    if ctx is None:

        if user_id is None or workspace_id is None:
            raise ValueError("缺少工具运行上下文")

        ctx = ToolContext(
            user_id=user_id,
            workspace_id=workspace_id,
        )

    elif user_id is not None or workspace_id is not None:

        raise ValueError(
            "不能同时传入 ctx 和独立身份参数"
        )

    registry: dict[str, BaseTool] = {}

    for builder in BUSINESS_TOOL_BUILDERS:

        tool = builder(ctx)

        if tool is None:
            continue

        if tool.name in registry:

            raise ValueError(
                f"工具名称重复：{tool.name}"
            )

        registry[tool.name] = tool

    return registry


# ============================================================
# 4. 统一执行工具
# ============================================================

async def invoke_business_tool(
    registry: dict[str, BaseTool],
    name: str,
    args: dict,
) -> dict:

    if name not in registry:

        raise ValueError(
            f"未注册的业务工具：{name}"
        )

    tool = registry[name]

    # 显式校验工具参数
    tool.get_input_schema().model_validate(args)

    # 异步执行
    return await tool.ainvoke(args)