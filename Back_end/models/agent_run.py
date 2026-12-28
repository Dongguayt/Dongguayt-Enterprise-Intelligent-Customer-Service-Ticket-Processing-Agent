from datetime import datetime

from sqlalchemy import (
    BigInteger,
    String,
    JSON,
    ForeignKey,
    ForeignKeyConstraint,
    UniqueConstraint,
    Index,
    text,
)
from sqlalchemy.dialects.mysql import DATETIME, INTEGER, BIGINT
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class AgentRun(Base):
    """Agent 执行任务记录"""

    __tablename__ = "agent_runs"

    # 唯一约束、组合外键及索引
    __table_args__ = (

        # 同一条消息只能触发一次任务
        UniqueConstraint(
            "workspace_id",
            "ticket_id",
            "trigger_message_id",
            name="uq_agent_run_trigger_message"
        ),

        # 为后续 approvals 表的组合外键提供约束
        UniqueConstraint(
            "workspace_id",
            "ticket_id",
            "id",
            name="uq_agent_run_workspace_ticket_id"
        ),

        # 保证触发消息属于当前企业及当前工单
        ForeignKeyConstraint(
            [
                "workspace_id",
                "ticket_id",
                "trigger_message_id",
            ],
            [
                "ticket_messages.workspace_id",
                "ticket_messages.ticket_id",
                "ticket_messages.id",
            ],
            name="fk_agent_run_trigger_message"
        ),

        # 按企业、任务状态和启动时间查询
        Index(
            "ix_agent_run_workspace_status_started",
            "workspace_id",
            "status",
            "started_at"
        ),
    )

    # 主键
    id: Mapped[int] = mapped_column(
        BigInteger,
        primary_key=True,
        autoincrement=True,
        comment="Agent 任务 ID"
    )

    # 所属企业
    workspace_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("workspaces.id"),
        nullable=False,
        comment="所属企业 ID"
    )

    # 所属工单
    ticket_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("tickets.id"),
        nullable=False,
        comment="所属工单 ID"
    )

    # 触发任务的消息
    trigger_message_id: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
        comment="触发当前任务的原始消息 ID"
    )

    # Agent 路由
    route: Mapped[str | None] = mapped_column(
        String(24),
        nullable=True,
        comment="任务路由：KNOWLEDGE、BUSINESS、DIAGNOSIS、HIGH_RISK"
    )

    # Agent 执行状态
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        server_default="RUNNING",
        comment="Agent 任务执行状态"
    )

    # 当前执行节点
    current_node: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
        comment="当前或最后执行的 LangGraph 节点"
    )

    # 等待中的事件
    pending_event_id: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
        comment="等待中的客户补充或人工审核事件 ID"
    )

    # Agent 分析结果
    analysis: Mapped[dict | None] = mapped_column(
        JSON,
        nullable=True,
        comment="任务摘要、分类、优先级、风险标记及缺失字段"
    )

    # 证据信息
    evidence: Mapped[dict | list | None] = mapped_column(
        JSON,
        nullable=True,
        comment="知识库引用、检索排名及业务查询的脱敏摘要"
    )

    # 执行轨迹
    trace: Mapped[dict | list | None] = mapped_column(
        JSON,
        nullable=True,
        comment="执行节点、工具调用、耗时、重试及升级原因"
    )

    # 模型配置信息
    model_config: Mapped[dict] = mapped_column(
        JSON,
        nullable=False,
        comment="模型、Prompt、向量索引及配置版本"
    )

    # 输入 Token 数量
    input_tokens: Mapped[int | None] = mapped_column(
        INTEGER(unsigned=True),
        nullable=True,
        comment="输入 Token 数量"
    )

    # 输出 Token 数量
    output_tokens: Mapped[int | None] = mapped_column(
        INTEGER(unsigned=True),
        nullable=True,
        comment="输出 Token 数量"
    )

    # 实际运行耗时
    active_ms: Mapped[int] = mapped_column(
        BIGINT(unsigned=True),
        nullable=False,
        server_default="0",
        comment="累计实际运行耗时，单位毫秒，不包含人工等待时间"
    )

    # 任务启动时间
    started_at: Mapped[datetime] = mapped_column(
        DATETIME(fsp=3),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP(3)"),
        comment="任务启动时间"
    )

    # 任务结束时间
    finished_at: Mapped[datetime | None] = mapped_column(
        DATETIME(fsp=3),
        nullable=True,
        comment="任务结束时间"
    )