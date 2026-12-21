from sqlalchemy import (
    BigInteger,
    String,
    ForeignKey,
    UniqueConstraint,
    Index
)
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class WorkspaceMember(Base):
    __tablename__ = "workspace_members"

    # 联合唯一约束和索引
    __table_args__ = (
        # 同一用户不能重复加入同一家企业
        UniqueConstraint(
            "workspace_id",
            "user_id",
            name="uq_workspace_member_workspace_user"
        ),

        # 根据用户和成员状态查询
        Index(
            "ix_workspace_member_user_status",
            "user_id",
            "status"
        ),

        # 根据企业、部门和成员状态查询
        Index(
            "ix_workspace_member_workspace_department_status",
            "workspace_id",
            "department_id",
            "status"
        ),
    )

    # 成员记录 ID：主键、自增
    id: Mapped[int] = mapped_column(
        BigInteger,
        primary_key=True,
        autoincrement=True,
        comment="成员记录 ID"
    )

    # 所属企业 ID
    workspace_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("workspaces.id"),
        nullable=False,
        comment="所属企业 ID"
    )

    # 用户 ID
    user_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("users.id"),
        nullable=False,
        comment="用户 ID"
    )

    # FlowDesk 产品角色
    product_role: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        comment="产品角色"
    )

    # ServicePilot 服务角色
    service_role: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        comment="客服系统角色"
    )

    # 所属部门 ID，允许为空
    department_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("departments.id"),
        nullable=True,
        comment="所属部门 ID"
    )

    # 成员状态
    status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        server_default="INVITED",
        comment="成员状态：INVITED、ACTIVE、DISABLED"
    )