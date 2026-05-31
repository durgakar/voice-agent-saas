"""Validate Twilio webhook signatures (X-Twilio-Signature)."""

from __future__ import annotations

from fastapi import HTTPException, Request
from twilio.request_validator import RequestValidator

from app.config import Settings


def _canonical_url(request: Request, settings: Settings) -> str:
    if settings.public_base_url:
        base = settings.public_base_url.rstrip("/")
        path = request.url.path
        q = request.url.query
        return f"{base}{path}" + (f"?{q}" if q else "")
    return str(request.url)


def validate_twilio_request(request: Request, settings: Settings, form_params: dict[str, str]) -> None:
    if settings.twilio_skip_signature_validation:
        return
    token = (settings.twilio_auth_token or "").strip()
    if not token:
        raise HTTPException(
            status_code=503,
            detail="TWILIO_AUTH_TOKEN is required unless TWILIO_SKIP_SIGNATURE_VALIDATION=true",
        )
    sig = request.headers.get("X-Twilio-Signature") or ""
    url = _canonical_url(request, settings)
    if not RequestValidator(token).validate(url, form_params, sig):
        raise HTTPException(status_code=403, detail="Invalid Twilio signature")


def absolutize_path(settings: Settings, path: str) -> str:
    """Use PUBLIC_BASE_URL so Twilio hits the correct host behind proxies/ngrok."""
    if settings.public_base_url:
        return settings.public_base_url.rstrip("/") + path
    return path
