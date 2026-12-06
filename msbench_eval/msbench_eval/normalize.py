"""Text normalization shared by reference and hypothesis.

Ported from the benchmark workspace (``normalize_eval.py`` + the cascade
pipeline's ``normalize.py``).  Both sides MUST go through :func:`normalize_text`
so tokenization cannot differ between reference and hypothesis.

Rules:
- strip ``<...>`` and ``[...]`` tags first (``<sil>``, ``[noise]``, ...);
- Chinese/ideographs are split character by character;
- Latin/other runs are split on whitespace and non-ASCII boundaries;
- uppercase, strip punctuation and symbols, keep ``'`` and ``-`` inside words.
"""
from __future__ import annotations

import re
import unicodedata

SPACELIST = [" ", "\t", "\r", "\n"]
PUNCTS = ["!", ",", "?", "、", "。", "！", "，", "；", "？", "：",
          "「", "」", "︰", "『", "』", "《", "》"]

# Keep inside words: don't / well-being
KEEP_INSIDE = {"'", "’", "-"}

TAG_RE = re.compile(r"<[^<>]*>|\[[^\[\]]*\]")


def strip_tags(text: str) -> str:
    """Remove ``<...>`` and ``[...]`` markup before tokenization."""
    return TAG_RE.sub(" ", str(text or ""))


def characterize(text: str) -> list[str]:
    """Split text into raw tokens: ideographs per character, other runs per word."""
    res: list[str] = []
    i = 0
    while i < len(text):
        char = text[i]
        if char in PUNCTS:
            i += 1
            continue
        cat = unicodedata.category(char)
        if cat in ("Zs", "Cn") or char in SPACELIST:
            i += 1
            continue
        if cat == "Lo":  # ideographs (Chinese etc.): one token per character
            res.append(char)
            i += 1
        else:
            sep = ">" if char == "<" else " "
            j = i + 1
            while j < len(text):
                c = text[j]
                if ord(c) >= 128 or c in SPACELIST or c == sep:
                    break
                j += 1
            if j < len(text) and text[j] == ">":
                j += 1
            res.append(text[i:j])
            i = j
    return res


def stripoff_tags(token: str) -> str:
    """Remove ``<ST/>``-style tags from a single token."""
    if not token:
        return ""
    chars = []
    i, n = 0, len(token)
    while i < n:
        if token[i] == "<":
            while i < n and token[i] != ">":
                i += 1
            i += 1
        else:
            chars.append(token[i])
            i += 1
    return "".join(chars)


def strip_punct(token: str) -> str:
    """Drop punctuation/symbols, keeping apostrophes/hyphens inside words."""
    chars = [c for c in token
             if c in KEEP_INSIDE or not unicodedata.category(c)[0] in ("P", "S")]
    return "".join(chars).strip("".join(KEEP_INSIDE))


def normalize_tokens(text: str) -> list[str]:
    """Return normalized tokens (uppercase, punctuation/tags removed)."""
    out: list[str] = []
    for token in characterize(strip_tags(text)):
        token = token.upper()
        token = stripoff_tags(token)
        token = strip_punct(token)
        if token:
            out.append(token)
    return out


def normalize_text(text: str) -> str:
    """Return space-separated normalized tokens for an STM transcript."""
    return " ".join(normalize_tokens(text))
