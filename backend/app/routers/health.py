from __future__ import annotations

from fastapi import APIRouter, Depends
from starlette.responses import JSONResponse

from app.config import Settings, get_settings
from app.services.personaplex_health import run_personaplex_readiness

router = APIRouter(tags=["health"])


@router.get("/health")
def health():
    return {"status": "ok"}


@router.get("/health/ready")
async def health_ready(settings: Settings = Depends(get_settings)):
    """
    Readiness for orchestrators (K8s, load balancers). Fails (503) when PersonaPlex
    is unreachable per `PERSONAPLEX_READINESS_MODE` (tcp or ws). Use `off` to skip the check.
    """
    ok, plex = await run_personaplex_readiness(settings)
    body: dict = {
        "status": "ready" if ok else "not_ready",
        "checks": {"personaplex": plex},
    }
    return JSONResponse(body, status_code=200 if ok else 503)
