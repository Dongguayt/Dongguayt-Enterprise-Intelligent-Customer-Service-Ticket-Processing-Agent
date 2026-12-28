
from sqlalchemy import (
    BigInteger,
    String,
    Text,
    JSON,
    ForeignKey,
    UniqueConstraint,
    Index,
)
from sqlalchemy.dialects.mysql import CHAR
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class TicketMessage(Base):
    __tablename__ = "ticket_messages"

    # 唯一约束及索引
    __table_args__ = (

        # 消息幂等约束
        UniqueConstraint(
            "workspace_id",
            "ticket_id",
            "message_key",
            name="uq_ticket_message_key"
        ),

        # 为 agent_runs 的组合外键提供约束
        UniqueConstraint(
            "workspace_id",
            "ticket_id",
            "id",
            name="uq_ticket_message_workspace_ticket_id"
        ),

        Index(
            "ix_ticket_message_workspace_ticket_id",
            "workspace_id",
            "ticket_id",
            "id"
        ),
    )

    # 主键
    id: Mapped[int] = mapped_column(
        BigInteger,
        primary_key=True,
        autoincrement=True,
        comment="消息 ID"
    )

    # 所属企业及工单
    workspace_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("workspaces.id"),
        nullable=False,
        comment="所属企业 ID"
    )

    ticket_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("tickets.id"),
        nullable=False,
        comment="所属工单 ID"
    )

    # 发送者
    sender_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("workspace_members.id"),
        nullable=True,
        comment="发送者成员 ID"
    )

    sender_type: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        comment="发送者类型：CUSTOMER、STAFF、AI、SYSTEM"
    )

    # 消息类型及可见范围
    message_type: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        comment="消息类型"
    )

    visibility: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        server_default="INTERNAL",
        comment="消息可见范围：INTERNAL、CUSTOMER"
    )

    # 消息正文
    body: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        comment="脱敏后的消息正文"
    )

    # 知识库引用
    citations: Mapped[dict | list | None] = mapped_column(
        JSON,
        nullable=True,
        comment="关联知识库引用信息"
    )

    # 人工审核关联
    # approvals 表在 Day 18 才创建，因此暂不添加外键
    approval_id: Mapped[int | None] = mapped_column(
        BigInteger,
        nullable=True,
        comment="关联人工审核记录 ID"
    )

    # 幂等控制
    message_key: Mapped[str] = mapped_column(
        String(96),
        nullable=False,
        comment="消息幂等键"
    )

    request_hash: Mapped[str] = mapped_column(
        CHAR(64),
        nullable=False,
        comment="消息请求参数摘要"
    )

