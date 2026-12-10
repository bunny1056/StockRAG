"""Loads mcp_servers.json → connection dicts for langchain-mcp-adapters' MultiServerMCPClient."""
from __future__ import annotations

import json
import os
import sys

from config import MCP_CONFIG, REPORTS_DIR, ROOT


def load_connections(only: list[str] | None = None) -> dict[str, dict]:
    """Return {name: connection}. Env var MCP_<NAME>_URL (e.g. MCP_FILINGS_URL) switches that server
    to streamable-http, which avoids re-loading the embedding model on every agent run."""
    cfg = json.loads(MCP_CONFIG.read_text(encoding="utf-8"))["servers"]
    subs = {"{python}": sys.executable, "{reports_dir}": str(REPORTS_DIR), "{root}": str(ROOT)}
    out = {}
    for name, s in cfg.items():
        if only is not None and name not in only:
            continue
        env_url = os.getenv(f"MCP_{name.upper().replace('-', '_')}_URL")
        url = env_url or s.get("url")
        if only is None and not (s.get("enabled", True) or env_url):
            continue
        if url:
            out[name] = {"transport": "streamable_http", "url": url}
            continue
        sub = lambda x: subs.get(x, x)  # noqa: E731
        out[name] = {
            "transport": "stdio",
            "command": sub(s["command"]),
            "args": [sub(a) for a in s.get("args", [])],
            "cwd": str(ROOT),
            "env": {**os.environ, **s.get("env", {})},
        }
    return out
