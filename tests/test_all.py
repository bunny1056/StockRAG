"""Offline tests: no network, no model download, no API keys.
Run:  EMBED_MODEL=hash-test python -m pytest tests -q     (or: python tests/test_all.py)
"""
import asyncio
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["EMBED_MODEL"] = "hash-test"
_TMP = tempfile.mkdtemp()
os.environ["DATA_DIR"] = _TMP            # inherited by the MCP server subprocesses

import config  # noqa: E402
from embeddings import get_embeddings  # noqa: E402
from splitter import split_text  # noqa: E402
from store import Document, VectorStore  # noqa: E402

DOCS = [
    ("TCS", "IT Services", "annual_report", "TCS operating margin was 24.5% in FY26 driven by utilisation and pricing. EBITDA margin expanded."),
    ("TCS", "IT Services", "concall", "TCS deal wins TCV were strong, order book growth continued with BFSI demand outlook improving."),
    ("INFY", "IT Services", "annual_report", "Infosys operating margin of 21.0% in FY26; margin guidance maintained. Attrition declined."),
    ("INFY", "IT Services", "concall", "Infosys large deal TCV and growth guidance for FY27, cost optimisation and margin levers."),
    ("SUNPHARMA", "Pharma", "annual_report", "Sun Pharma disclosed USFDA warning letter risk at Halol plant; regulatory risk and litigation."),
    ("ICICIBANK", "Banking", "concall", "ICICI Bank net interest margin was 4.3%; gross NPA fell, credit cost low, loan book growth 15%."),
]


def make_docs():
    out = []
    for i, (t, sec, dt, text) in enumerate(DOCS):
        name = config.COMPANIES[t]["name"]
        md = {"ticker": t, "company": name, "sector": sec, "doc_type": dt, "period": "FY26",
              "doc_label": f"{config.DOC_TYPE_LABELS[dt]} FY26", "source_file": f"{t}_{dt}_FY26.pdf",
              "page": i + 1, "url": "", "topics": "margin", "topic_margin": "margin" in text.lower(),
              "topic_risk": "risk" in text.lower(), "topic_growth": "growth" in text.lower()}
        out.append(Document(f"[{name} ({t}) | {md['doc_label']} | p.{i+1}]\n{text}", md))
    return out


def build_test_index():
    store = VectorStore.build(make_docs(), get_embeddings())
    store.save(config.INDEX_DIR)
    return store


# ------------------------------------------------------------------ fakes
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel  # noqa: E402
from langchain_core.messages import AIMessage  # noqa: E402


class FakeLLM(GenericFakeChatModel):
    """Scripted chat model that also supports bind_tools (returns itself)."""
    calls: list = []

    def bind_tools(self, tools, **kw):
        return self

    @classmethod
    def scripted(cls, *replies):
        return cls(messages=iter(replies))


class EchoLLM:
    """Records prompts; answers with a fixed string."""
    def __init__(self, reply="ANSWER [1]"):
        self.reply, self.seen = reply, []

    def invoke(self, msgs):
        self.seen.append([m.content for m in msgs])
        return AIMessage(content=self.reply)


# ------------------------------------------------------------------ tests
def test_splitter():
    text = "\n\n".join(f"Paragraph {i}. " + "word " * 80 for i in range(12))
    chunks = split_text(text, 500, 100)
    assert len(chunks) > 3 and all(len(c) <= 500 for c in chunks)
    assert "Paragraph 0" in chunks[0] and "Paragraph 11" in chunks[-1]
    # overlap: consecutive chunks share some text
    assert any(a[-40:].strip()[:15] in b for a, b in zip(chunks, chunks[1:]))
    assert split_text("short", 500, 100) == ["short"] and split_text("   ", 500, 100) == []
    assert all(len(c) <= 50 for c in split_text("x" * 400, 50, 10))     # no separators at all


def test_store_filter_and_roundtrip():
    store = build_test_index()
    hits = store.search("operating margin", k=3)
    assert len(hits) == 3 and hits[0][1] >= hits[1][1]
    only_infy = store.search("operating margin", k=5, where=lambda m: m["ticker"] == "INFY")
    assert len(only_infy) == 2 and all(d.metadata["ticker"] == "INFY" for d, _ in only_infy)
    assert store.search("x", k=3, where=lambda m: False) == []
    loaded = VectorStore.load(config.INDEX_DIR, get_embeddings())
    assert loaded.ntotal == len(DOCS)
    assert loaded.search("USFDA warning letter", k=1)[0][0].metadata["ticker"] == "SUNPHARMA"


def test_graph_qa_autodetect_and_filter():
    from rag import ask
    store, llm = build_test_index(), EchoLLM()
    a = ask(store, llm, "What is Infosys operating margin guidance?")
    assert a.text == "ANSWER [1]" and a.mode == "qa"
    assert {s["ticker"] for s in a.sources} == {"INFY"}
    assert any(t.startswith("plan: detected INFY") for t in a.trace)
    assert a.sources[0]["n"] == 1 and "Context excerpts" in llm.seen[-1][1]


def test_graph_auto_compare_and_explicit_compare():
    from rag import ask, compare
    store, llm = build_test_index(), EchoLLM()
    a = ask(store, llm, "Compare TCS and Infosys on margins")
    assert a.mode == "compare" and {s["ticker"] for s in a.sources} == {"TCS", "INFY"}
    assert "markdown table" in llm.seen[-1][0]
    b = compare(store, llm, "growth outlook", ["TCS", "SUNPHARMA"], k_per_company=1)
    assert [s["ticker"] for s in b.sources] == ["TCS", "SUNPHARMA"]
    # user-selected tickers beat auto-detection
    c = ask(store, llm, "Compare TCS and Infosys", tickers=["ITC"])
    assert c.mode == "qa" and c.sources == []


def test_graph_rewrites_weak_retrieval_once():
    import graph as g
    from rag import ask
    store = build_test_index()
    old = g.RELEVANCE_THRESHOLD
    g.RELEVANCE_THRESHOLD = 0.99            # force "weak"
    try:
        llm = EchoLLM(reply="net interest margin gross NPA")
        a = ask(store, llm, "how is the bank doing?")
    finally:
        g.RELEVANCE_THRESHOLD = old
    kinds = [t.split(":")[0] for t in a.trace]
    assert kinds.count("rewrite") == 1 and kinds.count("retrieve") == 2   # exactly one retry, then generate
    assert kinds[-1] == "generate"


def test_graph_no_results():
    from rag import ask
    a = ask(build_test_index(), EchoLLM(), "anything", tickers=["TCS"], doc_types=["investor_presentation"])
    assert a.sources == [] and "No matching passages" in a.text and a.trace[-1].startswith("no_results")


def test_mcp_servers_over_stdio():
    from langchain_mcp_adapters.client import MultiServerMCPClient
    from mcp_config import load_connections
    build_test_index()
    conns = load_connections()
    assert set(conns) == {"filings", "market"}          # fetch / reports-files are opt-in

    async def go():
        client = MultiServerMCPClient(conns)
        tools = {t.name: t for t in await client.get_tools()}
        assert {"search_filings", "compare_evidence", "list_corpus",
                "get_snapshot", "get_price_performance", "get_annual_financials"} <= set(tools)
        r = await tools["search_filings"].ainvoke({"query": "USFDA warning letter", "k": 2})
        txt = str(r)
        assert "SUNPHARMA" in txt and "Halol" in txt
        r = await tools["compare_evidence"].ainvoke({"query": "margin", "tickers": ["TCS", "INFY"], "k_per_company": 1})
        assert "TCS" in str(r) and "INFY" in str(r)
        r = await tools["list_corpus"].ainvoke({})
        assert "IT Services" in str(r)
        # validation errors come back as tool errors the agent can read and recover from
        try:
            r = await tools["search_filings"].ainvoke({"query": "x", "tickers": ["NOPE"]})
            raise AssertionError(f"expected a tool error, got {r!r}")
        except Exception as e:
            assert "Unknown ticker" in str(e), e
    asyncio.run(go())


def test_market_server_tools_with_stubbed_yahoo():
    import numpy as np
    import pandas as pd
    import metrics
    from mcp_servers import market_server as ms
    saved = (metrics.snapshot, metrics.price_history, metrics.annual_financials)
    metrics.snapshot = lambda t: pd.DataFrame([{"Ticker": x, "P/E (TTM)": np.nan, "ROE": np.float64(18.5)} for x in t])
    idx = pd.date_range("2026-01-01", periods=5)
    metrics.price_history = lambda t, period, normalise=True: pd.DataFrame({"TCS": [100, 110, 120, 90, 105.0]}, index=idx)
    metrics.annual_financials = lambda t: pd.DataFrame({"Revenue (₹ Cr)": [10.0]}, index=["FY26"])
    try:
        snap = ms.get_snapshot(["tcs"])
        assert snap == [{"Ticker": "TCS", "P/E (TTM)": None, "ROE": 18.5}]       # NaN → null, numpy → python
        perf = ms.get_price_performance(["TCS"], "1y")[0]
        assert perf["total_return_pct"] == 5.0 and perf["drawdown_from_high_pct"] == -12.5 and perf["high"] == 120.0
        assert ms.get_annual_financials("TCS")[0]["year"] == "FY26"
        for bad in (lambda: ms.get_snapshot(["NOPE"]), lambda: ms.get_price_performance(["TCS"], "10y")):
            try:
                bad(); raise AssertionError("should raise")
            except ValueError:
                pass
    finally:
        metrics.snapshot, metrics.price_history, metrics.annual_financials = saved


def test_agent_end_to_end_with_mcp_tools():
    from agent import run_agent
    build_test_index()
    llm = FakeLLM.scripted(
        AIMessage(content="", tool_calls=[{"name": "search_filings", "id": "c1",
                  "args": {"query": "Sun Pharma USFDA risk", "tickers": ["SUNPHARMA"], "k": 2}}]),
        AIMessage(content="Sun Pharma flags USFDA warning-letter risk (Sun Pharma, Annual Report FY26, p.5)."),
        AIMessage(content="Follow-up answer."),
    )
    r = asyncio.run(run_agent("What USFDA risks does Sun Pharma flag?", llm, thread_id="t1", servers=["filings"]))
    assert r.servers == ["filings"] and not r.warnings
    assert [s["tool"] for s in r.steps] == ["search_filings"] and "Halol" in r.steps[0]["result"]
    assert "USFDA" in r.text
    # memory: second turn on the same thread sees the history, and reports only its own steps
    r2 = asyncio.run(run_agent("And anything else?", llm, thread_id="t1", servers=["filings"]))
    assert r2.text == "Follow-up answer." and r2.steps == []


def test_agent_survives_missing_server():
    from agent import run_agent
    conns = {"ghost": {"transport": "stdio", "command": "definitely-not-a-binary", "args": []}}
    r = asyncio.run(run_agent("hi", FakeLLM.scripted(AIMessage(content="x")), connections=conns))
    assert r.warnings and "ghost" in r.warnings[0] and "No MCP tools" in r.text


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok ", name)
