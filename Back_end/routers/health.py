from fastapi import APIRouter


router = APIRouter(prefix="/api/health", tags=["health"])


@router.get("/",summary="前后端健康检查")
async def health():
    return {
        "status": "online",
        "service": "ServicePilot",
        "message": "Service is running"
    }