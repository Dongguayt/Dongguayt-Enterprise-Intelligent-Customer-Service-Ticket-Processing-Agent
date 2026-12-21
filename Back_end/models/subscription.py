from datetime import datetime

from sqlalchemy import (
    BigInteger,
    String,
    ForeignKey,
    UniqueConstraint,
    CheckConstraint
)
from sqlalchemy.dialects.mysql import DATETIME
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class Subscription(Base):
    __tablename__ = "subscriptions"

    __table_args__ = (
        # 每家企业只能有一条当前订阅
        UniqueConstraint(
            "workspace_id",
            name="uq_subscription_workspace"
        ),

        # 结束时间必须晚于开始时间
        CheckConstraint(
            "ends_at > starts_at",
            name="ck_subscription_valid_period"
        ),
    )

    # 订阅 ID：主键、自增
    id: Mapped[int] = mapped_column(
        BigInteger,
        primary_key=True,
        autoincrement=True,
        comment="订阅 ID"
    )

    # 所属企业 ID
    workspace_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("workspaces.id"),
        nullable=False,
        comment="所属企业 ID"
    )

    # 套餐编号
    plan_code: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        comment="套餐编号：STARTER、BUSINESS、ENTERPRISE"
    )

    # 订阅状态
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        comment="订阅状态：ACTIVE、CANCEL_AT_END、EXPIRED"
    )

    # 本期开始时间，精度为毫秒
    starts_at: Mapped[datetime] = mapped_column(
        DATETIME(fsp=3),
        nullable=False,
        comment="订阅开始时间"
    )

    # 本期结束时间，精度为毫秒
    ends_at: Mapped[datetime] = mapped_column(
        DATETIME(fsp=3),
        nullable=False,
        comment="订阅结束时间"
    )