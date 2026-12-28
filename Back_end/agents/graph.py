from pathlib import Path
from contextlib import asynccontextmanager
from collections.abc import AsyncIterator

from langgraph.graph import StateGraph, START, END
from langgraph.graph.state import CompiledStateGraph
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from agents.state import AgentState
from agents.nodes import (
    load_context,
    update_known_info,
    summarize_history,
)


# Back_end 根目录
BACKEND_DIR = Path(__file__).resolve().parents[1]

# SQLite 检查点存储目录
CHECKPOINT_DIR = BACKEND_DIR / "data" / "checkpoints"

# SQLite 数据库文件
CHECKPOINT_DB_PATH = CHECKPOINT_DIR / "agent_checkpoints.db"


def build_agent_graph(
    checkpointer: AsyncSqliteSaver,
) -> CompiledStateGraph:
    """构建并编译 Agent 主工作流"""

    # 1. 初始化工作流
    builder = StateGraph(AgentState)

    # 2. 注册节点
    builder.add_node(
        "load_context",
        load_context,
    )

    builder.add_node(
        "update_known_info",
        update_known_info,
    )

    builder.add_node(
        "summarize_history",
        summarize_history,
    )

    # 3. 定义节点执行顺序
    builder.add_edge(
        START,
        "load_context",
    )

    builder.add_edge(
        "load_context",
        "update_known_info",
    )

    builder.add_edge(
        "update_known_info",
        "summarize_history",
    )

    builder.add_edge(
        "summarize_history",
        END,
    )

    # 4. 编译工作流
    graph = builder.compile(
        checkpointer=checkpointer,
    )

    return graph


@asynccontextmanager
async def get_agent_graph() -> AsyncIterator[CompiledStateGraph]:
    """创建具有 SQLite 持久化能力的 Agent 工作流"""

    # 1. 确保检查点目录存在
    CHECKPOINT_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    # 2. 创建 SQLite Checkpointer
    async with AsyncSqliteSaver.from_conn_string(
        str(CHECKPOINT_DB_PATH)
    ) as checkpointer:

        # 3. 初始化检查点数据库
        await checkpointer.setup()

        # 4. 构建工作流
        graph = build_agent_graph(
            checkpointer=checkpointer,
        )

        # 5. 提供工作流对象
        yield graph