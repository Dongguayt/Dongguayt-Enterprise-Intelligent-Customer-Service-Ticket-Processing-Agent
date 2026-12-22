
from sqlalchemy import (
    BigInteger,
    String,
    Text,
    DateTime,
    ForeignKey,
    UniqueConstraint,
    Index,
    func,
)
from sqlalchemy.dialects.mysql import CHAR, DATETIME, INTEGER
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class Ticket(Base):
    __tablename__ = "tickets"

    # 唯一约束与索引
    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "requester_id",
            "create_key",
            name="uq_ticket_create_key"
        ),
        Index(
            "ix_ticket_workspace_requester_activity",
            "workspace_id",
            "requester_id",
            "last_activity_at",
            "id"
        ),
        Index(
            "ix_ticket_workspace_department_status_activity",
            "workspace_id",
            "department_id",
            "status",
            "last_activity_at",
            "id"
        ),
    )

    # 主键
    id: Mapped[int] = mapped_column(
        BigInteger,
        primary_key=True,
        autoincrement=True,
        comment="工单 ID"
    )

    # 所属企业
    workspace_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("workspaces.id"),
        nullable=False,
        comment="所属企业 ID"
    )

    # 工单基本信息
    ticket_no: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
        unique=True,
        comment="工单业务编号"
    )

    thread_id: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        unique=True,
        comment="对话线程标识"
    )

    requester_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("workspace_members.id"),
        nullable=False,
        comment="提交工单的成员 ID"
    )

    subject: Mapped[str] = mapped_column(
        String(200),
        nullable=False,
        comment="工单标题"
    )

    # 分类与处理状态
    category: Mapped[str | None] = mapped_column(
        String(32),
        nullable=True,
        comment="工单分类"
    )

    priority: Mapped[str | None] = mapped_column(
        CHAR(2),
        nullable=True,
        comment="工单优先级"
    )

    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        server_default="NEW",
        comment="工单状态"
    )

    # 处理队列与负责人
    department_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("departments.id"),
        nullable=True,
        comment="负责队列 ID"
    )

    assignee_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("workspace_members.id"),
        nullable=True,
        comment="当前负责人 ID"
    )

    # 关联工单
    related_ticket_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("tickets.id"),
        nullable=True,
        comment="关联的历史工单 ID"
    )

    # 工单摘要与处理结论
    summary: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="坐席当前摘要"
    )

    resolution: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="工单处理结论"
    )

    # 活动时间
    last_activity_at: Mapped[DateTime] = mapped_column(
        DATETIME(fsp=3),
        nullable=False,
        server_default=func.now(),
        comment="最近活动时间"
    )

    resolved_at: Mapped[DateTime | None] = mapped_column(
        DATETIME(fsp=3),
        nullable=True,
        comment="解决时间"
    )

    closed_at: Mapped[DateTime | None] = mapped_column(
        DATETIME(fsp=3),
        nullable=True,
        comment="关闭时间"
    )

    # 乐观锁
    version: Mapped[int] = mapped_column(
        INTEGER(unsigned=True),
        nullable=False,
        server_default="1",
        comment="乐观锁版本号"
    )

    # 幂等控制
    create_key: Mapped[str] = mapped_column(
        String(80),
        nullable=False,
        comment="创建请求幂等键"
    )

    request_hash: Mapped[str] = mapped_column(
        CHAR(64),
        nullable=False,
        comment="创建参数摘要"
    )


