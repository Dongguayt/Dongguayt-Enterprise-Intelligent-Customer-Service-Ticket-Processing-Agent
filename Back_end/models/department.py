from sqlalchemy import (
    BigInteger,
    String,
    Boolean,
    ForeignKey,
    UniqueConstraint,
    text
)
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class Department(Base):
    __tablename__ = "departments"

    # 联合唯一约束：同一家企业内，队列 code 不能重复
    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "code",
            name="uq_department_workspace_code"
        ),
    )

    # 队列 ID：主键、自增
    id: Mapped[int] = mapped_column(
        BigInteger,
        primary_key=True,
        autoincrement=True,
        comment="队列 ID"
    )

    # 所属企业 ID：外键
    workspace_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("workspaces.id"),
        nullable=False,
        comment="所属企业 ID"
    )

    # 队列编号
    code: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        comment="队列编号"
    )

    # 队列名称
    name: Mapped[str] = mapped_column(
        String(80),
        nullable=False,
        comment="队列名称"
    )

    # 队列是否启用
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=text("1"),
        comment="是否启用"
    )