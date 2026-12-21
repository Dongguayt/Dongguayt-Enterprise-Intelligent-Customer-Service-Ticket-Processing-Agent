from sqlalchemy import BigInteger, String
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class Workspace(Base):
    __tablename__ = "workspaces"

    # 企业 ID：主键、自增
    id: Mapped[int] = mapped_column(
        BigInteger,
        primary_key=True,
        autoincrement=True,
        comment="企业 ID"
    )

    # 企业编号：全局唯一
    code: Mapped[str] = mapped_column(
        String(40),
        unique=True,
        nullable=False,
        comment="企业编号"
    )

    # 企业显示名称
    name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        comment="企业名称"
    )

    # 企业状态
    status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        server_default="ACTIVE",
        comment="企业状态：ACTIVE、SUSPENDED、CLOSED"
    )

    # 企业暂停原因
    suspension_reason: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
        comment="企业暂停原因"
    )
