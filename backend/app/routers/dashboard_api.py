"""Aggregated status for the operator dashboard."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.config import Settings, get_settings
from app.services.personaplex_health import run_personaplex_readiness
from app.services.rag import store

router = APIRouter(prefix="/api", tags=["dashboard"])


@router.get("/status")
async def dashboard_status(settings: Settings = Depends(get_settings)):
    ready, personaplex = await run_personaplex_readiness(settings)
    return {
        "service": "voice-agent-saas",
        "version": "0.3.0",
        "health": "ok",
        "ready": ready,
        "personaplex_check": personaplex,
        "rag": {"total_chunks": store.count()},
        "twilio": {
            "public_base_url_configured": bool((settings.public_base_url or "").strip()),
        },
        "personaplex": {
            "host": settings.personaplex_host,
            "port": settings.personaplex_port,
            "scheme": settings.personaplex_ws_scheme,
            "voice_prompt": settings.personaplex_voice_prompt,
            "readiness_mode": settings.personaplex_readiness_mode,
        },
    }
