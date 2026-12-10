"""Run the real UI against sample data — no API keys, no model download, no network.

    EMBED_MODEL=hash-test python tests/demo_server.py [--port 8000]

Uses a tiny synthetic index, a scripted chat model and stubbed Yahoo data, so you can click through every
screen. (Answers are canned; use `python server.py` for the real thing.)
"""
import asyncio
import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "tests"))
os.environ["EMBED_MODEL"] = "hash-test"
os.environ.setdefault("DATA_DIR", tempfile.mkdtemp())
os.environ.setdefault("GROQ_API_KEY", "demo")

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from langchain_core.messages import AIMessage, ToolMessage  # noqa: E402

import config  # noqa: E402
import metrics  # noqa: E402


class DemoLLM:
    """Scripted stand-in for a chat model (QA, compare, rewrite and tool-calling agent)."""
    delay = 0.35

    def invoke(self, msgs):
        time.sleep(self.delay)
        sys_t, hum = msgs[0].content, msgs[-1].content
        if "rewrite questions" in sys_t:
            return AIMessage(content="operating margin EBITDA utilisation pricing")
        if "cross-company comparison" in sys_t:
            return AIMessage(content=(
                "| Company | Operating margin | Key driver |\n|---|---|---|\n"
                "| TCS | 24.5% in FY26 [1] | Utilisation and pricing [1] |\n| Infosys | 21.0% in FY26 [2] | Cost optimisation levers [2] |\n\n"
                "- **TCS** reports the higher margin, helped by utilisation [1].\n- **Infosys** maintained margin guidance [2].\n\n"
                "TCS looks stronger on margins [1][2]."))
        return AIMessage(content=(
            "**Operating margin was 24.5% in FY26** [1], driven by utilisation and pricing [1].\n\n"
            "- Order book and deal wins stayed strong [2].\n- Cost optimisation helped peers hold guidance [3].\n\n"
            "_Demo answer generated from the sample index._"))

    async def ainvoke(self, msgs):
        await asyncio.sleep(self.delay)
        if not any(isinstance(m, ToolMessage) for m in msgs):
            return AIMessage(content="", tool_calls=[{"name": "search_filings", "id": "demo1",
                             "args": {"query": "operating margin drivers", "tickers": ["TCS"], "k": 3}}])
        return AIMessage(content="**TCS** reported a 24.5% operating margin in FY26 (TCS, Annual Report FY26, p.1), "
                                 "driven by utilisation and pricing. Market data tools were not needed for this one.")

    def bind_tools(self, tools, **kw):
        return self


def sample_metrics():
    tick = list(config.COMPANIES)
    rng = np.random.default_rng(7)
    metrics.snapshot = lambda ts: pd.DataFrame([{
        "Ticker": t, "Company": config.COMPANIES[t]["name"], "Sector": config.COMPANIES[t]["sector"],
        "Price (₹)": round(float(rng.uniform(300, 4200)), 1), "Market Cap (₹ Cr)": float(rng.integers(60000, 1400000)),
        "P/E (TTM)": round(float(rng.uniform(12, 38)), 2), "P/B": round(float(rng.uniform(1.5, 14)), 2),
        "ROE": round(float(rng.uniform(8, 48)), 2), "Net Margin": round(float(rng.uniform(8, 24)), 2),
        "Operating Margin": round(float(rng.uniform(12, 32)), 2), "Revenue Growth (YoY)": round(float(rng.uniform(-4, 18)), 2),
        "Earnings Growth (YoY)": round(float(rng.uniform(-9, 25)), 2), "Debt/Equity": round(float(rng.uniform(0, 1.2)), 2)} for t in ts])

    def prices(ts, period="1y", normalise=True):
        n = {"6mo": 126, "1y": 250, "2y": 500, "5y": 1250}[period]
        idx = pd.bdate_range(end=pd.Timestamp.today().normalize(), periods=n)
        return pd.DataFrame({t: 100 * np.exp(np.cumsum(rng.normal(.0004, .012, n))) for t in ts}, index=idx)
    metrics.price_history = prices
    metrics.annual_financials = lambda t: pd.DataFrame({
        "Revenue (₹ Cr)": [184000.0, 208000, 240000, 255000], "Net Income (₹ Cr)": [38000.0, 42000, 46000, 49500],
        "Net Margin (%)": [20.7, 20.2, 19.2, 19.4]}, index=["FY23", "FY24", "FY25", "FY26"])


def setup():
    import test_all as t
    t.build_test_index()
    import shutil
    shutil.copy(ROOT / "data" / "manifest.csv", config.MANIFEST)   # DATA_DIR is a temp dir here
    Path(config.INDEX_STATS).write_text(json.dumps({
        "documents": 6, "pages": 6, "chunks": 6, "companies": {x[0]: 1 for x in t.DOCS},
        "sectors": {"IT Services": 4, "Pharma": 1, "Banking": 1}, "topics": {"growth": 3, "margin": 4, "risk": 2},
        "pages_per_document": {f"{x[0]}_{x[2]}_FY26.pdf": 1 for x in t.DOCS}}))
    sample_metrics()
    import server
    server.get_llm_cached = lambda provider: DemoLLM()
    return server


if __name__ == "__main__":
    import uvicorn
    port = int(sys.argv[sys.argv.index("--port") + 1]) if "--port" in sys.argv else 8000
    uvicorn.run(setup().app, host="127.0.0.1", port=port, log_level="warning")
