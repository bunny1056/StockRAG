"""Central configuration: companies, sectors, paths and model settings."""
from pathlib import Path
import os

from dotenv import load_dotenv

load_dotenv()

ROOT = Path(__file__).resolve().parent
DATA_DIR = Path(os.getenv("DATA_DIR", ROOT / "data"))   # override for tests / other locations
REPORTS_DIR = DATA_DIR / "reports"          # data/reports/<TICKER>/<file>.pdf
INDEX_DIR = DATA_DIR / "faiss_index"
MANIFEST = DATA_DIR / "manifest.csv"
INDEX_STATS = DATA_DIR / "index_stats.json"

# Embeddings run locally (free, no API key). bge-small is fast on CPU and strong on retrieval.
EMBED_MODEL = os.getenv("EMBED_MODEL", "BAAI/bge-small-en-v1.5")
CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", 1200))
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", 200))

# LLM provider: groq (free tier) | openai | gemini
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "groq")

# 10 NSE firms across 5 sectors. Key = NSE symbol (also the folder name under data/reports).
COMPANIES = {
    "TCS":        {"name": "Tata Consultancy Services",     "sector": "IT Services"},
    "INFY":       {"name": "Infosys",                       "sector": "IT Services"},
    "HDFCBANK":   {"name": "HDFC Bank",                     "sector": "Banking"},
    "ICICIBANK":  {"name": "ICICI Bank",                    "sector": "Banking"},
    "HINDUNILVR": {"name": "Hindustan Unilever",            "sector": "FMCG"},
    "ITC":        {"name": "ITC",                           "sector": "FMCG"},
    "MARUTI":     {"name": "Maruti Suzuki India",           "sector": "Automobile"},
    "BAJAJ-AUTO": {"name": "Bajaj Auto",                    "sector": "Automobile"},
    "SUNPHARMA":  {"name": "Sun Pharmaceutical Industries", "sector": "Pharma"},
    "DRREDDY":    {"name": "Dr. Reddy's Laboratories",      "sector": "Pharma"},
}

for _sym, _c in COMPANIES.items():
    _c["yf"] = f"{_sym}.NS"   # Yahoo Finance ticker for the metrics dashboard

SECTORS = sorted({c["sector"] for c in COMPANIES.values()})

DOC_TYPE_LABELS = {
    "annual_report": "Annual Report",
    "concall": "Earnings Call Transcript",
    "investor_presentation": "Investor Presentation",
}

# Topic tags used for "growth / margin / risk" filtered retrieval.
TOPIC_KEYWORDS = {
    "growth": [
        "growth", "grew", "yoy", "y-o-y", "increase", "expansion", "order book",
        "deal wins", "tcv", "volume", "market share", "new launches", "capex",
        "guidance", "outlook", "pipeline", "loan book", "advances grew", "cagr",
    ],
    "margin": [
        "margin", "ebitda", "ebit", "operating profit", "gross profit", "pat",
        "profitability", "nim", "net interest margin", "cost of", "cost-to-income",
        "pricing", "realisation", "realization", "utilisation", "utilization",
        "raw material", "input cost", "operating leverage", "return on equity", "roe",
    ],
    "risk": [
        "risk", "uncertain", "headwind", "volatility", "slowdown", "regulatory",
        "litigation", "contingent liabilit", "usfda", "warning letter", "inflation",
        "currency", "forex", "attrition", "npa", "gross npa", "slippage", "provision",
        "credit cost", "geopolit", "tariff", "cyber", "concentration", "default",
    ],
}

# Names people actually type → ticker. Used by the LangGraph `plan` node to auto-detect
# which companies a question is about when the user hasn't picked any filter.
ALIASES = {
    "TCS": ["tcs", "tata consultancy"],
    "INFY": ["infosys", "infy"],
    "HDFCBANK": ["hdfc bank", "hdfcbank", "hdfc"],
    "ICICIBANK": ["icici bank", "icicibank", "icici"],
    "HINDUNILVR": ["hindustan unilever", "hul", "hindunilvr"],
    "ITC": ["itc"],
    "MARUTI": ["maruti"],
    "BAJAJ-AUTO": ["bajaj auto", "bajaj-auto"],
    "SUNPHARMA": ["sun pharma", "sunpharma"],
    "DRREDDY": ["dr. reddy", "dr reddy", "dr.reddy", "drreddy"],
}

# ----------------------------------------------------------------------------- LangGraph RAG
# If the best retrieved passage scores below this cosine similarity, the graph rewrites the
# query once and retrieves again (corrective RAG). 0 disables the rewrite loop.
RELEVANCE_THRESHOLD = float(os.getenv("RELEVANCE_THRESHOLD", 0.45))
MAX_REWRITES = int(os.getenv("MAX_REWRITES", 1))

# ----------------------------------------------------------------------------- MCP
# Which MCP servers the agent connects to is defined in mcp_servers.json (see mcp_config.py).
MCP_CONFIG = ROOT / "mcp_servers.json"
AGENT_MAX_STEPS = int(os.getenv("AGENT_MAX_STEPS", 12))
