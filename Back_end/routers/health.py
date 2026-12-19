from fastapi import APIRouter


router = APIRouter(prefix="/api/health", tags=["health"])


@router.get("/")
async def health():
    return {
        "status": "online",
        "service": "ServicePilot",
        "message": "Service is running"
    }