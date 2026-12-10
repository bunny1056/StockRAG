"""LangGraph pipeline for filing Q&A and cross-company comparison.

                       ┌────────────────────────── (weak retrieval, 1×) ─────────────┐
                       ▼                                                              │
 START → plan ─┬─► retrieve ───────┐                                                  │
               └─► retrieve_compare┴─► grade ─┬─► generate ─► END                     │
                                              ├─► no_results ─► END                   │
                                              └─► rewrite ────────────────────────────┘

plan       detect companies in the question (if the user set no filter) and pick Q&A vs compare
retrieve   filtered vector search (single query)
retrieve_compare   k passages *per company* so no firm dominates the context
grade      is the best passage relevant enough? weak → rewrite the query and retry (corrective RAG)
rewrite    LLM turns the question into a keyword-rich search query
generate   cited answer from numbered excerpts (Q&A or table-first comparison prompt)
"""
from __future__ import annotations

import operator
import re
import time
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph

from config import ALIASES, COMPANIES, MAX_REWRITES, RELEVANCE_THRESHOLD
from llm import text_of
from prompts import COMPARE_SYSTEM, QA_SYSTEM, REWRITE_SYSTEM, human_message, system_message
from retrieval import format_context, retrieve


class RAGState(TypedDict, total=False):
    # inputs
    question: str
    mode: str                       # "qa" | "compare"
    tickers: list[str]
    sectors: list[str]
    doc_types: list[str]
    topic: str | None
    k: int
    k_per_company: int
    # working state
    query: str                      # current search query (may be rewritten)
    hits: list
    best_score: float
    attempts: int
    # outputs
    answer: str
    retrieval_ms: int
    generation_ms: int
    trace: Annotated[list[str], operator.add]   # human-readable node log shown in the UI


def detect_tickers(question: str) -> list[str]:
    q = question.lower()
    found = []
    for ticker, names in ALIASES.items():
        if any(re.search(rf"(?<![\w-]){re.escape(n)}(?![\w-])", q) for n in names):
            found.append(ticker)
    return found


def build_graph(store, llm):
    # ------------------------------------------------------------------ nodes
    def plan(state: RAGState) -> dict:
        update: dict = {"query": state["question"], "attempts": 0, "retrieval_ms": 0}
        if state.get("tickers"):
            return {**update, "trace": [f"plan: using selected companies {state['tickers']}"]}
        found = detect_tickers(state["question"])
        if len(found) >= 2 and state.get("mode", "qa") == "qa":
            return {**update, "mode": "compare", "tickers": found,
                    "trace": [f"plan: detected {found} → switching to comparison"]}
        if len(found) == 1:
            return {**update, "tickers": found, "trace": [f"plan: detected {found[0]} → filtering to it"]}
        return {**update, "trace": ["plan: no specific company detected → searching all filings"]}

    def _keep_better(state: RAGState, hits: list) -> dict:
        score = max((s for _, s in hits), default=0.0)
        if state.get("hits") and state.get("best_score", 0.0) >= score:
            return {}            # the earlier attempt was better; keep it
        return {"hits": hits, "best_score": score}

    def retrieve_node(state: RAGState) -> dict:
        t0 = time.perf_counter()
        hits = retrieve(store, state["query"], k=state.get("k", 6), tickers=state.get("tickers"),
                        topic=state.get("topic"), doc_types=state.get("doc_types"),
                        sectors=state.get("sectors"))
        ms = int((time.perf_counter() - t0) * 1000)
        return {**_keep_better(state, hits), "retrieval_ms": state.get("retrieval_ms", 0) + ms,
                "trace": [f"retrieve: {len(hits)} passages for “{state['query']}”"]}

    def retrieve_compare_node(state: RAGState) -> dict:
        t0 = time.perf_counter()
        hits = []
        for t in state["tickers"]:
            name = COMPANIES.get(t, {}).get("name", t)
            hits += retrieve(store, f"{name}: {state['question']}", k=state.get("k_per_company", 4),
                             tickers=[t], topic=state.get("topic"), doc_types=state.get("doc_types"))
        ms = int((time.perf_counter() - t0) * 1000)
        return {"hits": hits, "best_score": max((s for _, s in hits), default=0.0),
                "retrieval_ms": state.get("retrieval_ms", 0) + ms,
                "trace": [f"retrieve_compare: {len(hits)} passages across {len(state['tickers'])} companies"]}

    def grade(state: RAGState) -> dict:
        score = state.get("best_score", 0.0)
        return {"trace": [f"grade: best similarity {score:.2f} (threshold {RELEVANCE_THRESHOLD:.2f})"]}

    def rewrite(state: RAGState) -> dict:
        try:
            q = text_of(llm.invoke([system_message(REWRITE_SYSTEM),
                                    human_message(state["question"])])).strip().strip('"')
        except Exception as e:      # never let a failed rewrite break the answer
            return {"attempts": state["attempts"] + 1, "trace": [f"rewrite: skipped ({type(e).__name__})"]}
        q = q.splitlines()[0] if q else state["question"]
        return {"query": q or state["question"], "attempts": state["attempts"] + 1,
                "trace": [f"rewrite: “{q}”"]}

    def generate(state: RAGState) -> dict:
        t0 = time.perf_counter()
        docs = [d for d, _ in state["hits"]]
        ctx = format_context(docs)
        if state.get("mode") == "compare":
            names = ", ".join(f"{COMPANIES[t]['name']} ({t})" for t in state["tickers"] if t in COMPANIES)
            msgs = [system_message(COMPARE_SYSTEM),
                    human_message(f"Companies: {names}\n\nContext excerpts:\n\n{ctx}\n\nQuestion: {state['question']}")]
        else:
            msgs = [system_message(QA_SYSTEM),
                    human_message(f"Context excerpts:\n\n{ctx}\n\nQuestion: {state['question']}")]
        text = text_of(llm.invoke(msgs))
        return {"answer": text, "generation_ms": int((time.perf_counter() - t0) * 1000),
                "trace": [f"generate: answered from {len(docs)} passages"]}

    def no_results(state: RAGState) -> dict:
        msg = ("No matching passages found for the selected companies."
               if state.get("mode") == "compare"
               else "No matching passages found for these filters. Try widening them.")
        return {"answer": msg, "hits": [], "generation_ms": 0, "trace": ["no_results: nothing retrieved"]}

    # ------------------------------------------------------------------ routing
    def after_plan(state: RAGState) -> str:
        return "retrieve_compare" if state.get("mode") == "compare" else "retrieve"

    def after_grade(state: RAGState) -> str:
        if not state.get("hits"):
            return "no_results"
        weak = state.get("best_score", 0.0) < RELEVANCE_THRESHOLD
        if weak and state.get("mode") != "compare" and state.get("attempts", 0) < MAX_REWRITES:
            return "rewrite"
        return "generate"

    g = StateGraph(RAGState)
    for name, fn in [("plan", plan), ("retrieve", retrieve_node), ("retrieve_compare", retrieve_compare_node),
                     ("grade", grade), ("rewrite", rewrite), ("generate", generate), ("no_results", no_results)]:
        g.add_node(name, fn)
    g.add_edge(START, "plan")
    g.add_conditional_edges("plan", after_plan, ["retrieve", "retrieve_compare"])
    g.add_edge("retrieve", "grade")
    g.add_edge("retrieve_compare", "grade")
    g.add_conditional_edges("grade", after_grade, ["rewrite", "generate", "no_results"])
    g.add_edge("rewrite", "retrieve")
    g.add_edge("generate", END)
    g.add_edge("no_results", END)
    return g.compile()
