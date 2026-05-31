"""
Retrieval layer — in-memory lexical baseline. Swap chunks store / scorer for
pgvector, Pinecone, OpenSearch, etc. without changing callers.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field


def _tokenize(text: str) -> set[str]:
    return {t for t in re.split(r"\W+", text.lower()) if len(t) > 1}


@dataclass
class Chunk:
    text: str
    doc_id: str = "default"
    metadata: dict = field(default_factory=dict)


class RagStore:
    def __init__(self) -> None:
        self._chunks: list[Chunk] = []

    def clear(self) -> None:
        self._chunks.clear()

    def ingest_text(self, text: str, doc_id: str = "default", **meta: str) -> int:
        """Split into paragraph-ish chunks and append. Returns number of chunks stored."""
        parts = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
        if not parts:
            parts = [text.strip()] if text.strip() else []
        n = 0
        for p in parts:
            self._chunks.append(Chunk(p, doc_id=doc_id, metadata=dict(meta)))
            n += 1
        return n

    def count(self) -> int:
        return len(self._chunks)

    def retrieve(self, query: str, k: int = 4) -> list[str]:
        """Lexical overlap scoring — no external embedding dependency."""
        if not query.strip() or not self._chunks:
            return []
        q = _tokenize(query)
        if not q:
            return []
        scored: list[tuple[float, str]] = []
        for c in self._chunks:
            ct = _tokenize(c.text)
            if not ct:
                continue
            overlap = len(q & ct) / (len(q) ** 0.5 * len(ct) ** 0.5 + 1e-9)
            if overlap > 0:
                scored.append((overlap, c.text))
        scored.sort(key=lambda x: -x[0])
        return [t for _, t in scored[:k]]


# Process-global store for the scaffold (single-tenant demo). Replace with tenant-scoped DI for prod.
store = RagStore()


def retrieve_context(query: str, k: int = 4) -> str:
    chunks = store.retrieve(query, k=k)
    if not chunks:
        return ""
    return "\n\n".join(f"- {c}" for c in chunks)
