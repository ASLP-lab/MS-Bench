"""Build STM/RTTM per inference unit and compute the four MS-Bench metrics.

The metric backend is meeteval 0.4.3 (pinned), exactly as in the paper:

- WER: speaker-agnostic SISO WER (one line per unit, all speakers merged);
- cpWER: concatenated minimum-permutation WER;
- tcpWER: cpWER with a 5 s temporal constraint;
- DER: md-eval-22 with a 0.5 s collar.

Aggregation is the micro (sum errors / sum length, or sum error time / sum
scored speaker time) combination used by ``meeteval.wer.combine_error_rates``.
"""
from __future__ import annotations

import contextlib
import logging
import os
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from .normalize import normalize_text
from .textgrid import Interval

METRIC_NAMES = ("wer", "cpwer", "tcpwer", "der")


@dataclass
class Reference:
    stm: list[tuple[str, float, float, str]] = field(default_factory=list)  # spk, s, e, text
    rttm: list[tuple[str, float, float]] = field(default_factory=list)      # spk, s, e


@dataclass
class Hypothesis:
    stm: list[tuple[str, float, float, str]] = field(default_factory=list)
    rttm: list[tuple[str, float, float]] = field(default_factory=list)


@dataclass
class UnitForScoring:
    unit_id: str
    reference: Reference
    hypothesis: Hypothesis
    ref_speech_seconds: float = 0.0


@dataclass
class MetricsResult:
    overall: dict[str, float | None]
    per_unit: dict[str, dict]
    counts: dict[str, int]


# ---------------------------------------------------------------------------
# Reference / hypothesis construction
# ---------------------------------------------------------------------------
def build_reference(intervals: list[Interval], window_start: float,
                    window_end: float) -> Reference:
    """Clip TextGrid intervals to a unit window and rebase to unit-local time.

    RTTM keeps every non-empty interval (including tag-only text such as
    ``[noise]``); STM keeps only intervals with normalized tokens.
    """
    ref = Reference()
    for iv in intervals:
        start = max(iv.start, window_start)
        end = min(iv.end, window_end)
        if end <= start:
            continue
        start -= window_start
        end -= window_start
        ref.rttm.append((iv.tier, start, end))
        text = normalize_text(iv.text)
        if text:
            ref.stm.append((iv.tier, start, end, text))
    return ref


def _finite(value) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if out == out and out not in (float("inf"), float("-inf")) else None


def build_hypothesis(
    segments: list[dict],
    diarization: list[dict] | None,
    window_length: float,
) -> Hypothesis:
    """Normalize prediction segments into STM/RTTM entries.

    Negative starts are clamped to zero (segments beginning before the unit).
    Invalid/non-finite timestamps are skipped here; the unit classification
    already excludes units containing them, so this is only a safety net.
    """
    hyp = Hypothesis()
    for seg in segments:
        start = _finite(seg.get("start"))
        end = _finite(seg.get("end"))
        speaker = str(seg.get("speaker") or "").strip()
        if start is None or end is None or not speaker or end < start:
            continue
        start = max(0.0, start)
        end = max(start, end)
        text = normalize_text(str(seg.get("text") or ""))
        if text:
            hyp.stm.append((speaker, start, end, text))

    if diarization is not None:
        for item in diarization:
            start = _finite(item.get("start"))
            end = _finite(item.get("end"))
            speaker = str(item.get("speaker") or "").strip()
            if start is None or end is None or not speaker or end <= start:
                continue
            hyp.rttm.append((speaker, max(0.0, start), max(start, end)))
    else:
        hyp.rttm = merged_intervals([(spk, s, e) for spk, s, e, _ in hyp.stm])
    # window_length is accepted for API symmetry; timestamps are unit-local.
    del window_length
    return hyp


def merged_intervals(segments: list[tuple[str, float, float]]) -> list[tuple[str, float, float]]:
    """Merge adjacent/overlapping intervals per speaker."""
    grouped: dict[str, list[tuple[float, float]]] = {}
    for speaker, start, end in segments:
        grouped.setdefault(speaker, []).append((start, end))
    out: list[tuple[str, float, float]] = []
    for speaker in sorted(grouped):
        merged: list[tuple[float, float]] = []
        for start, end in sorted(grouped[speaker]):
            if merged and start <= merged[-1][1] + 1e-9:
                merged[-1] = (merged[-1][0], max(merged[-1][1], end))
            else:
                merged.append((start, end))
        out.extend((speaker, start, end) for start, end in merged)
    return out


def speech_seconds(rttm: list[tuple[str, float, float]]) -> float:
    """Union duration of RTTM intervals (overlap counted once)."""
    total, right = 0.0, -1.0
    for start, end in sorted((s, e) for _, s, e in rttm):
        if start > right:
            total += end - start
            right = end
        elif end > right:
            total += end - right
            right = end
    return max(0.0, total)


# ---------------------------------------------------------------------------
# STM/RTTM files
# ---------------------------------------------------------------------------
def _check_ids(session: str, speaker: str) -> None:
    if any(ch.isspace() for ch in str(session)):
        raise ValueError(f"session/unit id contains whitespace: {session!r}")
    if any(ch.isspace() for ch in str(speaker)):
        raise ValueError(
            f"speaker id contains whitespace: {speaker!r} (session {session!r}); "
            "replace spaces in TextGrid tier names / model speaker labels"
        )


def write_stm(path: str | Path, entries: list[tuple[str, str, float, float, str]]) -> None:
    with open(path, "w", encoding="utf-8") as f:
        for session, speaker, start, end, text in entries:
            _check_ids(session, speaker)
            f.write(f"{session} 1 {speaker} {start:.3f} {end:.3f} {text}\n")


def write_rttm(path: str | Path, entries: list[tuple[str, str, float, float]]) -> None:
    with open(path, "w", encoding="utf-8") as f:
        for session, speaker, start, end in entries:
            if end - start <= 0:
                continue
            _check_ids(session, speaker)
            f.write(f"SPEAKER {session} 1 {start:.3f} {end - start:.3f} "
                    f"<NA> <NA> {speaker} <NA> <NA>\n")


def to_siso(entries: list[tuple[str, str, float, float, str]]) -> list[tuple[str, str, float, float, str]]:
    """Merge a unit into one speaker-agnostic line, words in time order."""
    by_session: dict[str, dict] = {}
    for session, _, start, end, text in sorted(entries, key=lambda e: (e[0], e[2])):
        slot = by_session.setdefault(session, {"words": [], "start": start, "end": end})
        if text:
            slot["words"].append(text)
        slot["start"] = min(slot["start"], start)
        slot["end"] = max(slot["end"], end)
    return [(session, "all", slot["start"], slot["end"], " ".join(slot["words"]))
            for session, slot in by_session.items()]


@contextlib.contextmanager
def _quiet_meeteval():
    """Silence meeteval's per-word warnings; they are expected on long meetings."""
    logger_names = ("meeteval", "preprocess", "error_rate")
    loggers = [logging.getLogger(name) for name in logger_names]
    old_levels = [logger.level for logger in loggers]
    previous_disable = logging.root.manager.disable
    for logger in loggers:
        logger.setLevel(logging.ERROR)
    logging.disable(logging.WARNING)
    try:
        yield
    finally:
        logging.disable(previous_disable)
        for logger, level in zip(loggers, old_levels):
            logger.setLevel(level)


@contextlib.contextmanager
def _stderr_to_file(log_path: str | Path):
    """Redirect OS-level stderr (Perl md-eval warnings) into a log file."""
    log_path = Path(log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    stream = open(log_path, "a", encoding="utf-8")
    sys.stderr.flush()
    saved = os.dup(2)
    try:
        os.dup2(stream.fileno(), 2)
        yield
    finally:
        sys.stderr.flush()
        os.dup2(saved, 2)
        os.close(saved)
        stream.close()


def _error_rate_dict(er, prefix: str = "") -> dict:
    """Extract numeric fields from a meeteval ErrorRate/DiaErrorRate."""
    out: dict[str, float] = {}
    for name in ("errors", "length", "insertions", "deletions", "substitutions",
                 "missed_speaker", "falarm_speaker", "scored_speaker",
                 "missed_speaker_time", "falarm_speaker_time", "speaker_error_time",
                 "scored_speaker_time"):
        if hasattr(er, name):
            value = getattr(er, name)
            try:
                out[prefix + name] = float(value)
            except (TypeError, ValueError):
                pass
    try:
        out[prefix + "error_rate"] = float(er.error_rate)
    except (TypeError, ValueError):
        pass
    return out


def _write_inputs(units: list[UnitForScoring], out_dir: Path) -> dict[str, Path]:
    stm_dir = out_dir / "stm"
    rttm_dir = out_dir / "rttm"
    stm_dir.mkdir(parents=True, exist_ok=True)
    rttm_dir.mkdir(parents=True, exist_ok=True)

    ref_stm: list[tuple[str, str, float, float, str]] = []
    hyp_stm: list[tuple[str, str, float, float, str]] = []
    ref_rttm: list[tuple[str, str, float, float]] = []
    hyp_rttm: list[tuple[str, str, float, float]] = []
    for unit in units:
        for speaker, start, end, text in unit.reference.stm:
            ref_stm.append((unit.unit_id, speaker, start, end, text))
        for speaker, start, end, text in unit.hypothesis.stm:
            hyp_stm.append((unit.unit_id, speaker, start, end, text))
        for speaker, start, end in unit.reference.rttm:
            ref_rttm.append((unit.unit_id, speaker, start, end))
        for speaker, start, end in unit.hypothesis.rttm:
            hyp_rttm.append((unit.unit_id, speaker, start, end))

    paths = {
        "ref_stm": stm_dir / "ref.stm",
        "ref_siso": stm_dir / "ref_siso.stm",
        "hyp_stm": stm_dir / "hyp.stm",
        "hyp_siso": stm_dir / "hyp_siso.stm",
        "ref_rttm": rttm_dir / "ref.rttm",
        "hyp_rttm": rttm_dir / "hyp.rttm",
    }
    write_stm(paths["ref_stm"], ref_stm)
    write_stm(paths["hyp_stm"], hyp_stm)
    write_stm(paths["ref_siso"], to_siso(ref_stm))
    write_stm(paths["hyp_siso"], to_siso(hyp_stm))
    write_rttm(paths["ref_rttm"], ref_rttm)
    write_rttm(paths["hyp_rttm"], hyp_rttm)
    return paths


def _der_per_unit(der_units: list[UnitForScoring], collar: float,
                  stderr_log: str | Path | None = None) -> tuple[dict, int]:
    """Fallback DER: one md-eval call per unit, isolating short-unit failures."""
    from meeteval.der.api import md_eval_22

    results: dict[str, object] = {}
    skipped = 0
    ctx = _stderr_to_file(stderr_log) if stderr_log else contextlib.nullcontext()
    with tempfile.TemporaryDirectory(prefix="msbench_der_") as tmp, ctx:
        tmp_dir = Path(tmp)
        for index, unit in enumerate(der_units):
            ref_path = tmp_dir / f"{index}.ref.rttm"
            hyp_path = tmp_dir / f"{index}.hyp.rttm"
            write_rttm(ref_path, [(unit.unit_id, *iv) for iv in unit.reference.rttm])
            write_rttm(hyp_path, [(unit.unit_id, *iv) for iv in unit.hypothesis.rttm])
            try:
                got = md_eval_22(str(ref_path), str(hyp_path), collar=collar)
            except Exception:  # noqa: BLE001 - short units can divide by zero
                skipped += 1
                continue
            if unit.unit_id in got:
                results[unit.unit_id] = got[unit.unit_id]
            elif len(got) == 1:
                results[unit.unit_id] = next(iter(got.values()))
            else:
                skipped += 1
    return results, skipped


def compute_metrics(
    units: list[UnitForScoring],
    out_dir: str | Path,
    tcp_collar: float = 5.0,
    der_collar: float = 0.5,
    skip_der: bool = False,
) -> MetricsResult:
    """Score kept units and write auditable STM/RTTM files under ``out_dir``."""
    from . import meeteval_patch

    meeteval_patch.apply()
    from meeteval.io import STM
    from meeteval.wer import combine_error_rates, cpwer, tcpwer
    from meeteval.wer.wer.siso import siso_word_error_rate_multifile

    out_dir = Path(out_dir)
    paths = _write_inputs(units, out_dir)

    text_units = [u for u in units if u.reference.stm and u.hypothesis.stm]
    ref_empty = [u for u in units if not u.reference.stm]
    hyp_empty = [u for u in units if not u.hypothesis.stm]

    per_unit: dict[str, dict] = {}
    for unit in units:
        per_unit[unit.unit_id] = {
            "ref_words": sum(len(text.split()) for _, _, _, text in unit.reference.stm),
            "ref_speech_seconds": round(speech_seconds(unit.reference.rttm), 6),
            "hyp_speech_seconds": round(speech_seconds(unit.hypothesis.rttm), 6),
        }

    text_ids = {u.unit_id for u in text_units}
    overall: dict[str, float | None] = {name: None for name in METRIC_NAMES}
    counts = {
        "wer_units": 0, "cpwer_units": 0, "tcpwer_units": 0,
        "der_units_scored": 0, "der_skipped_units": 0,
        "text_skipped_units": len(units) - len(text_units),
        "ref_empty_units": len(ref_empty), "hyp_empty_units": len(hyp_empty),
    }

    with _quiet_meeteval():
        if text_units:
            # Files contain only the units with both reference tokens and a
            # hypothesis; excluded/no-output units never reach compute_metrics.
            all_ref = [(u.unit_id, spk, s, e, t) for u in text_units
                       for spk, s, e, t in u.reference.stm]
            all_hyp = [(u.unit_id, spk, s, e, t) for u in text_units
                       for spk, s, e, t in u.hypothesis.stm]
            write_stm(paths["ref_stm"], all_ref)
            write_stm(paths["hyp_stm"], all_hyp)
            write_stm(paths["ref_siso"], to_siso(all_ref))
            write_stm(paths["hyp_siso"], to_siso(all_hyp))

            ref_obj = STM.load(str(paths["ref_stm"]))
            hyp_obj = STM.load(str(paths["hyp_stm"]))
            cp_results = cpwer(ref_obj, hyp_obj)
            tc_results = tcpwer(ref_obj, hyp_obj, collar=int(tcp_collar))
            wer_results = siso_word_error_rate_multifile(
                STM.load(str(paths["ref_siso"])), STM.load(str(paths["hyp_siso"]))
            )

            if cp_results:
                overall["cpwer"] = float(combine_error_rates(*cp_results.values()).error_rate)
            if tc_results:
                overall["tcpwer"] = float(combine_error_rates(*tc_results.values()).error_rate)
            if wer_results:
                overall["wer"] = float(combine_error_rates(*wer_results.values()).error_rate)

            for unit_id, er in cp_results.items():
                per_unit.setdefault(unit_id, {}).update(_error_rate_dict(er, "cpwer_"))
            for unit_id, er in tc_results.items():
                per_unit.setdefault(unit_id, {}).update(_error_rate_dict(er, "tcpwer_"))
            for unit_id, er in wer_results.items():
                per_unit.setdefault(unit_id, {}).update(_error_rate_dict(er, "wer_"))
            counts["cpwer_units"] = len(cp_results)
            counts["tcpwer_units"] = len(tc_results)
            counts["wer_units"] = len(wer_results)

        if not skip_der:
            der_units = [u for u in units
                         if u.reference.rttm and u.hypothesis.rttm]
            der_results: dict[str, object] = {}
            if der_units:
                from meeteval.der.api import md_eval_22
                # md-eval requires a session on both sides; write a DER-only
                # pair containing exactly the eligible units.
                der_ref_path = paths["ref_rttm"].with_name("ref_der.rttm")
                der_hyp_path = paths["hyp_rttm"].with_name("hyp_der.rttm")
                write_rttm(der_ref_path, [(u.unit_id, spk, s, e) for u in der_units
                                          for spk, s, e in u.reference.rttm])
                write_rttm(der_hyp_path, [(u.unit_id, spk, s, e) for u in der_units
                                          for spk, s, e in u.hypothesis.rttm])
                stderr_log = out_dir / "der_md_eval.stderr.log"
                try:
                    with _stderr_to_file(stderr_log):
                        der_results = md_eval_22(
                            str(der_ref_path), str(der_hyp_path),
                            collar=float(der_collar),
                        )
                except Exception:  # noqa: BLE001 - retry per unit below
                    der_results, fallback_skipped = _der_per_unit(
                        der_units, float(der_collar), stderr_log)
                    counts["der_skipped_units"] += fallback_skipped
                missing = [u for u in der_units if u.unit_id not in der_results]
                if missing:
                    extra, extra_skipped = _der_per_unit(
                        missing, float(der_collar), stderr_log)
                    der_results.update(extra)
                    counts["der_skipped_units"] += extra_skipped
            counts["der_skipped_units"] += len(units) - len(der_units)
            if der_results:
                overall["der"] = float(combine_error_rates(*der_results.values()).error_rate)
                for unit_id, er in der_results.items():
                    per_unit.setdefault(unit_id, {}).update(_error_rate_dict(er, "der_"))
            counts["der_units_scored"] = len(der_results)

    return MetricsResult(overall=overall, per_unit=per_unit, counts=counts)
