"""LangGraph tool-calling agent whose tools are served over MCP.

    START → agent ──(tool calls?)──► tools ──► agent …  → END
              │                       (ToolNode runs MCP tools)
              └─ no tool calls → END

* Tools come from the MCP servers listed in mcp_servers.json (filings, market, + optional fetch / filesystem).
* One MCP session per server is kept open for the whole run, so a stdio server is started once, not per call.
* A LangGraph checkpointer (thread_id) gives multi-turn memory.

CLI:  python agent.py "Compare TCS and Infosys margins and tell me which trades cheaper"
"""
from __future__ import annotations

import asyncio
import inspect
import sys
from contextlib import AsyncExitStack
from dataclasses import dataclass, field

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_mcp_adapters.tools import load_mcp_tools
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.errors import GraphRecursionError
from langgraph.graph import START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from config import AGENT_MAX_STEPS
from llm import get_llm, text_of
from mcp_config import load_connections
from prompts import AGENT_SYSTEM, system_message

_MEMORY = InMemorySaver()          # process-wide: same thread_id → conversation continues


@dataclass
class AgentResult:
    text: str
    steps: list[dict] = field(default_factory=list)      # [{tool, args, result}]
    servers: list[str] = field(default_factory=list)     # MCP servers that connected
    warnings: list[str] = field(default_factory=list)    # servers that failed to start


def build_agent(llm, tools, checkpointer=None):
    model = llm.bind_tools(tools)

    async def agent(state: MessagesState) -> dict:
        reply = await model.ainvoke([system_message(AGENT_SYSTEM), *state["messages"]])
        return {"messages": [reply]}

    g = StateGraph(MessagesState)
    g.add_node("agent", agent)
    g.add_node("tools", ToolNode(tools, handle_tool_errors=True))
    g.add_edge(START, "agent")
    g.add_conditional_edges("agent", tools_condition)      # → "tools" or END
    g.add_edge("tools", "agent")
    return g.compile(checkpointer=checkpointer)


async def open_tools(stack: AsyncExitStack, connections: dict) -> tuple[list, list[str], list[str]]:
    client = MultiServerMCPClient(connections)
    tools, ok, warnings = [], [], []
    for name in connections:
        try:
            session = await stack.enter_async_context(client.session(name))
            tools += await load_mcp_tools(session)
            ok.append(name)
        except Exception as e:
            warnings.append(f"MCP server '{name}' unavailable: {type(e).__name__}: {e}")
    return tools, ok, warnings


def _steps(messages) -> list[dict]:
    calls, out = {}, []
    for m in messages:
        if isinstance(m, AIMessage):
            for c in m.tool_calls:
                calls[c["id"]] = {"tool": c["name"], "args": c["args"], "result": ""}
                out.append(calls[c["id"]])
        elif isinstance(m, ToolMessage) and m.tool_call_id in calls:
            calls[m.tool_call_id]["result"] = text_of(m)
    return out


async def _emit(on_event, event: dict) -> None:
    if on_event:
        r = on_event(event)
        if inspect.isawaitable(r):
            await r


async def run_agent(question: str, llm=None, thread_id: str = "default", servers: list[str] | None = None,
                    connections: dict | None = None, on_event=None) -> AgentResult:
    """Run one agent turn. `on_event(dict)` (sync or async) receives live progress:
    {type: connected|tool_call|tool_result, ...} as the graph advances."""
    llm = llm or get_llm()
    connections = connections if connections is not None else load_connections(servers)
    async with AsyncExitStack() as stack:
        tools, ok, warnings = await open_tools(stack, connections)
        await _emit(on_event, {"type": "connected", "servers": ok, "warnings": warnings})
        if not tools:
            return AgentResult("No MCP tools could be loaded.\n" + "\n".join(warnings), [], ok, warnings)
        graph = build_agent(llm, tools, _MEMORY)
        cfg = {"configurable": {"thread_id": thread_id}, "recursion_limit": AGENT_MAX_STEPS * 2 + 1}
        names = {}                                   # tool_call_id → tool name
        try:
            async for chunk in graph.astream({"messages": [HumanMessage(content=question)]}, cfg,
                                             stream_mode="updates"):
                for node, upd in chunk.items():
                    for m in (upd or {}).get("messages", []):
                        if node == "agent" and isinstance(m, AIMessage):
                            for c in m.tool_calls:
                                names[c["id"]] = c["name"]
                                await _emit(on_event, {"type": "tool_call", "id": c["id"],
                                                       "tool": c["name"], "args": c["args"]})
                        elif node == "tools" and isinstance(m, ToolMessage):
                            await _emit(on_event, {"type": "tool_result", "id": m.tool_call_id,
                                                   "tool": names.get(m.tool_call_id, m.name or "tool"),
                                                   "preview": text_of(m)[:1500]})
            msgs = (await graph.aget_state(cfg)).values["messages"]
            text = text_of(msgs[-1])
        except GraphRecursionError:
            msgs = (await graph.aget_state(cfg)).values.get("messages", [])
            text = (f"Stopped after {AGENT_MAX_STEPS} tool-use steps without a final answer. "
                    "Try a narrower question.")
        # only report steps from this turn (history persists under the thread_id)
        last_human = max((i for i, m in enumerate(msgs) if isinstance(m, HumanMessage)), default=0)
        return AgentResult(text, _steps(msgs[last_human:]), ok, warnings)


if __name__ == "__main__":
    q = " ".join(sys.argv[1:]) or "Which has the higher ROE and what do filings say drives it: HDFC Bank or ICICI Bank?"
    r = asyncio.run(run_agent(q))
    for w in r.warnings:
        print("!", w, file=sys.stderr)
    for s in r.steps:
        print(f"→ {s['tool']}({s['args']})")
    print("\n" + r.text)
