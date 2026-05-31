"""Twilio μ-law 8 kHz ↔ PersonaPlex / Moshi linear PCM at 24 kHz (frame-aligned for sphn Opus)."""

from __future__ import annotations

import audioop
from collections import deque

import numpy as np

# Opus frames used by sphn OpusStreamWriter at 24 kHz (see allowed frame sizes).
FRAME_24K = 480  # 20 ms @ 24 kHz — pairs with 160 samples @ 8 kHz (20 ms)


def mulaw_chunk_to_pcm24k_float(mulaw_bytes: bytes, *, samples_8k: int = 160) -> np.ndarray:
    """Decode one Twilio μ-law chunk (default 20 ms @ 8 kHz) and upsample 8 kHz → 24 kHz."""
    if len(mulaw_bytes) < samples_8k:
        mulaw_bytes = mulaw_bytes.ljust(samples_8k, b"\xff")
    lin16 = audioop.ulaw2lin(mulaw_bytes[:samples_8k], 2)
    pcm8 = np.frombuffer(lin16, dtype=np.int16).astype(np.float32) / 32768.0
    return _upsample_8k_to_24k(pcm8)


def pcm24k_float_to_mulaw_chunk(pcm24: np.ndarray) -> bytes:
    """Downsample 24 kHz float PCM to 8 kHz int16 μ-law (160-byte chunk)."""
    if pcm24.size < FRAME_24K:
        pcm24 = np.pad(pcm24, (0, FRAME_24K - pcm24.size))
    pcm8 = _downsample_24k_to_8k(pcm24[:FRAME_24K])
    pcm16 = np.clip(np.round(pcm8 * 32767.0), -32768, 32767).astype(np.int16)
    return audioop.lin2ulaw(pcm16.tobytes(), 2)


def _upsample_8k_to_24k(pcm8: np.ndarray) -> np.ndarray:
    n = pcm8.shape[0]
    out_len = n * 3
    x_old = np.arange(n, dtype=np.float32)
    x_new = np.linspace(0, n - 1, out_len, dtype=np.float32)
    return np.interp(x_new, x_old, pcm8.astype(np.float32)).astype(np.float32)


def _downsample_24k_to_8k(pcm24: np.ndarray) -> np.ndarray:
    n = pcm24.shape[0]
    out_len = n // 3
    x_old = np.arange(n, dtype=np.float32)
    x_new = np.linspace(0, n - 1, out_len, dtype=np.float32)
    return np.interp(x_new, x_old, pcm24.astype(np.float32)).astype(np.float32)


class MulawRingBuffer:
    """Accumulate inbound μ-law bytes until full 160-byte frames exist."""

    def __init__(self, frame_bytes: int = 160) -> None:
        self._frame_bytes = frame_bytes
        self._buf = bytearray()

    def push(self, data: bytes) -> list[bytes]:
        self._buf.extend(data)
        out: list[bytes] = []
        while len(self._buf) >= self._frame_bytes:
            out.append(bytes(self._buf[: self._frame_bytes]))
            del self._buf[: self._frame_bytes]
        return out


class Pcm24kRingBuffer:
    """Accumulate 24 kHz float samples until a full 480-sample Opus frame is available."""

    def __init__(self, frame_samples: int = FRAME_24K) -> None:
        self._frame = frame_samples
        self._q: deque[float] = deque()

    def push(self, pcm: np.ndarray) -> list[np.ndarray]:
        self._q.extend(pcm.tolist())
        out: list[np.ndarray] = []
        while len(self._q) >= self._frame:
            chunk = [self._q.popleft() for _ in range(self._frame)]
            out.append(np.array(chunk, dtype=np.float32))
        return out
