"""Local sentence-transformers embedder (free, no API key). Uses a GPU automatically if present."""
from __future__ import annotations

from functools import lru_cache

import numpy as np

from config import EMBED_MODEL


class Embedder:
    """Thin wrapper exposing embed_documents / embed_query → normalised float32 arrays."""

    def __init__(self, model_name: str = EMBED_MODEL):
        from sentence_transformers import SentenceTransformer
        try:
            import torch
            device = "cuda" if torch.cuda.is_available() else "cpu"
        except ImportError:
            device = "cpu"
        self.model = SentenceTransformer(model_name, device=device)

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        v = self.model.encode(texts, batch_size=64, normalize_embeddings=True,
                              show_progress_bar=False, convert_to_numpy=True)
        return np.ascontiguousarray(v, dtype=np.float32)

    def embed_query(self, text: str) -> np.ndarray:
        return self.embed_documents([text])[0]


class HashEmbedder:
    """Offline bag-of-words hashing embedder (no model download). For tests / CI only:
    set EMBED_MODEL=hash-test. Retrieval quality is far below bge-small."""

    DIM = 512

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        import re
        import zlib
        out = np.zeros((len(texts), self.DIM), dtype=np.float32)
        for i, t in enumerate(texts):
            for w in re.findall(r"[a-z0-9]+", t.lower()):
                out[i, zlib.crc32(w.encode()) % self.DIM] += 1.0
        n = np.linalg.norm(out, axis=1, keepdims=True)
        return out / np.maximum(n, 1e-9)

    def embed_query(self, text: str) -> np.ndarray:
        return self.embed_documents([text])[0]


@lru_cache(maxsize=1)
def get_embeddings():
    return HashEmbedder() if EMBED_MODEL == "hash-test" else Embedder()
