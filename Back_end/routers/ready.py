from fastapi import APIRouter, Request, HTTPException
from sqlalchemy import text

from config.db_config import async_engine


router = APIRouter(prefix="/api/ready", tags=["ready"])



@router.get("/",summary="Milvus MySQL依赖检查")
async def ready(request: Request):

    mysql_status = "connected"
    milvus_status = "connected"

    # ==========================================
    # 1. 检查 MySQL
    # ==========================================

    try:
        async with async_engine.connect() as conn:
            await conn.execute(text("SELECT 1"))

    except Exception:
        mysql_status = "disconnected"

    # ==========================================
    # 2. 检查 Milvus
    # ==========================================

    try:
        milvus_client = request.app.state.milvus_client

        await milvus_client.list_collections()

    except Exception:
        milvus_status = "disconnected"

    # ==========================================
    # 3. 汇总检查结果
    # ==========================================

    all_ready = (
        mysql_status == "connected"
        and milvus_status == "connected"
    )

    if not all_ready:
        raise HTTPException(
            status_code=503,
            detail={
                "status": "not_ready",
                "mysql": mysql_status,
                "milvus": milvus_status
            }
        )

    return {
        "status": "ready",
        "mysql": mysql_status,
        "milvus": milvus_status
    }