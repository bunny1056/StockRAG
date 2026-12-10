"""RAG engine facade: `ask()` and `compare()` run the LangGraph pipeline in graph.py.

Kept API-compatible with the previous LangChain version so app.py / scripts keep working.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from config import INDEX_DIR
from embeddings import get_embeddings
from graph import build_graph
from llm import get_llm  # noqa: F401  (re-exported)
from retrieval import source_cards
from store import VectorStore


def load_store() -> VectorStore:
    if not (INDEX_DIR / "index.faiss").exists():
        raise FileNotFoundError("Vector index not found — run `python ingest.py` first.")
    return VectorStore.load(INDEX_DIR, get_embeddings())


@dataclass
class Answer:
    text: str
    sources: list[dict] = field(default_factory=list)
    retrieval_ms: int = 0
    generation_ms: int = 0
    trace: list[str] = field(default_factory=list)   # LangGraph node log
    mode: str = "qa"

    @property
    def total_ms(self) -> int:
        return self.retrieval_ms + self.generation_ms


def _run(store, llm, state: dict, on_step=None) -> Answer:
    """Run the graph, streaming node updates; `on_step(text)` is called as each node logs a trace line."""
    out = dict(state)
    for chunk in build_graph(store, llm).stream(state, stream_mode="updates"):
        for upd in chunk.values():
            for key, val in (upd or {}).items():
                if key == "trace":
                    out["trace"] = out.get("trace", []) + val
                    for line in val:
                        if on_step:
                            on_step(line)
                else:
                    out[key] = val
    return Answer(text=out["answer"], sources=source_cards(out.get("hits", [])),
                  retrieval_ms=out.get("retrieval_ms", 0), generation_ms=out.get("generation_ms", 0),
                  trace=out.get("trace", []), mode=out.get("mode", "qa"))


def ask(store, llm, question: str, k: int = 6, tickers=None, topic=None, doc_types=None,
        sectors=None, on_step=None) -> Answer:
    return _run(store, llm, {"question": question, "mode": "qa", "k": k, "tickers": tickers or [],
                             "topic": topic, "doc_types": doc_types or [], "sectors": sectors or [],
                             "trace": []}, on_step)


def compare(store, llm, question: str, tickers: list[str], k_per_company: int = 4,
            topic: str | None = None, doc_types=None, on_step=None) -> Answer:
    """Balanced retrieval: k chunks *per company*, so no single firm dominates the context."""
    return _run(store, llm, {"question": question, "mode": "compare", "tickers": tickers,
                             "k_per_company": k_per_company, "topic": topic,
                             "doc_types": doc_types or [], "trace": []}, on_step)


if __name__ == "__main__":  # quick CLI check: python rag.py "What drove TCS margins in FY26?"
    import sys
    q = " ".join(sys.argv[1:]) or "What are the key risks highlighted by Sun Pharma?"
    a = ask(load_store(), get_llm(), q)
    print(a.text, "\n")
    for s in a.sources:
        print(f"[{s['n']}] {s['company']} — {s['document']} p.{s['page']}")
    print("\nGraph trace:\n  " + "\n  ".join(a.trace))
    print(f"\n{a.total_ms} ms (retrieval {a.retrieval_ms} ms)")
