# Stock Research Intelligence Platform

A RAG assistant over **55 financial reports from 10 NSE companies across 5 sectors**. Ask
questions in plain English and get answers with numbered citations back to the exact
report and page, compare companies side by side, and explore live financial metrics.

**Stack:** LangGraph · MCP (Model Context Protocol) · FAISS · bge-small embeddings (local, free) · Groq / OpenAI / Gemini / Anthropic LLM · FastAPI · custom web UI · yfinance

| Sector | Companies |
|---|---|
| IT Services | TCS, Infosys |
| Banking | HDFC Bank, ICICI Bank |
| FMCG | Hindustan Unilever, ITC |
| Automobile | Maruti Suzuki, Bajaj Auto |
| Pharma | Sun Pharma, Dr. Reddy's |

**Corpus (55 docs):** per company, Annual Reports FY24/FY25/FY26 + earnings-call transcripts
Q4FY26/Q1FY27 (50), plus a Q1FY27 investor presentation for one company per sector (5).
Edit `config.py` and `data/manifest.csv` to change any of this.

---

## How it works

```
PDFs ──► pypdf ──► clean & drop blank pages ──► 1,200-char chunks (200 overlap)
     ──► tag each chunk growth / margin / risk ──► prefix "[Company | Doc | page]"
     ──► bge-small embeddings ──► FAISS index (data/faiss_index: index.faiss + docs.json)
```

### 1. Q&A and Compare — a LangGraph state graph (`graph.py`)

```
                      ┌──────────────── weak retrieval (max 1×) ───────────────┐
                      ▼                                                         │
START → plan ─┬─► retrieve ─────────┐                                           │
              └─► retrieve_compare ─┴─► grade ─┬─► generate ─► END              │
                                               ├─► no_results ─► END            │
                                               └─► rewrite ─────────────────────┘
```

* **plan** – if you picked no companies, it detects them in the question ("What drove ICICI's
  NIM?" → filters to ICICI Bank; "TCS vs Infosys margins" → switches to comparison).
* **retrieve / retrieve_compare** – metadata-filtered search (company, sector, doc type, topic);
  compare takes *k passages per company* so one big annual report can't drown out the rest.
* **grade → rewrite** – if the best passage is below `RELEVANCE_THRESHOLD` (cosine, default 0.45) the
  LLM rewrites the question into a keyword-rich query and retrieval runs once more (corrective RAG).
* **generate** – strict "cite every claim or say n/a" prompt; answer + source cards + the node trace
  (shown in the UI under *🕸 LangGraph trace*).

### 2. MCP — tools any AI client can use (`mcp_servers/`)

| Server | Tools |
|---|---|
| `filings` | `search_filings`, `compare_evidence`, `list_corpus` · resource `filings://companies` · prompt `analyst_brief` |
| `market` | `get_snapshot`, `get_price_performance`, `get_annual_financials` (Yahoo Finance) |
| `fetch` *(optional, off)* | fetch any web page as markdown — fresh NSE/BSE announcements |
| `reports-files` *(optional, off)* | filesystem access to `data/reports/` |

The **Agent** tab (`agent.py`) is a second LangGraph graph — `agent ⇄ tools` with a `ToolNode`
and a checkpointer for multi-turn memory. It loads the tools from every enabled server in
`mcp_servers.json` (via `langchain-mcp-adapters`), decides which to call, and combines filing evidence
with live market data, e.g. *"Is HDFC Bank cheaper than ICICI on P/B, and what do the filings say about NIM?"*

Add or toggle servers by editing `mcp_servers.json` (`"enabled": true`) — no code changes.

**Use the servers from other clients** (Claude Desktop, Claude Code, Cursor …):

```json
{ "mcpServers": {
    "stock-filings": { "command": "/abs/path/.venv/bin/python", "args": ["-m", "mcp_servers.filings_server"],
                       "cwd": "/abs/path/stock-research-rag" },
    "stock-market":  { "command": "/abs/path/.venv/bin/python", "args": ["-m", "mcp_servers.market_server"],
                       "cwd": "/abs/path/stock-research-rag" } } }
```
or `claude mcp add stock-filings -- /abs/path/.venv/bin/python -m mcp_servers.filings_server`.

**Faster agent runs:** by default each agent run starts the stdio servers (the filings server loads the
embedding model on first search, a few seconds). To keep them warm, run them once over HTTP and point the
agent at them:

```bash
python -m mcp_servers.filings_server --transport streamable-http   # :8001/mcp
python -m mcp_servers.market_server  --transport streamable-http   # :8002/mcp
export MCP_FILINGS_URL=http://127.0.0.1:8001/mcp MCP_MARKET_URL=http://127.0.0.1:8002/mcp
```

* **Markets** pulls P/E, P/B, ROE, margins, growth and debt/equity from Yahoo
  Finance, plus rebased price performance and annual revenue / net-income trends.

## The web UI

`python server.py` serves everything on one port. Styled after the AEGIS prototype (blue `#1F5EFF`, Geist,
rounded cards, blur-rise motion); responsive, with a bottom tab bar on phones.

| Screen | What you get |
|---|---|
| **Ask** | Hero + composer with filter panel (companies by sector, focus, doc types, passages). While it works you watch the **LangGraph nodes light up live** (plan → retrieve → grade → rewrite → generate). Answers render with clickable **[n] citation pills** that open a source drawer (full passage, page, similarity, PDF link). |
| **Compare** | Sector quick-picks, 2–5 company chips, question, per-company passages → table-first comparison with sources. |
| **Agent** | Same chat, but you see each **MCP tool call** (name, arguments, result) stream in, plus which MCP servers connected. Multi-turn; "New chat" resets. |
| **Markets** | Sortable snapshot table, median KPIs, metric bar chart, rebased price lines (hover crosshair, toggle legend), annual revenue/profit. |
| **Library** | Manifest status per document (Indexed / Downloaded / Missing), passages by sector and topic, search + company filter. |

The model picker in the top bar shows which providers have an API key set. API errors (e.g. a missing key)
appear inline with a hint instead of a stack trace.

**Preview without keys or data:** `EMBED_MODEL=hash-test python tests/demo_server.py` runs the real UI on a tiny
sample index with a scripted model and fake market data.

API (also browsable at `/api/docs`): `GET /api/status`, `POST /api/ask|compare|agent` (SSE streams),
`GET /api/metrics/snapshot|prices|financials`, `GET /api/corpus`.

## Files

| File | What it does |
|---|---|
| `config.py` | Companies, aliases, sectors, topic keywords, paths, graph/agent settings |
| `data/manifest.csv` | The 55 documents — fill in the `url` column |
| `scripts/download_reports.py` | Downloads everything in the manifest (handles NSE zips) |
| `ingest.py` | Builds the FAISS index and `data/index_stats.json` |
| `splitter.py`, `store.py`, `embeddings.py` | Recursive splitter, FAISS store (pre-filtered search, JSON metadata), local embedder |
| `retrieval.py`, `prompts.py`, `llm.py` | Filtered retrieval, prompts, provider clients |
| `graph.py` | **LangGraph** Q&A / compare pipeline |
| `rag.py` | `ask()` / `compare()` facade over the graph; also a CLI |
| `agent.py` | **LangGraph + MCP** tool-calling agent; also a CLI |
| `mcp_servers/` | `filings_server.py`, `market_server.py` (FastMCP) |
| `mcp_servers.json`, `mcp_config.py` | Which MCP servers the agent connects to |
| `metrics.py` | yfinance snapshot, price history, annual financials |
| `server.py` | **FastAPI** app: JSON + Server-Sent-Events API and the static UI |
| `web/` | The UI (`index.html`, `styles.css`, `app.js`, self-hosted Geist fonts) — no build step |
| `tests/` | Offline tests (splitter, store, graph, MCP over stdio, agent, API) and `demo_server.py` |

## Setup

```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env        # add your GROQ_API_KEY (free at console.groq.com)
```

## Run

```bash
# 1. get the reports (see next section), then:
python scripts/download_reports.py      # or drop PDFs into data/reports/<TICKER>/ by hand
python ingest.py                        # ~15–40 min on CPU for 55 docs; minutes on a GPU/Colab
python rag.py "What drove TCS's operating margin in FY26?"   # quick CLI check (prints the graph trace)
python agent.py "Compare TCS and Infosys margins and valuation"  # MCP agent from the terminal
python server.py                        # → http://127.0.0.1:8000
```

File naming if you add PDFs manually: `data/reports/<TICKER>/<TICKER>_<doc_type>_<period>.pdf`,
e.g. `data/reports/ITC/ITC_concall_Q1FY27.pdf` — exactly as listed in the manifest.

## Where to get the reports

All of these are free and public. Right-click the PDF link → *Copy link address* → paste
into the `url` column of `data/manifest.csv`.

1. **Screener.in (fastest)** — `https://www.screener.in/company/<SYMBOL>/consolidated/`
   → scroll to **Documents**. One page per company lists Annual Reports (by year) and
   Concalls (Transcript / PPT links). The links point to the official BSE/NSE/company PDFs.
2. **NSE** — `https://www.nseindia.com/companies-listing/corporate-filings-annual-reports`
   → search the symbol. Earnings-call transcripts and investor presentations are under
   *Corporate Filings → Announcements* (filter by subject). Some annual reports download
   as .zip; the downloader unpacks them.
3. **BSE** — `https://www.bseindia.com` → search the company → *Corp Information → Annual
   Reports* and *Corp Announcements* (transcripts are filed within ~5 working days of the call).
4. **Company investor-relations pages** — every company in the list publishes annual
   reports, call transcripts and investor decks under "Investors" on its own website.

Notes: NSE sometimes blocks scripted downloads; if the script reports a failure, open the
link in a browser and save the PDF into the right folder. Use the **consolidated** annual
report where a company publishes both.

## Tests

```bash
pip install pytest
EMBED_MODEL=hash-test python -m pytest tests -q     # offline: no model download, no API keys
```

## Upgrading from the LangChain version

* **Streamlit is gone.** `app.py` was replaced by `server.py` + `web/`; start with `python server.py`.
* **Re-run `python ingest.py`.** The index format changed (`index.faiss` + `docs.json` instead of LangChain's
  pickle); old indexes aren't read.
* Source-card `score` is now cosine similarity (higher = better); it used to be L2 distance (lower = better).
* `langchain-core` messages and the provider packages (`langchain-groq` …) are still installed — LangGraph
  is built on them and uses them to talk to the LLM — but retrieval, splitting, PDF loading, prompts and
  orchestration no longer use LangChain.

## Ideas to extend

* Add a small evaluation set (20–30 questions with known answers from the reports) and
  report retrieval hit-rate and answer accuracy.
* Hybrid retrieval (BM25 + FAISS) as another graph node for exact-number lookups like "gross NPA in Q1FY27".
* Table extraction (e.g. `pdfplumber`) for the financial statements section.
