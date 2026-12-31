from dataclasses import dataclass

from langgraph.graph.state import CompiledStateGraph


@dataclass(slots=True)
class ToolContext:
    """当前 Agent 请求的工具运行上下文。"""

    # 当前请求的身份信息
    user_id: int
    workspace_id: int

    # 知识问答子图
    knowledge_graph: CompiledStateGraph | None = None

    # 风险信息
    risk_flags: tuple[str, ...] = ()

    # 错误码
    error_code: str | None = None

    # 当前请求剩余执行预算
    remaining_rewrites: int = 1
    remaining_clarifications: int = 2