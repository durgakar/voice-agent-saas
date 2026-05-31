"""Twilio Voice — NVIDIA PersonaPlex via Media Streams; SMS/status stubs."""

from __future__ import annotations

import logging
from urllib.parse import quote

from fastapi import APIRouter, Depends, Request, Response, WebSocket
from twilio.twiml.voice_response import Connect, Stream, VoiceResponse

from app.config import Settings, get_settings
from app.middleware.security import limiter
from app.services.personaplex_bridge import run_twilio_personaplex_bridge
from app.twilio_auth import validate_twilio_request

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/twilio", tags=["twilio"])


async def _form_params(request: Request) -> dict[str, str]:
    form = await request.form()
    return {k: str(v) for k, v in form.items()}


def _wss_stream_url(settings: Settings) -> str:
    base = (settings.public_base_url or "").strip().rstrip("/")
    if not base:
        return ""
    if base.startswith("https://"):
        origin = base.replace("https://", "wss://", 1)
    elif base.startswith("http://"):
        origin = base.replace("http://", "ws://", 1)
    else:
        origin = f"wss://{base}"
    path = "/twilio/media"
    parts: list[str] = []
    if settings.twilio_media_stream_token:
        parts.append(f"token={quote(settings.twilio_media_stream_token)}")
    if settings.personaplex_rag_seed_query:
        parts.append(f"rag_query={quote(settings.personaplex_rag_seed_query)}")
    q = ("?" + "&".join(parts)) if parts else ""
    return f"{origin}{path}{q}"


@router.api_route("/voice/incoming", methods=["GET", "POST"])
@limiter.limit("120/minute")
async def voice_incoming(
    request: Request,
    settings: Settings = Depends(get_settings),
):
    params = await _form_params(request)
    validate_twilio_request(request, settings, params)

    vr = VoiceResponse()
    stream_url = _wss_stream_url(settings)
    if not stream_url:
        vr.say(
            "This line is not configured for streaming voice. "
            "Set PUBLIC_BASE_URL to your public https origin so Twilio can open a WebSocket."
        )
        return Response(content=str(vr), media_type="application/xml")

    connect = Connect()
    stream = Stream(url=stream_url)
    connect.append(stream)
    vr.append(connect)
    return Response(content=str(vr), media_type="application/xml")


@router.websocket("/media")
async def twilio_media_stream(websocket: WebSocket) -> None:
    """Twilio Media Streams → PersonaPlex moshi `moshi.server` WebSocket (`/api/chat`)."""
    settings = get_settings()
    tok = websocket.query_params.get("token") or ""
    expected = (settings.twilio_media_stream_token or "").strip()
    if expected and tok != expected:
        await websocket.close(code=4401)
        return
    rag_query = websocket.query_params.get("rag_query")
    try:
        await run_twilio_personaplex_bridge(
            websocket,
            settings,
            rag_seed_query=rag_query,
        )
    except RuntimeError as e:
        logger.error("%s", e)
        try:
            await websocket.close(code=1011)
        except Exception:
            pass


@router.post("/sms/incoming")
@limiter.limit("60/minute")
async def sms_incoming(
    request: Request,
    settings: Settings = Depends(get_settings),
):
    params = await _form_params(request)
    validate_twilio_request(request, settings, params)

    from twilio.twiml.messaging_response import MessagingResponse

    body = (params.get("Body") or "").strip()
    mr = MessagingResponse()
    mr.message(
        f"SMS stub: {body[:160] or '(empty)'} — voice uses NVIDIA PersonaPlex; extend SMS separately if needed."
    )
    return Response(content=str(mr), media_type="application/xml")


@router.post("/status")
@limiter.limit("300/minute")
async def status_callback(
    request: Request,
    settings: Settings = Depends(get_settings),
):
    params = await _form_params(request)
    validate_twilio_request(request, settings, params)
    return {"received": True, "CallSid": params.get("CallSid")}
