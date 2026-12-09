"""Health check endpoints used by Docker, hosting platforms and the frontend."""

from fastapi import APIRouter, Response, status

from app.api.dependencies import DatabaseDep
from app.schemas.health import HealthResponse, ReadinessResponse

router = APIRouter(prefix="/health", tags=["health"])


@router.get("", response_model=HealthResponse, summary="Liveness check")
def liveness() -> HealthResponse:
    """Report that the process is running. Does not check dependencies."""
    return HealthResponse(status="ok")


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    summary="Readiness check",
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ReadinessResponse}},
)
def readiness(database: DatabaseDep, response: Response) -> ReadinessResponse:
    """Report whether the application can serve requests (database reachable)."""
    database_ok = database.check_connection()
    if not database_ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadinessResponse(
        status="ok" if database_ok else "unavailable",
        checks={"database": "ok" if database_ok else "unavailable"},
    )
