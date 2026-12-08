"""건강 체크 엔드포인트."""

from fastapi import APIRouter
from ..models import HealthResponse

router = APIRouter()

@router.get("/health", response_model=HealthResponse)
async def health_check() -> HealthResponse:
    """서비스 및 백엔드 상태 확인."""
    return HealthResponse(
        status="ok",
        message="ShipCheck AI backend is running",
    )
