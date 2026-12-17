"""Health check endpoint."""

from __future__ import annotations

from fastapi import APIRouter

from app.domain.models import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def get_health() -> HealthResponse:
    """Liveness probe (no authentication required)."""
    return HealthResponse(status="ok")
