"""MCP server: live market data and annual financials for the covered companies (Yahoo Finance).

Run standalone:
  python -m mcp_servers.market_server                              # stdio
  python -m mcp_servers.market_server --transport streamable-http  # http://127.0.0.1:8002/mcp
"""
from __future__ import annotations

import argparse

from mcp.server.fastmcp import FastMCP

import metrics
from config import COMPANIES

mcp = FastMCP("stock-market-data", host="127.0.0.1", port=8002)


def _check(tickers: list[str]) -> list[str]:
    tickers = [t.upper() for t in tickers]
    bad = [t for t in tickers if t not in COMPANIES]
    if bad:
        raise ValueError(f"Unknown ticker(s) {bad}. Valid: {list(COMPANIES)}")
    return tickers


_records = metrics.records


@mcp.tool()
def get_snapshot(tickers: list[str]) -> list[dict]:
    """Valuation, profitability and growth snapshot per company: price, market cap (₹ Cr), P/E, P/B,
    ROE %, net/operating margin %, revenue & earnings growth % (YoY), debt/equity. Source: Yahoo Finance
    (may be delayed; fields can be null).

    Args:
        tickers: NSE symbols from the covered universe, e.g. ["TCS", "INFY"].
    """
    return _records(metrics.snapshot(_check(tickers)))


@mcp.tool()
def get_price_performance(tickers: list[str], period: str = "1y") -> list[dict]:
    """Price performance summary per company over a period: start/end close (₹), total return %,
    period high/low and drawdown from high. Source: Yahoo Finance, dividend/split adjusted.

    Args:
        tickers: NSE symbols from the covered universe.
        period: One of 1mo, 3mo, 6mo, 1y, 2y, 5y.
    """
    if period not in {"1mo", "3mo", "6mo", "1y", "2y", "5y"}:
        raise ValueError("period must be one of 1mo, 3mo, 6mo, 1y, 2y, 5y")
    tickers = _check(tickers)
    px = metrics.price_history(tickers, period, normalise=False)
    out = []
    for t in tickers:
        if px.empty or t not in px or px[t].dropna().empty:
            out.append({"ticker": t, "error": "no price data"})
            continue
        s = px[t].dropna()
        out.append({
            "ticker": t, "period": period,
            "start_date": str(s.index[0].date()), "end_date": str(s.index[-1].date()),
            "start_close": round(float(s.iloc[0]), 2), "end_close": round(float(s.iloc[-1]), 2),
            "total_return_pct": round((s.iloc[-1] / s.iloc[0] - 1) * 100, 2),
            "high": round(float(s.max()), 2), "low": round(float(s.min()), 2),
            "drawdown_from_high_pct": round((s.iloc[-1] / s.max() - 1) * 100, 2),
        })
    return out


@mcp.tool()
def get_annual_financials(ticker: str) -> list[dict]:
    """Revenue, net income (₹ crore) and net margin % by fiscal year for one company (Yahoo Finance
    income statement; usually the last 3-4 years).

    Args:
        ticker: One NSE symbol from the covered universe.
    """
    df = metrics.annual_financials(_check([ticker])[0])
    return [] if df.empty else _records(df.reset_index(names="year"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--transport", choices=["stdio", "streamable-http"], default="stdio")
    ap.add_argument("--port", type=int, default=8002)
    a = ap.parse_args()
    mcp.settings.port = a.port
    mcp.run(transport=a.transport)


if __name__ == "__main__":
    main()
