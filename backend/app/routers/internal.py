"""Internal maintenance APIs — protect with ADMIN_API_KEY in production."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field

from app.config import Settings, get_settings
from app.middleware.security import limiter
from app.services.rag import store

router = APIRouter(prefix="/internal", tags=["internal"])


class IngestBody(BaseModel):
    text: str = Field(..., min_length=1)
    doc_id: str = "default"


def _admin_guard(
    settings: Settings,
    authorization: str | None,
) -> None:
    key = (settings.admin_api_key or "").strip()
    if settings.is_production and not key:
        raise HTTPException(
            status_code=503,
            detail="ADMIN_API_KEY is required when ENVIRONMENT=production",
        )
    if not key:
        return
    expected = f"Bearer {key}"
    if (authorization or "") != expected:
        raise HTTPException(status_code=401, detail="Unauthorized")


@router.post("/rag/ingest")
@limiter.limit("30/minute")
async def rag_ingest(
    request: Request,
    body: IngestBody,
    settings: Settings = Depends(get_settings),
    authorization: str | None = Header(None, alias="Authorization"),
):
    _admin_guard(settings, authorization)
    n = store.ingest_text(body.text, doc_id=body.doc_id)
    return {"chunks_added": n, "total_chunks": store.count()}
