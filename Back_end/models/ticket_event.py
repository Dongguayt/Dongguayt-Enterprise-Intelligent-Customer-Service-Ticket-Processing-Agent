
from sqlalchemy import (
    BigInteger,
    String,
    JSON,
    ForeignKey,
    UniqueConstraint,
    Index,
)
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class TicketEvent(Base):
    __tablename__ = "ticket_events"

    # 唯一约束及索引
    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "ticket_id",
            "event_key",
            name="uq_ticket_event_key"
        ),
        Index(
            "ix_ticket_event_workspace_ticket_id",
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
        comment="事件 ID"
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

    # 操作人
    actor_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("workspace_members.id"),
        nullable=True,
        comment="操作人成员 ID"
    )

    # 事件类型
    event_type: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        comment="事件类型"
    )

    # 变化前后的数据
    before_data: Mapped[dict | None] = mapped_column(
        JSON,
        nullable=True,
        comment="变化前的数据"
    )

    after_data: Mapped[dict | None] = mapped_column(
        JSON,
        nullable=True,
        comment="变化后的数据"
    )

    # 操作原因
    reason: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
        comment="操作原因"
    )

    # 幂等控制
    event_key: Mapped[str] = mapped_column(
        String(96),
        nullable=False,
        comment="事件幂等键"
    )
