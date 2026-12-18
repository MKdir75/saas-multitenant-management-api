from fastapi import APIRouter

router = APIRouter()


@router.get("/", tags=["Health"])
async def health_check() -> dict[str, str]:
    return {
        "success": "true",
        "status": "healthy",
        "message": "API is running",
    }
