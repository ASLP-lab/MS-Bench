"""Excluded / soft-degradation unit classification.

Priority (mirrors the benchmark's internal v2 classifier):

1. explicit ``diagnostics.exclude_reason`` (user-declared exclusion);
2. API refusal / failure;
3. generation exhausted the token limit / protocol incomplete;
4. invalid timeline (``end < start`` or non-finite);
5. no usable output after normalization;
6. text without speaker labels (cannot be scored speaker-attributed);
7. language mismatch;
8. soft degradation (parseable repetition) -- **kept in scoring**;
9. ok.

Soft-degradation detection ports the internal repetition thresholds: a single
character repeated >= 20 times, or a 2-30 character phrase repeated >= 8
times, including a check that the repetition continues to the end of the
output (the signature of a generation truncated while looping).
"""
from __future__ import annotations

import ast
import re
from dataclasses import dataclass

from .lang import language_mismatch
from .normalize import normalize_text, strip_tags
from .predictions import PredictionUnit

KINDS = ("hard_refuse", "hard_maxlen", "bad_timeline", "no_output",
         "bad_format", "lang_mismatch", "user_declared", "soft_degenerate", "ok")
EXCLUDED_KINDS = ("hard_refuse", "hard_maxlen", "bad_timeline", "no_output",
                  "bad_format", "lang_mismatch", "user_declared")

TAIL_CHARS = 240
MAX_SCAN_CHARS = 500_000


@dataclass(frozen=True)
class Verdict:
    kind: str
    excluded: bool
    detail: str
    soft_degradation: bool = False


def repeated_pattern(text: str) -> str | None:
    """Return a description of the first repetition run, or ``None``."""
    compact = re.sub(r"\s+", "", text)
    match = re.search(r"(\S)\1{19,}", compact)
    if match:
        return f"char {match.group(1)!r} x>=20"
    for width in range(2, 31):
        match = re.search(rf"(.{{{width}}})\1{{7,}}", compact)
        if match:
            return f"phrase {width}ch {match.group(1)!r} x>=8"
    return None


def max_consecutive(text: str, unit: str) -> int:
    """Longest run of consecutive ``unit`` repetitions in ``text``."""
    if not unit:
        return 0
    best = current = 0
    i = 0
    step = len(unit)
    while i <= len(text) - step:
        if text.startswith(unit, i):
            current += 1
            best = max(best, current)
            i += step
        else:
            current = 0
            i += 1
    return best


def _compact(text: str) -> str:
    return re.sub(r"\s+", "", strip_tags(str(text or "")))


def raw_repeat_detail(text: str) -> dict | None:
    """Return repetition details for raw model output, or ``None``."""
    if not text:
        return None
    clean = strip_tags(str(text))
    compact = _compact(clean)
    if not compact:
        return None
    sample = compact if len(compact) <= MAX_SCAN_CHARS else compact[-MAX_SCAN_CHARS:]
    pattern = repeated_pattern(sample)
    if not pattern:
        return None
    match = re.match(r"phrase (\d+)ch (.*) x>=(\d+)$", pattern)
    if match:
        kind, unit, threshold = "phrase_run", ast.literal_eval(match.group(2)), int(match.group(3))
    else:
        match = re.match(r"char (.*) x>=(\d+)$", pattern)
        if not match:
            return None
        kind, unit, threshold = "char_run", ast.literal_eval(match.group(1)), int(match.group(2))
    last = compact.rfind(unit)
    end_frac = (last + len(unit)) / max(1, len(compact)) if last >= 0 else 0.0
    tail = compact[-TAIL_CHARS:]
    tail_repeat = repeated_pattern(tail) if len(tail) >= 40 else None
    return {
        "kind": kind,
        "unit": unit,
        "threshold": threshold,
        "run": max_consecutive(compact, unit),
        "end_frac": end_frac,
        "tail_repeat": tail_repeat,
    }


def hyp_text(unit: PredictionUnit) -> str:
    return " ".join(seg.text for seg in unit.segments if seg.text)


def reference_has_repeat(ref_text: str, detail: dict) -> bool:
    """Whether the reference itself contains the same repetition run.

    Used by the optional ``--soft-deg-ignore-ref-repeat`` mode to avoid
    flagging faithful copies of naturally repetitive speech (e.g. ``Mm-hmm``).
    """
    if not ref_text or not detail:
        return False
    ref_compact = _compact(normalize_text(ref_text)).upper()
    unit = _compact(normalize_text(str(detail.get("unit") or ""))).upper()
    if not unit:
        return False
    return max_consecutive(ref_compact, unit) >= int(detail.get("threshold", 0))


def has_usable_text(unit: PredictionUnit) -> bool:
    return any(normalize_text(seg.text) for seg in unit.segments)


def _api_refused(unit: PredictionUnit) -> bool:
    diag = unit.diagnostics
    if diag.refused is not None:
        return bool(diag.refused)
    status = (diag.api_status or "").strip().lower()
    if not status:
        return False
    if status.startswith("error"):
        return True
    if status in {"failed", "refused", "rejected", "timeout", "error"}:
        return True
    if status.isdigit():
        return not (status.startswith("2") or status in {"20000000", "20000003"})
    return False


def _maxlen_reached(unit: PredictionUnit) -> bool:
    diag = unit.diagnostics
    if diag.protocol_incomplete:
        return True
    if (diag.finish_reason or "").lower() == "length":
        return True
    return bool(diag.generated_tokens is not None
                and diag.max_new_tokens
                and diag.generated_tokens >= diag.max_new_tokens)


def classify_unit(unit: PredictionUnit, lang_check: bool = True,
                  ref_text: str | None = None,
                  ignore_ref_repeat: bool = False) -> Verdict:
    diag = unit.diagnostics

    if diag.exclude_reason:
        reason = diag.exclude_reason
        kind = ("hard_refuse"
                if any(word in reason.lower() for word in ("refus", "reject"))
                else "user_declared")
        return Verdict(kind, True, f"exclude_reason={reason!r}")

    if _api_refused(unit):
        return Verdict("hard_refuse", True,
                       f"api_status={diag.api_status!r} refused={diag.refused}")

    if _maxlen_reached(unit):
        return Verdict(
            "hard_maxlen", True,
            f"finish_reason={diag.finish_reason!r} "
            f"generated={diag.generated_tokens}/{diag.max_new_tokens} "
            f"protocol_incomplete={diag.protocol_incomplete}",
        )

    if unit.invalid_timeline > 0:
        return Verdict("bad_timeline", True,
                       f"{unit.invalid_timeline} invalid segment timestamp(s)")

    if not has_usable_text(unit):
        return Verdict("no_output", True, f"n_segments={len(unit.segments)}")

    if unit.missing_speaker > 0:
        return Verdict("bad_format", True,
                       f"{unit.missing_speaker} text segment(s) without speaker")

    if lang_check:
        if diag.language_mismatch is not None:
            mismatch, detail = bool(diag.language_mismatch), "diagnostics.language_mismatch"
        else:
            mismatch, detail = language_mismatch(
                unit.recording.get("language"), unit.language, hyp_text(unit)
            )
        if mismatch:
            return Verdict("lang_mismatch", True, detail)

    if diag.soft_degradation is not None:
        if diag.soft_degradation:
            return Verdict("soft_degenerate", False, "diagnostics.soft_degradation=true",
                           soft_degradation=True)
    else:
        detail = raw_repeat_detail(unit.raw_output or hyp_text(unit))
        if detail is not None and not (
                ignore_ref_repeat and reference_has_repeat(ref_text or "", detail)):
            return Verdict(
                "soft_degenerate", False,
                f"raw_repeat:{detail['kind']}:{detail['unit']!r}"
                f"x{detail['run']}@{detail['end_frac']:.2f}",
                soft_degradation=True,
            )

    return Verdict("ok", False, "")
