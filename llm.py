"""Chat-model factory. LangGraph is model-agnostic; these are just the provider clients it calls."""
from __future__ import annotations

import os

from config import LLM_PROVIDER


def get_llm(provider: str | None = None):
    provider = (provider or LLM_PROVIDER).lower()
    if provider == "groq":
        from langchain_groq import ChatGroq
        return ChatGroq(model=os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"), temperature=0)
    if provider == "openai":
        from langchain_openai import ChatOpenAI
        return ChatOpenAI(model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"), temperature=0)
    if provider == "gemini":
        from langchain_google_genai import ChatGoogleGenerativeAI
        return ChatGoogleGenerativeAI(model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash"), temperature=0)
    if provider == "anthropic":
        from langchain_anthropic import ChatAnthropic
        return ChatAnthropic(model=os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-5"), temperature=0)
    raise ValueError(f"Unknown LLM provider: {provider}")


def text_of(message) -> str:
    """Chat models may return a str or a list of content blocks — normalise to plain text."""
    c = getattr(message, "content", message)
    if isinstance(c, str):
        return c
    return "".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in c)
