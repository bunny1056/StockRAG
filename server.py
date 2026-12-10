"""Web server: FastAPI API + the static front end in ./web (replaces the old Streamlit app).

    python server.py                 # http://127.0.0.1:8000
    python server.py --port 8080 --host 0.0.0.0     (no auth — only expose on a trusted network)

Streaming endpoints use Server-Sent Events so the UI can show the LangGraph nodes / MCP tool calls live.
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
import os
import queue
import threading
import time
from contextlib import asynccontextmanager
from dataclasses import asdict
from functools import lru_cache

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

import metrics
from config import (
    COMPANIES, DOC_TYPE_LABELS, INDEX_DIR, INDEX_STATS, LLM_PROVIDER, MANIFEST, REPORTS_DIR, ROOT,
    SECTORS,
)

WEB_DIR = ROOT / "web"
TOPICS = {"growth", "margin", "risk"}
PROVIDER_KEYS = {"groq": "GROQ_API_KEY", "openai": "OPENAI_API_KEY", "gemini": "GOOGLE_API_KEY",
                 "anthropic": "ANTHROPIC_API_KEY"}

@asynccontextmanager
async def lifespan(_app):
    """Load the index + embedding model in the background so the first question isn't slow."""
    if index_ready():
        threading.Thread(target=lambda: get_store(), daemon=True).start()
    yield


app = FastAPI(title="Stock Research Intelligence", docs_url="/api/docs", openapi_url="/api/openapi.json",
              lifespan=lifespan)


# ----------------------------------------------------------------------------- shared resources

@lru_cache(maxsize=1)
def get_store():
    from rag import load_store
    return load_store()


@lru_cache(maxsize=8)
def get_llm_cached(provider: str):
    from llm import get_llm
    return get_llm(provider)


def index_ready() -> bool:
    return (INDEX_DIR / "index.faiss").exists()


_TTL: dict = {}


def cached(key, ttl, fn):
    hit = _TTL.get(key)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    val = fn()
    _TTL[key] = (time.time(), val)
    return val


# ----------------------------------------------------------------------------- request models

class _Filters(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    tickers: list[str] = []
    doc_types: list[str] = []
    topic: str | None = None
    provider: str | None = None

    @field_validator("tickers")
    @classmethod
    def _t(cls, v):
        bad = [t for t in v if t not in COMPANIES]
        if bad:
            raise ValueError(f"unknown tickers {bad}")
        return v

    @field_validator("doc_types")
    @classmethod
    def _d(cls, v):
        bad = [t for t in v if t not in DOC_TYPE_LABELS]
        if bad:
            raise ValueError(f"unknown doc types {bad}")
        return v

    @field_validator("topic")
    @classmethod
    def _topic(cls, v):
        if v in ("", "all"):
            return None
        if v is not None and v not in TOPICS:
            raise ValueError("topic must be growth, margin or risk")
        return v

    @field_validator("provider")
    @classmethod
    def _p(cls, v):
        if v is not None and v not in PROVIDER_KEYS:
            raise ValueError(f"provider must be one of {list(PROVIDER_KEYS)}")
        return v


class AskReq(_Filters):
    k: int = Field(6, ge=1, le=12)


class CompareReq(_Filters):
    k_per_company: int = Field(4, ge=1, le=8)

    @field_validator("tickers")
    @classmethod
    def _two(cls, v):
        if len(v) < 2 or len(v) > 5:
            raise ValueError("pick 2–5 companies")
        return v


class AgentReq(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    thread_id: str = Field("default", min_length=1, max_length=64, pattern=r"^[\w-]+$")
    provider: str | None = None


# ----------------------------------------------------------------------------- SSE helpers

def sse(event: str, data) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive"}


def answer_payload(a) -> dict:
    d = asdict(a)
    d["total_ms"] = a.total_ms
    return d


def stream_blocking(work) -> StreamingResponse:
    """Run blocking `work(emit_step) -> Answer` in a thread, relaying steps then the answer as SSE."""
    q: queue.Queue = queue.Queue()
    done = object()

    def run():
        try:
            q.put(("answer", answer_payload(work(lambda line: q.put(("step", {"text": line}))))))
        except Exception as e:  # surfaces e.g. a missing API key to the UI
            q.put(("error", {"message": f"{type(e).__name__}: {e}"}))
        finally:
            q.put(done)

    threading.Thread(target=run, daemon=True).start()

    def gen():
        while (item := q.get()) is not done:
            yield sse(*item)

    return StreamingResponse(gen(), media_type="text/event-stream", headers=SSE_HEADERS)


def _need_index():
    if not index_ready():
        raise HTTPException(503, "Index not built yet — run `python ingest.py` first.")


# ----------------------------------------------------------------------------- API

@app.get("/api/status")
def status():
    from mcp_config import load_connections
    stats = json.loads(INDEX_STATS.read_text()) if INDEX_STATS.exists() else None
    try:
        mcp = [{"name": n, "transport": c["transport"]} for n, c in load_connections().items()]
    except Exception:
        mcp = []
    return {
        "index_ready": index_ready(),
        "stats": {k: stats[k] for k in ("documents", "pages", "chunks", "companies", "sectors", "topics")
                  if k in stats} if stats else None,
        "default_provider": LLM_PROVIDER,
        "providers": [{"id": p, "configured": bool(os.getenv(k))} for p, k in PROVIDER_KEYS.items()],
        "companies": [{"ticker": t, "name": c["name"], "sector": c["sector"]} for t, c in COMPANIES.items()],
        "sectors": SECTORS,
        "doc_types": DOC_TYPE_LABELS,
        "mcp_servers": mcp,
    }


@app.post("/api/ask")
def ask_endpoint(req: AskReq):
    _need_index()
    from rag import ask

    def work(emit):
        return ask(get_store(), get_llm_cached(req.provider or LLM_PROVIDER), req.question, k=req.k,
                   tickers=req.tickers or None, topic=req.topic, doc_types=req.doc_types or None,
                   on_step=emit)
    return stream_blocking(work)


@app.post("/api/compare")
def compare_endpoint(req: CompareReq):
    _need_index()
    from rag import compare

    def work(emit):
        return compare(get_store(), get_llm_cached(req.provider or LLM_PROVIDER), req.question,
                       req.tickers, k_per_company=req.k_per_company, topic=req.topic,
                       doc_types=req.doc_types or None, on_step=emit)
    return stream_blocking(work)


@app.post("/api/agent")
async def agent_endpoint(req: AgentReq):
    _need_index()
    from agent import run_agent

    async def gen():
        q: asyncio.Queue = asyncio.Queue()

        async def work():
            try:
                llm = get_llm_cached(req.provider or LLM_PROVIDER)
                res = await run_agent(req.question, llm, thread_id=req.thread_id, on_event=q.put)
                await q.put({"type": "answer", "text": res.text, "steps": res.steps,
                             "servers": res.servers, "warnings": res.warnings})
            except Exception as e:
                await q.put({"type": "error", "message": f"{type(e).__name__}: {e}"})
            finally:
                await q.put(None)

        task = asyncio.create_task(work())
        try:
            while (ev := await q.get()) is not None:
                yield sse(ev["type"], ev)
        finally:
            task.cancel()           # client went away

    return StreamingResponse(gen(), media_type="text/event-stream", headers=SSE_HEADERS)


def _tickers(raw: str) -> list[str]:
    ts = [t for t in raw.split(",") if t]
    bad = [t for t in ts if t not in COMPANIES]
    if bad or not ts:
        raise HTTPException(400, f"unknown or empty tickers {bad}")
    return ts


@app.get("/api/metrics/snapshot")
def snapshot(tickers: str = Query(...)):
    ts = _tickers(tickers)
    return cached(("snap", tuple(ts)), 3600, lambda: metrics.records(metrics.snapshot(ts)))


@app.get("/api/metrics/prices")
def prices(tickers: str = Query(...), period: str = Query("1y", pattern=r"^(1mo|3mo|6mo|1y|2y|5y)$")):
    ts = _tickers(tickers)

    def build():
        df = metrics.price_history(ts, period)
        if df.empty:
            return {"dates": [], "series": {}}
        step = max(1, len(df) // 260)               # keep payloads small
        df = df.iloc[::step].round(2)
        return {"dates": [d.strftime("%Y-%m-%d") for d in df.index],
                "series": {c: [None if v != v else v for v in df[c].tolist()] for c in df.columns}}
    return cached(("px", tuple(ts), period), 3600, build)


@app.get("/api/metrics/financials")
def financials(ticker: str = Query(...)):
    _tickers(ticker)
    return cached(("fin", ticker), 6 * 3600,
                  lambda: (lambda df: [] if df.empty else metrics.records(df.reset_index(names="year")))(
                      metrics.annual_financials(ticker)))


@app.get("/api/corpus")
def corpus():
    rows = []
    stats = json.loads(INDEX_STATS.read_text()) if INDEX_STATS.exists() else {}
    per_doc = stats.get("pages_per_document", {})
    if MANIFEST.exists():
        with open(MANIFEST, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                rows.append({
                    "ticker": r["ticker"], "company": r["company"], "sector": r["sector"],
                    "doc_type": r["doc_type"], "doc_label": DOC_TYPE_LABELS.get(r["doc_type"], r["doc_type"]),
                    "period": r["period"], "filename": r["filename"], "url": r.get("url", ""),
                    "downloaded": (REPORTS_DIR / r["ticker"] / r["filename"]).exists(),
                    "indexed_pages": per_doc.get(r["filename"], 0),
                })
    return {"documents": rows, "stats": stats and {k: v for k, v in stats.items() if k != "pages_per_document"}}


# ----------------------------------------------------------------------------- static front end
# Mounted last so /api/* wins. html=True serves web/index.html at "/".
if WEB_DIR.exists():
    app.mount("/", StaticFiles(directory=str(WEB_DIR), html=True), name="web")


def main():
    import uvicorn
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    a = ap.parse_args()
    print(f"\n  Stock Research Intelligence → http://{a.host if a.host != '0.0.0.0' else 'localhost'}:{a.port}\n")
    uvicorn.run(app, host=a.host, port=a.port, log_level="info")


if __name__ == "__main__":
    main()
