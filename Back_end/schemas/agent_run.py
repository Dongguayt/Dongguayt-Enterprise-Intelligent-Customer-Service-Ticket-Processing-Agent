from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, AliasChoices


# Agent 任务状态
AgentRunStatus = Literal[
    "RUNNING",
    "WAITING_INPUT",
    "WAITING_REVIEW",
    "HANDED_OFF",
    "COMPLETED",
    "FAILED",
]


class AgentRunCreate(BaseModel):
    """创建 Agent 任务的请求参数"""

    model_config = ConfigDict(
        extra="forbid",
    )

    trigger_message_id: int = Field(
        ...,
        gt=0,
        description="触发 Agent 任务的原始消息 ID",
    )


class AgentRunCreateResponse(BaseModel):
    """创建 Agent 任务的响应数据"""

    model_config = ConfigDict(
        from_attributes=True,
    )

    run_id: int = Field(
        ...,
        validation_alias=AliasChoices("run_id", "id"),
        description="Agent 任务 ID",
    )

    ticket_id: int = Field(
        ...,
        description="所属工单 ID",
    )

    status: AgentRunStatus = Field(
        ...,
        description="Agent 任务状态",
    )


class AgentRunDetailResponse(BaseModel):
    """查询 Agent 任务详情的响应数据"""

    model_config = ConfigDict(
        from_attributes=True,
    )

    run_id: int = Field(
        ...,
        validation_alias=AliasChoices("run_id", "id"),
        description="Agent 任务 ID",
    )

    ticket_id: int = Field(
        ...,
        description="所属工单 ID",
    )

    trigger_message_id: int = Field(
        ...,
        description="触发任务的原始消息 ID",
    )

    status: AgentRunStatus = Field(
        ...,
        description="Agent 任务状态",
    )

    started_at: datetime = Field(
        ...,
        description="任务启动时间",
    )

    finished_at: datetime | None = Field(
        default=None,
        description="任务结束时间",
    )