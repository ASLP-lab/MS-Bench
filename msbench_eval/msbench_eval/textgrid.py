"""Minimal reader for Praat TextGrid files in the long text format.

Ported from the internal pipeline's ``textgrid_io.py`` so the package has no
dependency on the evaluation workspace.  Only ``IntervalTier`` items are read;
empty (silence) intervals are dropped, matching the scoring reference builder.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

FLOAT = r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?"
CLASS_RE = re.compile(r'^\s*class\s*=\s*"(.*)"\s*$')
NAME_RE = re.compile(r'^\s*name\s*=\s*"(.*)"\s*$')
XMIN_RE = re.compile(rf"^\s*xmin\s*=\s*({FLOAT})\s*$")
XMAX_RE = re.compile(rf"^\s*xmax\s*=\s*({FLOAT})\s*$")
INTERVAL_RE = re.compile(r"^\s*intervals\s*\[\d+\]\s*:\s*$")
TEXT_RE = re.compile(r'^\s*text\s*=\s*"(.*)"\s*$')


@dataclass(frozen=True)
class Interval:
    """One non-empty interval of an IntervalTier."""

    start: float
    end: float
    tier: str
    text: str


def read_intervals(path: str | Path) -> list[Interval]:
    """Return all intervals with non-empty text as :class:`Interval` objects."""
    with open(path, encoding="utf-8-sig", errors="replace") as f:
        lines = f.readlines()

    out: list[Interval] = []
    tier_name: str | None = None
    in_interval_tier = False
    xmin = xmax = None
    for line in lines:
        m = CLASS_RE.match(line)
        if m:
            in_interval_tier = m.group(1) == "IntervalTier"
            tier_name = None
            continue
        m = NAME_RE.match(line)
        if m and tier_name is None:
            tier_name = m.group(1)
            continue
        if not in_interval_tier:
            continue
        if INTERVAL_RE.match(line):
            xmin = xmax = None
            continue
        m = XMIN_RE.match(line)
        if m:
            xmin = float(m.group(1))
            continue
        m = XMAX_RE.match(line)
        if m:
            xmax = float(m.group(1))
            continue
        m = TEXT_RE.match(line)
        if m and xmin is not None and xmax is not None:
            text = m.group(1).replace('""', '"').strip()
            if text:
                out.append(Interval(xmin, xmax, tier_name or "unknown", text))
            xmin = xmax = None
    return out


def read_textgrid(path: str | Path) -> list[tuple[float, float, str, str]]:
    """Compatibility wrapper -> ``[(start, end, speaker, text)]``."""
    return [(iv.start, iv.end, iv.tier, iv.text) for iv in read_intervals(path)]


def tier_names(path: str | Path) -> list[str]:
    """Return distinct IntervalTier names in file order."""
    names: list[str] = []
    seen: set[str] = set()
    in_interval_tier = False
    with open(path, encoding="utf-8-sig", errors="replace") as f:
        for line in f:
            m = CLASS_RE.match(line)
            if m:
                in_interval_tier = m.group(1) == "IntervalTier"
                continue
            if not in_interval_tier:
                continue
            m = NAME_RE.match(line)
            if m:
                name = m.group(1)
                if name not in seen:
                    seen.add(name)
                    names.append(name)
                in_interval_tier = False
    return names


def read_xmax(path: str | Path) -> float | None:
    """Return the file-level ``xmax`` (first one after the object header)."""
    with open(path, encoding="utf-8-sig", errors="replace") as f:
        for line in f:
            m = XMAX_RE.match(line)
            if m:
                return float(m.group(1))
    return None
