"""Filtered retrieval + context formatting (framework-free)."""
from __future__ import annotations

from store import Document, VectorStore


def make_filter(tickers=None, topic=None, doc_types=None, sectors=None):
    tickers, doc_types, sectors = (set(x) if x else None for x in (tickers, doc_types, sectors))
    if not any([tickers, topic, doc_types, sectors]):
        return None

    def _f(md: dict) -> bool:
        if tickers and md.get("ticker") not in tickers:
            return False
        if sectors and md.get("sector") not in sectors:
            return False
        if doc_types and md.get("doc_type") not in doc_types:
            return False
        if topic and not md.get(f"topic_{topic}", False):
            return False
        return True
    return _f


def retrieve(store: VectorStore, query: str, k: int = 6, tickers=None, topic=None,
             doc_types=None, sectors=None) -> list[tuple[Document, float]]:
    # Metadata filtering happens inside FAISS (before ranking); over-fetch 2k to leave room for dedupe.
    hits = store.search(query, k=2 * k, where=make_filter(tickers, topic, doc_types, sectors))
    return _dedupe(hits)[:k]


def _dedupe(hits):
    """Drop near-identical chunks (same file + page + opening text) so citations stay diverse."""
    seen, out = set(), []
    for d, s in hits:
        key = (d.metadata.get("source_file"), d.metadata.get("page"), d.page_content[:120])
        if key not in seen:
            seen.add(key)
            out.append((d, s))
    return out


def format_context(docs: list[Document]) -> str:
    blocks = []
    for i, d in enumerate(docs, 1):
        m = d.metadata
        blocks.append(f"[{i}] {m['company']} ({m['ticker']}) — {m['doc_label']}, page {m['page']}\n"
                      f"{d.page_content}")
    return "\n\n---\n\n".join(blocks)


def source_cards(hits) -> list[dict]:
    out = []
    for i, (d, score) in enumerate(hits, 1):
        m = d.metadata
        body = d.page_content.split("\n", 1)[-1]
        out.append({
            "n": i, "company": m["company"], "ticker": m["ticker"], "sector": m["sector"],
            "document": m["doc_label"], "page": m["page"], "file": m["source_file"],
            "url": m.get("url", ""), "topics": m.get("topics", ""),
            "score": round(float(score), 3), "snippet": body[:600],
        })
    return out
