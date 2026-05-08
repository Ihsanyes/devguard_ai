from __future__ import annotations

import hashlib


class HashEmbeddingFallback:
    """Small deterministic fallback for local tests when no embedding provider is configured."""

    def embed(self, text: str, dimensions: int = 64) -> list[float]:
        digest = hashlib.sha256(text.encode("utf-8", errors="ignore")).digest()
        values = []
        while len(values) < dimensions:
            for byte in digest:
                values.append((byte / 255.0) * 2 - 1)
                if len(values) == dimensions:
                    break
            digest = hashlib.sha256(digest).digest()
        return values

