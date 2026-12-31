from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, model_validator


# ============================================================
# 1. 订阅查询执行状态
# ============================================================

class SubscriptionQueryStatus(StrEnum):

    SUCCESS = "SUCCESS"

    NOT_FOUND = "NOT_FOUND"

    FORBIDDEN = "FORBIDDEN"

    TIMEOUT = "TIMEOUT"

    ERROR = "ERROR"


# ============================================================
# 2. 允许对外返回的订阅信息
# ============================================================

class SubscriptionInfo(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
    )

    # 套餐编号
    plan_code: str

    # 订阅状态
    subscription_status: str

    # 本期订阅结束时间
    ends_at: datetime


# ============================================================
# 3. 订阅查询结果
# ============================================================

class SubscriptionQueryResult(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
    )

    # 查询执行状态
    status: SubscriptionQueryStatus

    # 授权后返回的订阅数据
    data: SubscriptionInfo | None = None

    # 查询时间
    queried_at: datetime

    # --------------------------------------------------------
    # 校验查询状态与返回数据的一致性
    # --------------------------------------------------------

    @model_validator(mode="after")
    def validate_result(self):

        if (
            self.status == SubscriptionQueryStatus.SUCCESS
            and self.data is None
        ):
            raise ValueError(
                "订阅查询成功时必须提供订阅数据"
            )

        if (
            self.status != SubscriptionQueryStatus.SUCCESS
            and self.data is not None
        ):
            raise ValueError(
                "订阅查询未成功时禁止返回订阅数据"
            )

        return self