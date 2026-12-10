"""Build the FAISS index: load PDFs → clean → chunk → tag topics → embed → save.

Usage:  python ingest.py            (rebuilds data/faiss_index from data/reports)
"""
import csv
import json
import re
import time
from collections import Counter
from pathlib import Path

from pypdf import PdfReader

from config import (
    CHUNK_OVERLAP, CHUNK_SIZE, COMPANIES, DOC_TYPE_LABELS, INDEX_DIR, INDEX_STATS,
    MANIFEST, REPORTS_DIR, TOPIC_KEYWORDS,
)
from embeddings import get_embeddings
from splitter import split_text
from store import Document, VectorStore

MIN_PAGE_CHARS = 200     # skip covers, blank and image-only pages
BATCH = 256              # embed in batches so progress is visible


def load_manifest() -> dict[str, dict]:
    if not MANIFEST.exists():
        return {}
    with open(MANIFEST, newline="", encoding="utf-8") as f:
        return {r["filename"]: r for r in csv.DictReader(f)}


def infer_meta(path: Path) -> dict:
    """Fallback for PDFs dropped in without a manifest row: <TICKER>_<doc_type>_<period>.pdf"""
    ticker = path.parent.name
    parts = path.stem.split("_")
    period = parts[-1] if len(parts) > 1 else "NA"
    doc_type = "_".join(parts[1:-1]) if len(parts) > 2 else "annual_report"
    c = COMPANIES.get(ticker, {"name": ticker, "sector": "Other"})
    return {"ticker": ticker, "company": c["name"], "sector": c["sector"],
            "doc_type": doc_type, "period": period, "url": ""}


def clean(text: str) -> str:
    text = text.replace("\x00", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def tag_topics(text: str) -> dict:
    """Keyword-density tagging → metadata flags used for growth/margin/risk filtering."""
    low = text.lower()
    tags = {}
    for topic, kws in TOPIC_KEYWORDS.items():
        hits = sum(low.count(k) for k in kws)
        tags[f"topic_{topic}"] = hits >= 2
    tags["topics"] = ",".join(t for t in TOPIC_KEYWORDS if tags[f"topic_{t}"])
    return tags


def load_pages() -> tuple[list[Document], Counter]:
    manifest = load_manifest()
    pdfs = sorted(REPORTS_DIR.glob("*/*.pdf"))
    if not pdfs:
        raise SystemExit(f"No PDFs found in {REPORTS_DIR}. Run scripts/download_reports.py first.")

    pages, per_doc = [], Counter()
    for i, path in enumerate(pdfs, 1):
        row = manifest.get(path.name) or infer_meta(path)
        base = {
            "ticker": row["ticker"], "company": row["company"], "sector": row["sector"],
            "doc_type": row["doc_type"], "period": row["period"],
            "doc_label": f"{DOC_TYPE_LABELS.get(row['doc_type'], row['doc_type'])} {row['period']}",
            "source_file": path.name, "url": row.get("url", ""),
        }
        try:
            reader = PdfReader(str(path))
            raw = [(pg.extract_text() or "") for pg in reader.pages]
        except Exception as e:
            print(f"  ! could not read {path.name}: {e}")
            continue
        kept = 0
        for page_no, page_text in enumerate(raw, 1):
            text = clean(page_text)
            if len(text) < MIN_PAGE_CHARS:
                continue
            pages.append(Document(page_content=text, metadata={**base, "page": page_no}))
            kept += 1
        per_doc[path.name] = kept
        print(f"[{i}/{len(pdfs)}] {path.name}: {kept}/{len(raw)} pages kept")
    return pages, per_doc


def build_index() -> None:
    t0 = time.time()
    pages, per_doc = load_pages()

    chunks = [Document(t, dict(p.metadata))
              for p in pages for t in split_text(p.page_content, CHUNK_SIZE, CHUNK_OVERLAP)]
    for c in chunks:
        c.metadata.update(tag_topics(c.page_content))
        # Prefix company/doc context so the embedding "knows" whose text this is —
        # this noticeably improves queries like "TCS margin outlook".
        m = c.metadata
        c.page_content = f"[{m['company']} ({m['ticker']}) | {m['doc_label']} | p.{m['page']}]\n{c.page_content}"
    print(f"\n{len(pages)} pages → {len(chunks)} chunks. Embedding…")

    store = VectorStore.build(chunks, get_embeddings(), batch=BATCH,
                              progress=lambda done, total: print(f"  embedded {done}/{total}"))
    store.save(INDEX_DIR)

    stats = {
        "documents": len(per_doc),
        "pages": len(pages),
        "chunks": len(chunks),
        "companies": dict(Counter(c.metadata["ticker"] for c in chunks)),
        "sectors": dict(Counter(c.metadata["sector"] for c in chunks)),
        "topics": {t: sum(c.metadata[f"topic_{t}"] for c in chunks) for t in TOPIC_KEYWORDS},
        "pages_per_document": dict(per_doc),
        "build_seconds": round(time.time() - t0, 1),
    }
    INDEX_STATS.write_text(json.dumps(stats, indent=2))
    print(f"\nSaved index to {INDEX_DIR} in {stats['build_seconds']}s")
    print(json.dumps({k: v for k, v in stats.items() if k != "pages_per_document"}, indent=2))


if __name__ == "__main__":
    build_index()
