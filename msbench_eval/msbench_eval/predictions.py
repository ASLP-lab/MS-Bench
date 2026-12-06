"""Unified prediction JSONL: parsing and validation.

One JSON object per inference unit (recording or chunk).  See
``docs/io_spec.md`` for the full contract.  Times are unit-local seconds.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path

from .data import build_alias_index, resolve_record
from .normalize import normalize_text

SCHEMA_VERSION = "1.0"
WINDOW_TOLERANCE = 1.0


@dataclass
class Segment:
    start: float | None
    end: float | None
    speaker: str
    text: str
    valid: bool = True
    reason: str = ""


@dataclass
class Diagnostics:
    api_status: str = ""
    refused: bool | None = None
    finish_reason: str = ""
    generated_tokens: int | None = None
    max_new_tokens: int | None = None
    invalid_timeline_count: int = 0
    protocol_incomplete: bool = False
    language: str | None = None
    language_mismatch: bool | None = None
    soft_degradation: bool | None = None
    exclude_reason: str | None = None


@dataclass
class PredictionUnit:
    unit_id: str
    recording: dict
    window_start: float
    window_end: float
    segments: list[Segment] = field(default_factory=list)
    diarization: list[dict] | None = None
    language: str | None = None
    raw_output: str = ""
    diagnostics: Diagnostics = field(default_factory=Diagnostics)
    invalid_timeline: int = 0
    missing_speaker: int = 0
    system: str = ""
    source_line: int = 0
    warnings: list[str] = field(default_factory=list)

    @property
    def window_length(self) -> float:
        return max(0.0, self.window_end - self.window_start)


@dataclass
class ExpectedUnit:
    unit_id: str
    recording: dict
    window_start: float
    window_end: float


def _float(value) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(out) or math.isinf(out):
        return None
    return out


def _int(value) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _parse_window(raw, record: dict, lineno: int) -> tuple[float, float]:
    duration = float(record["duration_seconds"])
    if raw is None:
        return 0.0, duration
    if isinstance(raw, dict):
        start, end = _float(raw.get("start")), _float(raw.get("end"))
    elif isinstance(raw, (list, tuple)) and len(raw) == 2:
        start, end = _float(raw[0]), _float(raw[1])
    else:
        raise ValueError(f"line {lineno}: window must be {{start,end}} or [start,end]")
    if start is None or end is None:
        raise ValueError(f"line {lineno}: window start/end must be finite")
    if start < 0 or end <= start:
        raise ValueError(f"line {lineno}: invalid window [{start}, {end}]")
    if end > duration + WINDOW_TOLERANCE:
        raise ValueError(
            f"line {lineno}: window end {end:.3f}s exceeds recording duration "
            f"{duration:.3f}s (tolerance {WINDOW_TOLERANCE}s)"
        )
    return start, min(end, duration)


def _parse_diagnostics(raw: dict | None, top: dict) -> Diagnostics:
    raw = raw or {}
    status = str(raw.get("api_status") or top.get("status") or "")
    refused = raw.get("refused")
    if refused is not None:
        refused = bool(refused)
    return Diagnostics(
        api_status=status,
        refused=refused,
        finish_reason=str(raw.get("finish_reason") or ""),
        generated_tokens=_int(raw.get("generated_tokens")),
        max_new_tokens=_int(raw.get("max_new_tokens")),
        invalid_timeline_count=_int(raw.get("invalid_timeline_count")) or 0,
        protocol_incomplete=bool(raw.get("protocol_incomplete") or False),
        language=raw.get("language"),
        language_mismatch=(None if raw.get("language_mismatch") is None
                           else bool(raw.get("language_mismatch"))),
        soft_degradation=(None if raw.get("soft_degradation") is None
                          else bool(raw.get("soft_degradation"))),
        exclude_reason=(None if raw.get("exclude_reason") is None
                        else str(raw.get("exclude_reason"))),
    )


def _parse_segments(raw_segments, lineno: int) -> tuple[list[Segment], int, int]:
    if raw_segments is None:
        return [], 0, 0
    if not isinstance(raw_segments, list):
        raise ValueError(f"line {lineno}: segments must be a list")
    segments: list[Segment] = []
    invalid = 0
    missing_speaker = 0
    for index, item in enumerate(raw_segments):
        if not isinstance(item, dict):
            invalid += 1
            segments.append(Segment(None, None, "", "", False,
                                    f"segments[{index}] is not an object"))
            continue
        start = _float(item.get("start"))
        end = _float(item.get("end"))
        speaker = str(item.get("speaker") or "").strip()
        text = str(item.get("text") or "")
        valid = True
        reason = ""
        if start is None or end is None:
            valid, reason = False, "non-finite timestamp"
        elif end < start:
            valid, reason = False, "end < start"
        elif start < 0:
            valid, reason = False, "negative start"
        if not valid:
            invalid += 1
        if valid and not speaker and normalize_text(text):
            missing_speaker += 1
        segments.append(Segment(start, end, speaker, text, valid, reason))
    return segments, invalid, missing_speaker


def _parse_diarization(raw, lineno: int) -> list[dict] | None:
    if raw is None:
        return None
    if not isinstance(raw, list):
        raise ValueError(f"line {lineno}: diarization must be a list or null")
    out: list[dict] = []
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            raise ValueError(f"line {lineno}: diarization[{index}] is not an object")
        start, end = _float(item.get("start")), _float(item.get("end"))
        speaker = str(item.get("speaker") or "").strip()
        if start is None or end is None or end <= start or start < 0 or not speaker:
            raise ValueError(f"line {lineno}: invalid diarization[{index}]")
        out.append({"start": start, "end": end, "speaker": speaker})
    return out


def load_predictions(path: str | Path, records: list[dict]) -> tuple[list[PredictionUnit], str]:
    """Load and validate a prediction JSONL. Returns ``(units, system_name)``."""
    alias_index = build_alias_index(records)
    units: list[PredictionUnit] = []
    seen_ids: set[str] = set()
    system = ""
    with open(path, encoding="utf-8") as f:
        for lineno, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                raw = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path}:{lineno}: invalid JSON ({exc})") from exc
            if not isinstance(raw, dict):
                raise ValueError(f"{path}:{lineno}: expected a JSON object")
            recording_id = raw.get("recording_id") or raw.get("key")
            if not recording_id:
                raise ValueError(f"{path}:{lineno}: missing recording_id")
            try:
                record = resolve_record(str(recording_id), alias_index)
            except KeyError as exc:
                raise ValueError(f"{path}:{lineno}: {exc}") from exc

            unit_id = str(raw.get("unit_id") or raw.get("recording_id") or record["key"])
            if any(ch.isspace() for ch in unit_id):
                raise ValueError(f"{path}:{lineno}: unit_id must not contain whitespace")
            if unit_id in seen_ids:
                raise ValueError(f"{path}:{lineno}: duplicate unit_id {unit_id!r}")
            seen_ids.add(unit_id)

            window_start, window_end = _parse_window(raw.get("window"), record, lineno)
            segments, computed_invalid, missing_speaker = _parse_segments(
                raw.get("segments"), lineno)
            diarization = _parse_diarization(raw.get("diarization"), lineno)
            diagnostics = _parse_diagnostics(raw.get("diagnostics"), raw)
            language = raw.get("language") or diagnostics.language
            system = system or str(raw.get("system") or "")

            unit = PredictionUnit(
                unit_id=unit_id,
                recording=record,
                window_start=window_start,
                window_end=window_end,
                segments=segments,
                diarization=diarization,
                language=language,
                raw_output=str(raw.get("raw_output") or ""),
                diagnostics=diagnostics,
                invalid_timeline=max(computed_invalid, diagnostics.invalid_timeline_count),
                missing_speaker=missing_speaker,
                system=str(raw.get("system") or ""),
                source_line=lineno,
            )
            if computed_invalid:
                unit.warnings.append(f"{computed_invalid} invalid segment timestamp(s)")
            units.append(unit)

    _check_window_overlap(units, path)
    return units, system


def _check_window_overlap(units: list[PredictionUnit], path: str | Path) -> None:
    by_recording: dict[str, list[PredictionUnit]] = {}
    for unit in units:
        by_recording.setdefault(unit.recording["key"], []).append(unit)
    for key, group in by_recording.items():
        group.sort(key=lambda u: (u.window_start, u.window_end))
        for prev, cur in zip(group, group[1:]):
            if cur.window_start < prev.window_end - 1e-9:
                raise ValueError(
                    f"{path}: overlapping units for {key!r}: "
                    f"{prev.unit_id} [{prev.window_start}, {prev.window_end}] and "
                    f"{cur.unit_id} [{cur.window_start}, {cur.window_end}]"
                )


def load_expected_units(path: str | Path, records: list[dict]) -> list[ExpectedUnit]:
    """Load a prepare-style units manifest as the expected unit set."""
    alias_index = build_alias_index(records)
    out: list[ExpectedUnit] = []
    seen: set[str] = set()
    with open(path, encoding="utf-8") as f:
        for lineno, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            raw = json.loads(line)
            recording_id = raw.get("recording_id") or raw.get("key")
            if not recording_id:
                raise ValueError(f"{path}:{lineno}: missing recording_id/key")
            record = resolve_record(str(recording_id), alias_index)
            unit_id = str(raw.get("unit_id") or record["key"])
            if any(ch.isspace() for ch in unit_id):
                raise ValueError(f"{path}:{lineno}: unit_id must not contain whitespace")
            if unit_id in seen:
                raise ValueError(f"{path}:{lineno}: duplicate unit_id {unit_id!r}")
            seen.add(unit_id)
            start, end = _parse_window(raw.get("window"), record, lineno)
            out.append(ExpectedUnit(unit_id, record, start, end))
    _check_expected_overlap(out, path)
    return out


def _check_expected_overlap(units: list[ExpectedUnit], path: str | Path) -> None:
    by_recording: dict[str, list[ExpectedUnit]] = {}
    for unit in units:
        by_recording.setdefault(unit.recording["key"], []).append(unit)
    for key, group in by_recording.items():
        group.sort(key=lambda u: (u.window_start, u.window_end))
        for prev, cur in zip(group, group[1:]):
            if cur.window_start < prev.window_end - 1e-9:
                raise ValueError(
                    f"{path}: overlapping expected units for {key!r}: "
                    f"{prev.unit_id} and {cur.unit_id}"
                )
