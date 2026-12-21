from sqlalchemy import BigInteger, String, Boolean, text
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class User(Base):
    __tablename__ = "users"

    # 用户 ID：主键、自增
    id: Mapped[int] = mapped_column(
        BigInteger,
        primary_key=True,
        autoincrement=True,
        comment="用户 ID"
    )

    # 用户邮箱：全局唯一，用于登录
    email: Mapped[str] = mapped_column(
        String(254),
        unique=True,
        nullable=False,
        comment="用户邮箱"
    )

    # 用户显示名称
    display_name: Mapped[str] = mapped_column(
        String(80),
        nullable=False,
        comment="用户显示名称"
    )

    # 密码哈希，不保存明文密码
    password_hash: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        comment="密码哈希"
    )

    # 用户账号是否启用
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=text("1"),
        comment="账号是否启用"
    )