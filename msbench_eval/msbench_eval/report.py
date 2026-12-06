"""Result tables: overall JSON, per-unit/recording/dataset/condition CSVs, summary."""
from __future__ import annotations

import csv
import json
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from .metrics import MetricsResult
from .units import Verdict

TEXT_METRICS = ("wer", "cpwer", "tcpwer")

UNIT_COLUMNS = [
    "unit_id", "recording_id", "key", "source_dataset", "window_start", "window_end",
    "duration", "decision", "kind", "detail", "ref_language", "hyp_language",
    "missing", "wer", "cpwer", "tcpwer", "der",
    "wer_errors", "wer_length", "cpwer_errors", "cpwer_length",
    "tcpwer_errors", "tcpwer_length",
    "der_missed_speaker_time", "der_falarm_speaker_time",
    "der_speaker_error_time", "der_error_time", "der_scored_time",
    "ref_words", "ref_speech_seconds", "hyp_speech_seconds",
    "api_status", "finish_reason", "generated_tokens", "max_new_tokens",
    "invalid_timeline", "protocol_incomplete", "missing_speaker", "raw_len",
    "source_line",
]


@dataclass
class UnitMeta:
    unit_id: str
    recording: dict
    window_start: float
    window_end: float
    verdict: Verdict
    ref_speech_seconds: float = 0.0
    language: str | None = None
    missing: bool = False
    diagnostics: dict = field(default_factory=dict)
    raw_len: int = 0
    source_line: int = 0


@dataclass
class ReportInput:
    out_dir: Path
    system: str
    records: list[dict]
    units: list[UnitMeta]
    metrics: MetricsResult
    total_ref_speech_seconds: float
    data_version: str = ""


def _float_or_none(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _aggregate(rows: list[dict]) -> dict[str, float | None]:
    out: dict[str, float | None] = {}
    for metric in TEXT_METRICS:
        pairs = [(r.get(f"{metric}_errors"), r.get(f"{metric}_length"))
                 for r in rows if r.get(f"{metric}_length") is not None]
        errors = sum(float(e) for e, _ in pairs)
        length = sum(float(n) for _, n in pairs)
        out[metric] = (errors / length) if length else None
    der_rows = [r for r in rows if r.get("der_scored_speaker_time") is not None]
    der_err = sum(
        float(r.get("der_missed_speaker_time") or 0)
        + float(r.get("der_falarm_speaker_time") or 0)
        + float(r.get("der_speaker_error_time") or 0)
        for r in der_rows
    )
    der_len = sum(float(r.get("der_scored_speaker_time") or 0) for r in der_rows)
    out["der"] = (der_err / der_len) if der_len else None
    return out


def _unit_row(meta: UnitMeta, metrics: MetricsResult) -> dict:
    per_unit = metrics.per_unit.get(meta.unit_id, {})
    rec = meta.recording
    diag = meta.diagnostics
    der_error_time = None
    if per_unit.get("der_scored_speaker_time") is not None:
        der_error_time = (
            float(per_unit.get("der_missed_speaker_time") or 0)
            + float(per_unit.get("der_falarm_speaker_time") or 0)
            + float(per_unit.get("der_speaker_error_time") or 0)
        )
    row = {
        "unit_id": meta.unit_id,
        "recording_id": rec["recording_id"],
        "key": rec["key"],
        "source_dataset": rec["source_dataset"],
        "window_start": round(meta.window_start, 6),
        "window_end": round(meta.window_end, 6),
        "duration": round(meta.window_end - meta.window_start, 6),
        "decision": "excluded" if meta.verdict.excluded else "kept",
        "kind": meta.verdict.kind,
        "detail": meta.verdict.detail,
        "ref_language": rec.get("language", ""),
        "hyp_language": meta.language or "",
        "missing": int(meta.missing),
        "wer": per_unit.get("wer_error_rate"),
        "cpwer": per_unit.get("cpwer_error_rate"),
        "tcpwer": per_unit.get("tcpwer_error_rate"),
        "der": per_unit.get("der_error_rate"),
        "der_error_time": der_error_time,
        "der_scored_time": per_unit.get("der_scored_speaker_time"),
        "ref_words": per_unit.get("ref_words", 0),
        "ref_speech_seconds": round(meta.ref_speech_seconds, 6),
        "hyp_speech_seconds": per_unit.get("hyp_speech_seconds"),
        "api_status": diag.get("api_status", ""),
        "finish_reason": diag.get("finish_reason", ""),
        "generated_tokens": diag.get("generated_tokens"),
        "max_new_tokens": diag.get("max_new_tokens"),
        "invalid_timeline": diag.get("invalid_timeline", 0),
        "protocol_incomplete": diag.get("protocol_incomplete", False),
        "missing_speaker": diag.get("missing_speaker", 0),
        "raw_len": meta.raw_len,
        "source_line": meta.source_line,
    }
    for key in ("wer_errors", "wer_length", "cpwer_errors", "cpwer_length",
                "tcpwer_errors", "tcpwer_length",
                "der_missed_speaker_time", "der_falarm_speaker_time",
                "der_speaker_error_time", "der_scored_speaker_time"):
        row[key] = per_unit.get(key)
    return row


def _write_csv(path: Path, columns: list[str], rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _pct(value: float | None) -> str:
    return "—" if value is None else f"{value * 100:.2f}"


def leaderboard_row(system: str, overall: dict) -> str:
    """Paper-style Markdown row."""
    return (f"| {system} | {_pct(overall.get('der'))} | {_pct(overall.get('cpwer'))} | "
            f"{_pct(overall.get('tcpwer'))} | {_pct(overall.get('wer'))} | "
            f"{overall.get('excluded_units', 0)} | "
            f"{overall.get('soft_degradation_units', 0)} |")


def write_outputs(report: ReportInput) -> dict:
    """Write all result artifacts and return ``overall``."""
    out_dir = Path(report.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    metrics = report.metrics

    unit_rows = [_unit_row(meta, metrics) for meta in report.units]

    # Per-recording aggregation
    grouped_rec: dict[str, list[dict]] = defaultdict(list)
    for row in unit_rows:
        grouped_rec[row["recording_id"]].append(row)
    per_recording: list[dict] = []
    for recording_id, rows in sorted(grouped_rec.items()):
        agg = _aggregate(rows)
        rec = rows[0]
        per_recording.append({
            "recording_id": recording_id,
            "key": rec["key"],
            "source_dataset": rec["source_dataset"],
            "n_units": len(rows),
            "n_excluded": sum(1 for r in rows if r["decision"] == "excluded"),
            "n_soft": sum(1 for r in rows if r["kind"] == "soft_degenerate"),
            "n_scored": sum(1 for r in rows if r["decision"] == "kept"),
            "ref_words": sum(int(r["ref_words"] or 0) for r in rows),
            "ref_speech_seconds": round(sum(float(r["ref_speech_seconds"] or 0) for r in rows), 6),
            **agg,
        })

    # Per-dataset
    grouped_ds: dict[str, list[dict]] = defaultdict(list)
    for row in unit_rows:
        grouped_ds[row["source_dataset"]].append(row)
    per_dataset: list[dict] = []
    for dataset, rows in sorted(grouped_ds.items()):
        agg = _aggregate(rows)
        per_dataset.append({
            "source_dataset": dataset,
            "n_recordings": len({r["recording_id"] for r in rows}),
            "n_units": len(rows),
            "n_excluded": sum(1 for r in rows if r["decision"] == "excluded"),
            "n_soft": sum(1 for r in rows if r["kind"] == "soft_degenerate"),
            **agg,
        })

    # Per-condition (each recording contributes to one tier per axis)
    rec_conditions = {r["recording_id"]: r.get("conditions", {}) for r in report.records}
    per_condition: list[dict] = []
    for axis in ("P", "O", "S", "T", "N"):
        grouped: dict[str, list[dict]] = defaultdict(list)
        for row in unit_rows:
            tier = rec_conditions.get(row["recording_id"], {}).get(axis, "")
            if tier:
                grouped[tier].append(row)
        for tier, rows in sorted(grouped.items()):
            agg = _aggregate(rows)
            per_condition.append({
                "axis": axis,
                "tier": tier,
                "n_recordings": len({r["recording_id"] for r in rows}),
                "n_units": len(rows),
                "n_excluded": sum(1 for r in rows if r["decision"] == "excluded"),
                "n_soft": sum(1 for r in rows if r["kind"] == "soft_degenerate"),
                **agg,
            })

    # Overall counts.  Coverage only counts units the system actually attempted
    # (missing expected units are accounted as excluded, but not covered).
    kind_counts: dict[str, int] = defaultdict(int)
    for row in unit_rows:
        kind_counts[row["kind"]] += 1
    excluded_units = sum(1 for row in unit_rows if row["decision"] == "excluded")
    soft_units = sum(1 for row in unit_rows if row["kind"] == "soft_degenerate")
    scored_units = sum(1 for row in unit_rows if row["decision"] == "kept")
    attempted_rows = [row for row in unit_rows if not row["missing"]]
    covered_recordings = len({row["recording_id"] for row in attempted_rows})
    covered_speech = sum(float(row["ref_speech_seconds"] or 0) for row in attempted_rows)

    overall = {
        "schema_version": "1.0",
        "system": report.system,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "data_version": report.data_version,
        **{metric: metrics.overall.get(metric) for metric in TEXT_METRICS + ("der",)},
        "excluded_units": excluded_units,
        "soft_degradation_units": soft_units,
        "scored_units": scored_units,
        "total_units": len(unit_rows),
        "kind_counts": dict(sorted(kind_counts.items())),
        "coverage": {
            "recordings": {"covered": covered_recordings, "total": len(report.records)},
            "reference_speech_seconds": {
                "covered": round(covered_speech, 6),
                "total": round(report.total_ref_speech_seconds, 6),
            },
        },
        "metric_units": {
            "wer": metrics.counts.get("wer_units", 0),
            "cpwer": metrics.counts.get("cpwer_units", 0),
            "tcpwer": metrics.counts.get("tcpwer_units", 0),
            "der": metrics.counts.get("der_units_scored", 0),
        },
        "der_units_scored": metrics.counts.get("der_units_scored", 0),
        "der_skipped_units": metrics.counts.get("der_skipped_units", 0),
        "ref_empty_units": metrics.counts.get("ref_empty_units", 0),
        "hyp_empty_units": metrics.counts.get("hyp_empty_units", 0),
    }

    (out_dir / "overall.json").write_text(
        json.dumps(overall, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    _write_csv(out_dir / "per_unit.csv", UNIT_COLUMNS, unit_rows)
    _write_csv(out_dir / "per_recording.csv", [
        "recording_id", "key", "source_dataset", "n_units", "n_excluded", "n_soft",
        "n_scored", "wer", "cpwer", "tcpwer", "der", "ref_words",
        "ref_speech_seconds",
    ], per_recording)
    _write_csv(out_dir / "per_dataset.csv", [
        "source_dataset", "n_recordings", "n_units", "n_excluded", "n_soft",
        "wer", "cpwer", "tcpwer", "der",
    ], per_dataset)
    _write_csv(out_dir / "per_condition.csv", [
        "axis", "tier", "n_recordings", "n_units", "n_excluded", "n_soft",
        "wer", "cpwer", "tcpwer", "der",
    ], per_condition)
    _write_csv(out_dir / "exclusions.csv", [
        "unit_id", "recording_id", "source_dataset", "decision", "kind", "detail",
        "ref_language", "hyp_language", "api_status", "finish_reason",
        "generated_tokens", "max_new_tokens", "invalid_timeline",
        "protocol_incomplete", "missing_speaker", "raw_len", "source_line",
    ], unit_rows)

    summary = _summary_markdown(report, overall)
    (out_dir / "summary.md").write_text(summary, encoding="utf-8")
    return overall


def _summary_markdown(report: ReportInput, overall: dict) -> str:
    lines = [
        f"# MS-Bench evaluation — {report.system}",
        "",
        "| Metric | Value |",
        "|---|---:|",
        f"| DER | {_pct(overall['der'])} |",
        f"| cpWER | {_pct(overall['cpwer'])} |",
        f"| tcpWER | {_pct(overall['tcpwer'])} |",
        f"| WER | {_pct(overall['wer'])} |",
        "",
        "| Unit accounting | Count |",
        "|---|---:|",
        f"| Scored units | {overall['scored_units']} |",
        f"| Excluded units | {overall['excluded_units']} |",
        f"| Soft-degradation units | {overall['soft_degradation_units']} |",
        f"| Total units | {overall['total_units']} |",
        "",
        f"Coverage: {overall['coverage']['recordings']['covered']}/"
        f"{overall['coverage']['recordings']['total']} recordings; "
        f"{overall['coverage']['reference_speech_seconds']['covered'] / 3600:.2f} h / "
        f"{overall['coverage']['reference_speech_seconds']['total'] / 3600:.2f} h "
        "reference speech covered.",
        "",
        "## Excluded / soft-degradation breakdown",
        "",
        "| Kind | Count |",
        "|---|---:|",
    ]
    for kind, count in overall["kind_counts"].items():
        lines.append(f"| {kind} | {count} |")
    lines += [
        "",
        "## Leaderboard row",
        "",
        "| System | DER | cpWER | tcpWER | WER | Excluded | Soft Deg. |",
        "|---|---:|---:|---:|---:|---:|---:|",
        leaderboard_row(report.system, overall),
        "",
    ]
    return "\n".join(lines)
