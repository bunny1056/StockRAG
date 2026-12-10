"""MCP server: semantic search over the indexed filings (annual reports, concalls, decks).

Run standalone:
  python -m mcp_servers.filings_server                              # stdio (what the agent uses)
  python -m mcp_servers.filings_server --transport streamable-http  # http://127.0.0.1:8001/mcp

Any MCP client (Claude Desktop, Claude Code, Cursor, the LangGraph agent in agent.py) can use it.
NB: stdio servers must never print to stdout — it carries the protocol.
"""
from __future__ import annotations

import argparse
import json
from functools import lru_cache

from mcp.server.fastmcp import FastMCP

from config import COMPANIES, DOC_TYPE_LABELS, INDEX_STATS, SECTORS
from retrieval import retrieve, source_cards

mcp = FastMCP("stock-filings", host="127.0.0.1", port=8001)


@lru_cache(maxsize=1)
def _store():
    from rag import load_store          # lazy: loading the embedding model takes a few seconds
    return load_store()


def _validate(tickers, doc_types, topic):
    bad = [t for t in (tickers or []) if t not in COMPANIES]
    if bad:
        raise ValueError(f"Unknown ticker(s) {bad}. Valid: {list(COMPANIES)}")
    bad = [d for d in (doc_types or []) if d not in DOC_TYPE_LABELS]
    if bad:
        raise ValueError(f"Unknown doc_type(s) {bad}. Valid: {list(DOC_TYPE_LABELS)}")
    if topic not in (None, "growth", "margin", "risk"):
        raise ValueError("topic must be one of: growth, margin, risk")


def _pack(hits) -> list[dict]:
    """Source cards with the full passage text, so the calling model can quote it."""
    cards = source_cards(hits)
    for c, (d, _) in zip(cards, hits):
        c["text"] = d.page_content.split("\n", 1)[-1]
        c.pop("snippet", None)
    return cards


@mcp.tool()
def search_filings(query: str, tickers: list[str] | None = None, sectors: list[str] | None = None,
                   doc_types: list[str] | None = None, topic: str | None = None,
                   k: int = 6) -> list[dict]:
    """Semantic search over annual reports, earnings-call transcripts and investor presentations
    of 10 NSE companies. Returns the top-k passages with company, document, page and full text.

    Args:
        query: What to look for, in natural language (e.g. "net interest margin outlook FY27").
        tickers: Restrict to NSE symbols, e.g. ["TCS", "INFY"]. Omit to search all.
        sectors: Restrict to sectors (IT Services, Banking, FMCG, Automobile, Pharma).
        doc_types: Any of annual_report, concall, investor_presentation.
        topic: Only passages tagged growth, margin or risk.
        k: Number of passages (1-12).
    """
    _validate(tickers, doc_types, topic)
    bad = [s for s in (sectors or []) if s not in SECTORS]
    if bad:
        raise ValueError(f"Unknown sector(s) {bad}. Valid: {SECTORS}")
    hits = retrieve(_store(), query, k=max(1, min(k, 12)), tickers=tickers, topic=topic,
                    doc_types=doc_types, sectors=sectors)
    return _pack(hits)


@mcp.tool()
def compare_evidence(query: str, tickers: list[str], k_per_company: int = 3,
                     topic: str | None = None, doc_types: list[str] | None = None) -> dict[str, list[dict]]:
    """Balanced evidence for a cross-company comparison: the top passages *per company*, keyed by
    ticker, so one firm's large annual report can't crowd out the others.

    Args:
        query: The comparison question (e.g. "operating margin trend and drivers").
        tickers: Two or more NSE symbols.
        k_per_company: Passages per company (1-6).
        topic: Optional growth / margin / risk filter.
        doc_types: Optional filter: annual_report, concall, investor_presentation.
    """
    _validate(tickers, doc_types, topic)
    out = {}
    for t in tickers:
        hits = retrieve(_store(), f"{COMPANIES[t]['name']}: {query}", k=max(1, min(k_per_company, 6)),
                        tickers=[t], topic=topic, doc_types=doc_types)
        out[t] = _pack(hits)
    return out


@mcp.tool()
def list_corpus() -> dict:
    """List the covered companies, sectors, document types and (if built) index statistics."""
    info = {
        "companies": {t: {"name": c["name"], "sector": c["sector"]} for t, c in COMPANIES.items()},
        "sectors": SECTORS,
        "doc_types": DOC_TYPE_LABELS,
        "topics": ["growth", "margin", "risk"],
    }
    if INDEX_STATS.exists():
        s = json.loads(INDEX_STATS.read_text())
        info["index"] = {k: s[k] for k in ("documents", "pages", "chunks") if k in s}
    return info


@mcp.resource("filings://companies")
def companies_resource() -> str:
    """The company universe as JSON (ticker → name, sector)."""
    return json.dumps({t: {"name": c["name"], "sector": c["sector"]} for t, c in COMPANIES.items()}, indent=2)


@mcp.prompt()
def analyst_brief(ticker: str) -> str:
    """Reusable prompt: a one-page cited research brief on a company."""
    name = COMPANIES.get(ticker, {}).get("name", ticker)
    return (f"Write a one-page research brief on {name} ({ticker}). Use search_filings for growth, "
            f"margins and risks (topic filters help), then get_snapshot for valuation. Cite every "
            f"filing fact as (document, page).")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--transport", choices=["stdio", "streamable-http"], default="stdio")
    ap.add_argument("--port", type=int, default=8001)
    a = ap.parse_args()
    mcp.settings.port = a.port
    mcp.run(transport=a.transport)


if __name__ == "__main__":
    main()
