"""
Bridge Twilio Media Streams (μ-law 8 kHz) ↔ NVIDIA PersonaPlex moshi server WebSocket
(`/api/chat` binary protocol: \\x00 handshake, \\x01 Opus audio, \\x02 text).

PersonaPlex must be running separately, e.g.:
  SSL_DIR=$(mktemp -d); HF_TOKEN=... python -m moshi.server --ssl "$SSL_DIR" --host 0.0.0.0
See https://github.com/NVIDIA/personaplex
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import ssl
from typing import Any
from urllib.parse import quote

import websockets
from fastapi import WebSocket
from starlette.websockets import WebSocketDisconnect

from app.config import Settings
from app.services.audio_bridge import (
    FRAME_24K,
    MulawRingBuffer,
    Pcm24kRingBuffer,
    mulaw_chunk_to_pcm24k_float,
    pcm24k_float_to_mulaw_chunk,
)
from app.services.rag import retrieve_context

logger = logging.getLogger(__name__)


def build_personaplex_chat_uri(settings: Settings, *, rag_seed_query: str) -> str:
    base = (settings.personaplex_text_prompt_base or "").strip()
    ctx = retrieve_context(rag_seed_query, k=settings.personaplex_rag_top_k)
    if ctx:
        text_prompt = f"{base}\n\nKnowledge base context:\n{ctx}"
    else:
        text_prompt = base or " You enjoy having a good conversation. "
    if len(text_prompt) > 12000:
        text_prompt = text_prompt[:11997] + "..."
    vp = settings.personaplex_voice_prompt or "NATF2.pt"
    seed = settings.personaplex_seed
    q = (
        f"voice_prompt={quote(vp)}"
        f"&text_prompt={quote(text_prompt)}"
        f"&seed={seed}"
    )
    return (
        f"{settings.personaplex_ws_scheme}://{settings.personaplex_host}:{settings.personaplex_port}"
        f"/api/chat?{q}"
    )


def personaplex_ws_ssl_context(settings: Settings) -> ssl.SSLContext | None:
    if settings.personaplex_ws_scheme != "wss":
        return None
    ctx = ssl.create_default_context()
    if not settings.personaplex_verify_ssl:
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    return ctx


async def run_twilio_personaplex_bridge(
    twilio_ws: WebSocket,
    settings: Settings,
    *,
    rag_seed_query: str | None = None,
) -> None:
    try:
        import sphn
    except ImportError as e:
        logger.exception("sphn is required for PersonaPlex bridging")
        await twilio_ws.close(code=1011)
        raise RuntimeError("Install sphn: pip install 'sphn>=0.1.4,<0.2'") from e

    await twilio_ws.accept()

    seed_q = rag_seed_query or settings.personaplex_rag_seed_query
    uri = build_personaplex_chat_uri(settings, rag_seed_query=seed_q)
    ssl_ctx = personaplex_ws_ssl_context(settings)

    stream_sid: str | None = None
    media_format: dict[str, Any] = {}

    try:
        while stream_sid is None:
            raw = await twilio_ws.receive_text()
            msg = json.loads(raw)
            evt = msg.get("event")
            if evt == "connected":
                continue
            if evt == "start":
                start = msg.get("start") or {}
                stream_sid = start.get("streamSid")
                media_format = (start.get("mediaFormat") or {})
                break
            if evt == "stop":
                return
    except WebSocketDisconnect:
        return

    if not stream_sid:
        logger.warning("Twilio media: no streamSid in start")
        await twilio_ws.close()
        return

    sample_rate = settings.personaplex_sample_rate

    try:
        async with websockets.connect(
            uri,
            ssl=ssl_ctx,
            max_size=None,
            ping_interval=20,
            ping_timeout=60,
        ) as pplex:
            await _await_handshake(pplex)

            mulaw_buf = MulawRingBuffer()
            pcm24_buf = Pcm24kRingBuffer()
            opus_writer = sphn.OpusStreamWriter(sample_rate)
            opus_reader = sphn.OpusStreamReader(sample_rate)

            async def twilio_to_pplex() -> None:
                nonlocal stream_sid
                try:
                    while True:
                        raw = await twilio_ws.receive_text()
                        data = json.loads(raw)
                        evt = data.get("event")
                        if evt == "media":
                            payload_b64 = data.get("media", {}).get("payload") or ""
                            mulaw = base64.b64decode(payload_b64)
                            for frame in mulaw_buf.push(mulaw):
                                pcm24 = mulaw_chunk_to_pcm24k_float(frame)
                                for seg in pcm24_buf.push(pcm24):
                                    opus_writer.append_pcm(seg)
                                    while True:
                                        pkt = opus_writer.read_bytes()
                                        if not pkt:
                                            break
                                        await pplex.send(bytes([1]) + pkt)
                        elif evt == "stop":
                            break
                except WebSocketDisconnect:
                    pass
                except asyncio.CancelledError:
                    raise

            async def pplex_to_twilio() -> None:
                try:
                    while True:
                        msg = await pplex.recv()
                        if isinstance(msg, str):
                            continue
                        if not msg:
                            break
                        kind = msg[0]
                        if kind == 1:
                            opus_reader.append_bytes(msg[1:])
                            while True:
                                pcm = opus_reader.read_pcm()
                                if pcm is None or pcm.size == 0:
                                    break
                                flat = pcm.reshape(-1)
                                for i in range(0, int(flat.size), FRAME_24K):
                                    chunk = flat[i : i + FRAME_24K]
                                    if chunk.size < FRAME_24K:
                                        break
                                    mulaw = pcm24k_float_to_mulaw_chunk(chunk)
                                    out = {
                                        "event": "media",
                                        "streamSid": stream_sid,
                                        "media": {
                                            "payload": base64.b64encode(mulaw).decode("ascii"),
                                        },
                                    }
                                    await twilio_ws.send_text(json.dumps(out))
                        elif kind == 2:
                            pass
                        elif kind == 0:
                            pass
                except WebSocketDisconnect:
                    pass
                except asyncio.CancelledError:
                    raise

            t1 = asyncio.create_task(twilio_to_pplex())
            t2 = asyncio.create_task(pplex_to_twilio())
            done, pending = await asyncio.wait(
                {t1, t2},
                return_when=asyncio.FIRST_COMPLETED,
            )
            for t in pending:
                t.cancel()
                try:
                    await t
                except asyncio.CancelledError:
                    pass
            for t in done:
                if t.exception():
                    logger.warning("Bridge task ended with %s", t.exception())

    except OSError as e:
        logger.error("PersonaPlex connection failed: %s", e)
    except websockets.exceptions.WebSocketException as e:
        logger.error("PersonaPlex WebSocket error: %s", e)
    finally:
        try:
            await twilio_ws.close()
        except Exception:
            pass


async def _await_handshake(ws: Any) -> None:
    """Wait until moshi sends the single-byte \\x00 handshake."""
    while True:
        msg = await ws.recv()
        if isinstance(msg, bytes) and msg == b"\x00":
            return
