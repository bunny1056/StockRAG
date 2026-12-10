"""Minimal FAISS vector store with metadata (replaces langchain-community's FAISS wrapper).

Layout on disk:  <dir>/index.faiss  (vectors)  +  <dir>/docs.json  (text + metadata, same order)
Vectors are L2-normalised, so inner product == cosine similarity (higher = more relevant).
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import faiss
import numpy as np


@dataclass
class Document:
    page_content: str
    metadata: dict = field(default_factory=dict)


class VectorStore:
    def __init__(self, index: faiss.Index, docs: list[Document], embedder):
        self.index, self.docs, self.embedder = index, docs, embedder

    @property
    def ntotal(self) -> int:
        return self.index.ntotal

    # ------------------------------------------------------------------ build / persist
    @classmethod
    def build(cls, docs: list[Document], embedder, batch: int = 256, progress=None) -> "VectorStore":
        index = None
        for start in range(0, len(docs), batch):
            vecs = embedder.embed_documents([d.page_content for d in docs[start:start + batch]])
            if index is None:
                index = faiss.IndexFlatIP(vecs.shape[1])
            index.add(vecs)
            if progress:
                progress(min(start + batch, len(docs)), len(docs))
        if index is None:
            raise ValueError("No documents to index.")
        return cls(index, docs, embedder)

    def save(self, directory: Path) -> None:
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        faiss.write_index(self.index, str(directory / "index.faiss"))
        payload = [{"text": d.page_content, "metadata": d.metadata} for d in self.docs]
        (directory / "docs.json").write_text(json.dumps(payload), encoding="utf-8")

    @classmethod
    def load(cls, directory: Path, embedder) -> "VectorStore":
        directory = Path(directory)
        index = faiss.read_index(str(directory / "index.faiss"))
        raw = json.loads((directory / "docs.json").read_text(encoding="utf-8"))
        docs = [Document(r["text"], r["metadata"]) for r in raw]
        if index.ntotal != len(docs):
            raise ValueError("Index and docs.json are out of sync — re-run `python ingest.py`.")
        return cls(index, docs, embedder)

    # ------------------------------------------------------------------ search
    def search(self, query: str, k: int = 6,
               where: Callable[[dict], bool] | None = None) -> list[tuple[Document, float]]:
        """Top-k (document, cosine similarity). `where` filters on metadata *before* ranking,
        so a filtered search still returns k results whenever k matching chunks exist."""
        q = self.embedder.embed_query(query).reshape(1, -1)
        params = None
        if where is not None:
            allowed = np.fromiter((i for i, d in enumerate(self.docs) if where(d.metadata)),
                                  dtype=np.int64)
            if allowed.size == 0:
                return []
            params = faiss.SearchParameters()
            params.sel = faiss.IDSelectorBatch(allowed)
            k = min(k, int(allowed.size))
        k = min(k, self.ntotal)
        scores, ids = self.index.search(q, k, params=params)
        return [(self.docs[i], float(s)) for i, s in zip(ids[0], scores[0]) if i >= 0]
