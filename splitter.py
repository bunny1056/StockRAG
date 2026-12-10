"""Small recursive text splitter (no LangChain dependency).

Splits on the coarsest separator that works ("\\n\\n" → "\\n" → ". " → " " → chars), then
merges pieces back into chunks of at most `size` characters with `overlap` characters carried over.
"""
from __future__ import annotations

DEFAULT_SEPARATORS = ["\n\n", "\n", ". ", " ", ""]


def _merge(pieces: list[str], sep: str, size: int, overlap: int) -> list[str]:
    chunks, window, total = [], [], 0
    for p in pieces:
        add = len(p) + (len(sep) if window else 0)
        if window and total + add > size:
            chunk = sep.join(window).strip()
            if chunk:
                chunks.append(chunk)
            # drop pieces from the front until only `overlap` chars (or fewer) remain
            while window and (total > overlap or (total + len(p) + len(sep) > size and total > 0)):
                total -= len(window[0]) + (len(sep) if len(window) > 1 else 0)
                window.pop(0)
            add = len(p) + (len(sep) if window else 0)
        window.append(p)
        total += add
    chunk = sep.join(window).strip()
    if chunk:
        chunks.append(chunk)
    return chunks


def split_text(text: str, size: int = 1200, overlap: int = 200,
               separators: list[str] | None = None) -> list[str]:
    if overlap >= size:
        raise ValueError("overlap must be smaller than size")
    seps = separators or DEFAULT_SEPARATORS
    if len(text) <= size:
        return [text] if text.strip() else []

    sep, rest = seps[-1], []
    for i, s in enumerate(seps):
        if s == "" or s in text:
            sep, rest = s, seps[i + 1:]
            break

    pieces = text.split(sep) if sep else list(text)
    out, small = [], []
    for p in pieces:
        if len(p) <= size:
            small.append(p)
            continue
        if small:
            out += _merge(small, sep, size, overlap)
            small = []
        out += split_text(p, size, overlap, rest) if rest else [p[:size]]
    if small:
        out += _merge(small, sep, size, overlap)
    return out
