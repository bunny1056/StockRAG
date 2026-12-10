"""API tests (offline): status, SSE streams for ask/compare/agent, validation, metrics, corpus."""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "tests"))
os.environ["EMBED_MODEL"] = "hash-test"

import demo_server  # noqa: E402  (sets DATA_DIR, stubs LLM + Yahoo)
from fastapi.testclient import TestClient  # noqa: E402

server = demo_server.setup()
DemoLLM = demo_server.DemoLLM
DemoLLM.delay = 0
client = TestClient(server.app)


def sse(resp):
    events, ev = [], None
    for line in resp.iter_lines():
        if line.startswith("event: "):
            ev = line[7:]
        elif line.startswith("data: "):
            events.append((ev, json.loads(line[6:])))
    return events


def post(url, body):
    with client.stream("POST", url, json=body) as r:
        assert r.status_code == 200, r.read()
        return sse(r)


def test_status_and_static():
    s = client.get("/api/status").json()
    assert s["index_ready"] and len(s["companies"]) == 10 and s["stats"]["chunks"] == 6
    assert {m["name"] for m in s["mcp_servers"]} == {"filings", "market"}
    assert {p["id"] for p in s["providers"]} == {"groq", "openai", "gemini", "anthropic"}
    page = client.get("/")
    assert page.status_code == 200 and "equity" in page.text
    assert client.get("/app.js").status_code == 200 and client.get("/styles.css").status_code == 200
    assert client.get("/fonts/geist-latin.woff2").status_code == 200


def test_ask_streams_steps_then_answer():
    ev = post("/api/ask", {"question": "What is TCS operating margin?", "k": 3})
    kinds = [e for e, _ in ev]
    assert kinds[-1] == "answer" and kinds.count("step") >= 4 and "error" not in kinds
    steps = [d["text"] for e, d in ev if e == "step"]
    assert steps[0].startswith("plan: detected TCS") and steps[-1].startswith("generate")
    ans = ev[-1][1]
    assert "24.5%" in ans["text"] and ans["sources"] and {s["ticker"] for s in ans["sources"]} == {"TCS"}
    assert ans["total_ms"] >= 0 and ans["mode"] == "qa"


def test_compare_stream():
    ev = post("/api/compare", {"question": "margins", "tickers": ["TCS", "INFY"], "k_per_company": 1})
    ans = ev[-1][1]
    assert ev[-1][0] == "answer" and ans["mode"] == "compare" and "| Company |" in ans["text"]
    assert {s["ticker"] for s in ans["sources"]} == {"TCS", "INFY"}


def test_validation():
    assert client.post("/api/ask", json={"question": ""}).status_code == 422
    assert client.post("/api/ask", json={"question": "x", "tickers": ["NOPE"]}).status_code == 422
    assert client.post("/api/ask", json={"question": "x", "topic": "vibes"}).status_code == 422
    assert client.post("/api/ask", json={"question": "x", "k": 99}).status_code == 422
    assert client.post("/api/compare", json={"question": "x", "tickers": ["TCS"]}).status_code == 422
    assert client.post("/api/agent", json={"question": "x", "thread_id": "../etc"}).status_code == 422
    assert client.get("/api/metrics/snapshot?tickers=NOPE").status_code == 400


def test_llm_failure_surfaces_as_error_event():
    class Boom(DemoLLM):
        def invoke(self, msgs):
            raise RuntimeError("GROQ_API_KEY missing")
    old = server.get_llm_cached
    server.get_llm_cached = lambda p: Boom()
    try:
        ev = post("/api/ask", {"question": "TCS margin"})
    finally:
        server.get_llm_cached = old
    assert ev[-1][0] == "error" and "GROQ_API_KEY" in ev[-1][1]["message"]


def test_agent_stream_with_real_mcp_servers():
    ev = post("/api/agent", {"question": "TCS margin drivers?", "thread_id": "t-api"})
    kinds = [e for e, _ in ev]
    assert kinds[0] == "connected" and "tool_call" in kinds and "tool_result" in kinds and kinds[-1] == "answer"
    assert set(ev[0][1]["servers"]) == {"filings", "market"}
    call = next(d for e, d in ev if e == "tool_call")
    res = next(d for e, d in ev if e == "tool_result")
    assert call["tool"] == "search_filings" and call["id"] == res["id"] and "TCS" in res["preview"]
    assert "24.5%" in ev[-1][1]["text"]


def test_metrics_and_corpus():
    demo_server.sample_metrics()      # other test modules may have stubbed metrics
    server._TTL.clear()
    snap = client.get("/api/metrics/snapshot?tickers=TCS,INFY").json()
    assert [r["Ticker"] for r in snap] == ["TCS", "INFY"] and snap[0]["ROE"] is not None
    px = client.get("/api/metrics/prices?tickers=TCS,INFY&period=1y").json()
    assert len(px["dates"]) <= 260 and set(px["series"]) == {"TCS", "INFY"}
    assert client.get("/api/metrics/prices?tickers=TCS&period=10y").status_code == 422
    fin = client.get("/api/metrics/financials?ticker=TCS").json()
    assert fin[0]["year"] == "FY23" and len(fin) == 4
    c = client.get("/api/corpus").json()
    assert len(c["documents"]) == 55 and c["stats"]["chunks"] == 6
