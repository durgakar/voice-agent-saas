"""Readiness probes for NVIDIA PersonaPlex (Moshi) — TCP port or full WebSocket handshake."""

from __future__ import annotations

import asyncio
import logging
import socket
from typing import Literal

import websockets

from app.config import Settings
from app.services.personaplex_bridge import build_personaplex_chat_uri, personaplex_ws_ssl_context

logger = logging.getLogger(__name__)

ReadinessMode = Literal["off", "tcp", "ws"]


async def probe_personaplex_tcp(host: str, port: int, *, timeout: float) -> tuple[bool, str | None]:
    """Return (ok, error_message). Cheap check that something accepts TCP (no GPU load on PersonaPlex)."""

    def _sync_try() -> tuple[bool, str | None]:
        try:
            s = socket.create_connection((host, port), timeout=timeout)
            s.close()
            return True, None
        except OSError as e:
            return False, str(e)

    loop = asyncio.get_event_loop()
    # socket.create_connection is blocking; run in executor to not block the event loop
    return await loop.run_in_executor(None, lambda: _sync_try())


async def probe_personaplex_ws(settings: Settings, *, timeout: float) -> tuple[bool, str | None]:
    """
    Open /api/chat like the real bridge and wait for Moshi's \\x00 handshake.
    Triggers model path on the server — use higher timeout on cold GPU; avoid hammering in tight loops.
    """
    uri = build_personaplex_chat_uri(settings, rag_seed_query="readiness")
    ssl_ctx = personaplex_ws_ssl_context(settings)
    kw: dict = {
        "max_size": None,
        "open_timeout": timeout,
        "ping_interval": 20,
        "ping_timeout": max(20.0, timeout),
    }
    if ssl_ctx is not None:
        kw["ssl"] = ssl_ctx
    try:
        async with websockets.connect(uri, **kw) as ws:
            for _ in range(512):
                msg = await asyncio.wait_for(ws.recv(), timeout=timeout)
                if isinstance(msg, bytes) and msg == b"\x00":
                    return True, None
        return False, "closed before \\x00 handshake"
    except asyncio.TimeoutError:
        return False, f"timeout after {timeout}s waiting for PersonaPlex handshake"
    except Exception as e:
        logger.debug("PersonaPlex WS probe failed: %s", e)
        return False, str(e)


async def run_personaplex_readiness(
    settings: Settings,
) -> tuple[bool, dict[str, str | bool | float | None]]:
    """
    Returns (all_ok, detail_dict).
    """
    mode = (settings.personaplex_readiness_mode or "tcp").strip().lower()
    if mode not in ("off", "tcp", "ws"):
        mode = "tcp"

    if mode == "off":
        return True, {"personaplex": "skipped", "mode": "off", "ok": True}

    if mode == "tcp":
        ok, err = await probe_personaplex_tcp(
            settings.personaplex_host,
            settings.personaplex_port,
            timeout=settings.personaplex_readiness_tcp_timeout,
        )
        return ok, {
            "personaplex": "tcp",
            "mode": "tcp",
            "ok": ok,
            "host": settings.personaplex_host,
            "port": settings.personaplex_port,
            "error": err,
        }

    # ws
    ok, err = await probe_personaplex_ws(
        settings,
        timeout=settings.personaplex_readiness_ws_timeout,
    )
    return ok, {
        "personaplex": "ws",
        "mode": "ws",
        "ok": ok,
        "error": err,
    }
