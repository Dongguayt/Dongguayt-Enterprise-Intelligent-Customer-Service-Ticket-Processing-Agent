from fastapi import (
    APIRouter,
    Depends,
    Path,
    Response,
    status,
)
from sqlalchemy.ext.asyncio import AsyncSession

from config.db_config import get_db

from dependencies.auth import (
    CurrentUser,
    get_current_user,
)

from schemas.agent_run import (
    AgentRunCreate,
    AgentRunCreateResponse,
    AgentRunDetailResponse,
)

from services.agent_run_service import (
    create_agent_run_service,
    get_agent_run_detail_service,
)

from services.agent_execution_service import (
    execute_agent_run_service,
)


router = APIRouter(
    prefix="/api",
    tags=["Agent Runs"],
)


@router.post(
    "/tickets/{ticket_id}/runs",
    response_model=AgentRunCreateResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        200: {
            "model": AgentRunCreateResponse,
            "description": "该消息已创建过任务，返回已有任务",
        }
    },
    summary="创建并执行 Agent 任务",
)
async def create_agent_run(
    request: AgentRunCreate,
    response: Response,
    ticket_id: int = Path(..., gt=0),
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    """
    根据已保存的工单消息创建并执行 Agent 任务。

    1. 校验当前用户身份及工单归属。
    2. 校验触发消息。
    3. 检查任务幂等性。
    4. 创建 AgentRun。
    5. 执行 LangGraph 工作流。
    6. 返回任务执行状态。
    """

    # 1. 提取当前用户身份
    workspace_id = current_user.workspace.id
    requester_id = current_user.member.id

    # 2. 创建 AgentRun
    result, created = await create_agent_run_service(
        db=db,
        workspace_id=workspace_id,
        requester_id=requester_id,
        ticket_id=ticket_id,
        trigger_message_id=request.trigger_message_id,
    )

    # 3. 幂等命中，直接返回已有任务
    if not created:

        response.status_code = status.HTTP_200_OK

        return result

    # 4. 执行 LangGraph 工作流
    execution_result = await execute_agent_run_service(
        db=db,
        workspace_id=workspace_id,
        requester_id=requester_id,
        user_id=current_user.user.id,
        run_id=result.run_id,
    )

    # 5. 返回最新任务状态
    return AgentRunCreateResponse(
        run_id=execution_result["run_id"],
        ticket_id=execution_result["ticket_id"],
        status=execution_result["status"],
    )


@router.get(
    "/runs/{run_id}",
    response_model=AgentRunDetailResponse,
    summary="查询 Agent 任务详情",
)
async def get_agent_run_detail(
    run_id: int = Path(..., gt=0),
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    """
    查询当前登录成员有权访问的 Agent 任务。

    通过 JWT 获取当前企业和成员身份，
    仅允许查询本人提交的工单所关联的任务。
    """

    result = await get_agent_run_detail_service(
        db=db,
        workspace_id=current_user.workspace.id,
        requester_id=current_user.member.id,
        run_id=run_id,
    )

    return result