import asyncio
import logging

from datetime import datetime, timezone

from config.db_config import AsyncSessionLocal

from crud.subscription import (
    get_subscription_by_workspace_id,
)

from crud.workspace_member import (
    get_active_membership,
)

from schemas.subscription import (
    SubscriptionInfo,
    SubscriptionQueryResult,
    SubscriptionQueryStatus,
)


logger = logging.getLogger(__name__)


# ============================================================
# 1. 订阅查询权限配置
# ============================================================

ALLOWED_SUBSCRIPTION_ROLES = frozenset({
    "OWNER",
    "ADMIN",
    "BILLING_AGENT",
})


# 查询超时时间（秒）
SUBSCRIPTION_QUERY_TIMEOUT = 5.0


# ============================================================
# 2. 执行订阅查询
# ============================================================

async def _query_subscription(
    user_id: int,
    workspace_id: int,
) -> SubscriptionQueryResult:

    async with AsyncSessionLocal() as db:

        # ----------------------------------------------------
        # Step 1：检查用户是否为有效企业成员
        # ----------------------------------------------------

        membership = await get_active_membership(
            db=db,
            user_id=user_id,
            workspace_id=workspace_id,
        )

        if membership is None:

            return SubscriptionQueryResult(
                status=SubscriptionQueryStatus.FORBIDDEN,
                queried_at=datetime.now(timezone.utc),
            )

        member, _ = membership

        # ----------------------------------------------------
        # Step 2：检查产品角色权限
        # ----------------------------------------------------

        if member.product_role not in ALLOWED_SUBSCRIPTION_ROLES:

            return SubscriptionQueryResult(
                status=SubscriptionQueryStatus.FORBIDDEN,
                queried_at=datetime.now(timezone.utc),
            )

        # ----------------------------------------------------
        # Step 3：查询当前订阅
        # ----------------------------------------------------

        subscription = await get_subscription_by_workspace_id(
            db=db,
            workspace_id=workspace_id,
        )

        if subscription is None:

            return SubscriptionQueryResult(
                status=SubscriptionQueryStatus.NOT_FOUND,
                queried_at=datetime.now(timezone.utc),
            )

        # ----------------------------------------------------
        # Step 4：构建允许返回的订阅摘要
        # ----------------------------------------------------

        subscription_info = SubscriptionInfo(
            plan_code=subscription.plan_code,
            subscription_status=subscription.status,
            ends_at=subscription.ends_at,
        )

        return SubscriptionQueryResult(
            status=SubscriptionQueryStatus.SUCCESS,
            data=subscription_info,
            queried_at=datetime.now(timezone.utc),
        )


# ============================================================
# 3. 对外提供的订阅查询服务
# ============================================================

async def query_subscription(
    user_id: int,
    workspace_id: int,
) -> SubscriptionQueryResult:

    try:

        return await asyncio.wait_for(
            _query_subscription(
                user_id=user_id,
                workspace_id=workspace_id,
            ),
            timeout=SUBSCRIPTION_QUERY_TIMEOUT,
        )

    except TimeoutError:

        logger.warning(
            "订阅查询超时: user_id=%s, workspace_id=%s",
            user_id,
            workspace_id,
        )

        return SubscriptionQueryResult(
            status=SubscriptionQueryStatus.TIMEOUT,
            queried_at=datetime.now(timezone.utc),
        )

    except Exception:

        logger.exception(
            "订阅查询异常: user_id=%s, workspace_id=%s",
            user_id,
            workspace_id,
        )

        return SubscriptionQueryResult(
            status=SubscriptionQueryStatus.ERROR,
            queried_at=datetime.now(timezone.utc),
        )