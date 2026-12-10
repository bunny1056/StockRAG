"""Market + fundamental metrics from Yahoo Finance (NSE tickers end in .NS)."""
from __future__ import annotations

import math

import pandas as pd
import yfinance as yf

from config import COMPANIES

# yfinance field → (display name, kind). kind: pct = ratio shown as %, x = multiple, cr = ₹ crore
FIELDS = {
    "marketCap":        ("Market Cap (₹ Cr)", "cr"),
    "trailingPE":       ("P/E (TTM)", "x"),
    "priceToBook":      ("P/B", "x"),
    "returnOnEquity":   ("ROE", "pct"),
    "profitMargins":    ("Net Margin", "pct"),
    "operatingMargins": ("Operating Margin", "pct"),
    "revenueGrowth":    ("Revenue Growth (YoY)", "pct"),
    "earningsGrowth":   ("Earnings Growth (YoY)", "pct"),
    "debtToEquity":     ("Debt/Equity", "x"),
}


def snapshot(tickers: list[str]) -> pd.DataFrame:
    """One row per company with valuation, profitability and growth metrics."""
    rows = []
    for t in tickers:
        c = COMPANIES[t]
        row = {"Ticker": t, "Company": c["name"], "Sector": c["sector"]}
        try:
            info = yf.Ticker(c["yf"]).info or {}
        except Exception:
            info = {}
        row["Price (₹)"] = info.get("currentPrice") or info.get("regularMarketPrice")
        for key, (label, kind) in FIELDS.items():
            v = info.get(key)
            if v is None:
                row[label] = None
            elif kind == "pct":
                row[label] = round(v * 100, 2)
            elif kind == "cr":
                row[label] = round(v / 1e7, 0)
            else:
                row[label] = round(v / 100, 2) if key == "debtToEquity" else round(v, 2)
        rows.append(row)
    return pd.DataFrame(rows)


def price_history(tickers: list[str], period: str = "1y", normalise: bool = True) -> pd.DataFrame:
    """Daily close prices; normalised to 100 at the start so firms are comparable."""
    yf_tickers = [COMPANIES[t]["yf"] for t in tickers]
    data = yf.download(yf_tickers, period=period, auto_adjust=True, progress=False)
    if data.empty:
        return pd.DataFrame()
    close = data["Close"]
    if isinstance(close, pd.Series):
        close = close.to_frame(yf_tickers[0])
    close = close.rename(columns={COMPANIES[t]["yf"]: t for t in tickers}).dropna(how="all")
    if normalise:
        close = close / close.bfill().iloc[0] * 100
    return close


def annual_financials(ticker: str) -> pd.DataFrame:
    """Revenue, net income and net margin by fiscal year (₹ crore)."""
    try:
        inc = yf.Ticker(COMPANIES[ticker]["yf"]).income_stmt
    except Exception:
        return pd.DataFrame()
    if inc is None or inc.empty:
        return pd.DataFrame()

    def pick(*names):
        for n in names:
            if n in inc.index:
                return inc.loc[n]
        return None

    rev = pick("Total Revenue", "Operating Revenue")
    ni = pick("Net Income", "Net Income Common Stockholders")
    if rev is None or ni is None:
        return pd.DataFrame()
    df = pd.DataFrame({"Revenue (₹ Cr)": rev / 1e7, "Net Income (₹ Cr)": ni / 1e7})
    df["Net Margin (%)"] = df["Net Income (₹ Cr)"] / df["Revenue (₹ Cr)"] * 100
    df.index = [f"FY{str(pd.Timestamp(d).year)[2:]}" for d in df.index]
    return df.dropna().iloc[::-1].round(1)


def _clean(v):
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return None
    return v.item() if hasattr(v, "item") else v


def records(df: pd.DataFrame) -> list[dict]:
    """DataFrame → JSON-safe list of dicts (NaN/inf → None, numpy scalars → python)."""
    return [{k: _clean(v) for k, v in row.items()} for row in df.to_dict("records")]
