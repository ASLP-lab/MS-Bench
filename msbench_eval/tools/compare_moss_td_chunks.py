#!/usr/bin/env python3
"""Compare our silence-aware chunker with MOSS-TD's actual inference windows.

MOSS-TD processed whole recordings whenever possible; only chime6 S01 (2.65 h)
was split.  This tool checks, for every MOSS-TD unit:

- whether unsplit recordings are also one chunk for us;
- whether each MOSS-TD interior cut lies in a reference-silence gap;
- whether our chunker, given the *same target time*, lands in the same
  silence gap (and how far the timestamp is);
- what our chunker does with the stated 90-minute limit (default).

It writes a JSON summary and a per-recording CSV.  It only reads files; it
does not run any model.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import soundfile as sf  # noqa: E402

from msbench_eval.chunking import (ChunkParams, drop_short_silent_tail,  # noqa: E402
                                   plan_chunks, silence_gaps, union_intervals)
from msbench_eval.data import DataDir, build_alias_index, load_records, resolve_record  # noqa: E402
from msbench_eval.textgrid import read_intervals  # noqa: E402

DEFAULT_RESULTS = "/home/work_nfs13/cjhe/MultiSpeaker-ASR-bench/100_results/MOSS-Transcribe-Diarize"
DEFAULT_DATA = "/home/work_nfs13/cjhe/MultiSpeaker-ASR-bench/huggingface_release/MS-Bench"


@dataclass
class MossUnit:
    unit_id: str
    recording_id: str
    start: float | None
    end: float | None
    source_audio: str


def load_moss_units(results_root: Path) -> list[MossUnit]:
    manifest = results_root / "result_manifest.csv"
    rows = list(csv.DictReader(open(manifest, encoding="utf-8-sig")))
    units: list[MossUnit] = []
    for row in rows:
        dests = [d.strip() for d in (row.get("destination_result") or "").split(";") if d.strip()]
        for dest in dests:
            data = json.loads(Path(dest).read_text(encoding="utf-8"))
            if len(dests) > 1:
                unit_id = f"{row['source_dataset']}::{Path(dest).stem}"
                start = float(data["chunk_start"])
                end = float(data["chunk_end"])
            else:
                unit_id = row["audio_id"]
                start = end = None
            units.append(MossUnit(unit_id, row["audio_id"], start, end,
                                  row.get("audio_path", "")))
    return units


def gap_of(gaps, cut: float):
    for index, (start, end) in enumerate(gaps):
        if start - 1e-9 < cut < end + 1e-9:
            return index, (start, end)
    return None, None


def our_windows(chunks) -> list[tuple[float, float]]:
    return [(c.start, c.end) for c in chunks]


def compare_recording(record, moss_units, intervals, duration, gaps, params,
                      sample_rate: int):
    chunks = plan_chunks(duration, intervals, sample_rate, params)
    chunks, dropped = drop_short_silent_tail(chunks, intervals,
                                             params.min_chunk_duration)
    our = our_windows(chunks)
    tolerance = max(1.0 / sample_rate, 1e-3)
    split = any(u.start is not None for u in moss_units)
    row = {
        "recording_id": record["recording_id"],
        "hf_duration": round(duration, 6),
        "n_moss_units": len(moss_units),
        "n_our_chunks": len(our),
        "moss_split": int(split),
        "our_windows": json.dumps([[round(a, 6), round(b, 6)] for a, b in our]),
        "moss_windows": json.dumps([
            [0.0, round(duration, 6)] if u.start is None
            else [round(u.start, 6), round(u.end, 6)]
            for u in moss_units
        ]),
        "unsplit_match": "",
        "moss_cut_in_silence": "",
        "same_gap_at_default": "",
        "same_gap_at_moss_target": "",
        "target_cut_delta": "",
        "target_windows": "",
    }

    if not split:
        # One full-recording unit; allow sub-millisecond sample quantization.
        row["unsplit_match"] = int(
            len(our) == 1
            and abs(our[0][0]) < tolerance
            and abs(our[0][1] - duration) <= tolerance
        )
        return row, []

    moss_bounds = [u.start for u in moss_units[1:]]
    details = []
    for boundary in moss_bounds:
        gi, gap = gap_of(gaps, boundary)
        cuts = [b for _, b in our[:-1]]
        nearest = min(cuts, key=lambda c: abs(c - boundary)) if cuts else None
        nearest_gap = gap_of(gaps, nearest)[1] if nearest is not None else None
        same_gap_default = int(gap is not None and nearest_gap == gap)

        params_target = ChunkParams(
            max_duration=boundary,
            min_silence=params.min_silence,
            search_window=params.search_window,
            boundary_margin=params.boundary_margin,
            min_chunk_duration=params.min_chunk_duration,
        )
        target_chunks = plan_chunks(duration, intervals, sample_rate, params_target)
        target_chunks, _ = drop_short_silent_tail(
            target_chunks, intervals, params_target.min_chunk_duration)
        target_cuts = [c.end for c in target_chunks[:-1]]
        target_cut = min(target_cuts, key=lambda c: abs(c - boundary)) if target_cuts else None
        target_gap = gap_of(gaps, target_cut)[1] if target_cut is not None else None
        same_gap_target = int(gap is not None and target_gap == gap)
        if target_cut is not None and target_cut > boundary + tolerance:
            same_gap_target = 0
        row["moss_cut_in_silence"] = int(gap is not None)
        row["same_gap_at_default"] = same_gap_default
        row["same_gap_at_moss_target"] = same_gap_target
        row["target_cut_delta"] = (round(target_cut - boundary, 6)
                                   if target_cut is not None else "")
        row["target_windows"] = json.dumps(
            [[round(a, 6), round(b, 6)] for a, b in our_windows(target_chunks)])
        details.append({
            "unit_id": next(u.unit_id for u in moss_units[1:]
                            if abs(u.start - boundary) < 1e-9),
            "recording_id": record["recording_id"],
            "boundary": boundary,
            "moss_gap": gap,
            "our_nearest_cut_default": nearest,
            "our_nearest_gap_default": nearest_gap,
            "our_target_cut": target_cut,
            "our_target_gap": target_gap,
            "same_gap_default": same_gap_default,
            "same_gap_target": same_gap_target,
            "target_cut_delta": row["target_cut_delta"],
        })
    return row, details


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--results-root", default=DEFAULT_RESULTS)
    parser.add_argument("--data-dir", default=DEFAULT_DATA)
    parser.add_argument("--max-duration", type=float, default=5400.0,
                        help="MOSS-TD's stated input limit (90 min)")
    parser.add_argument("--min-silence", type=float, default=0.1)
    parser.add_argument("--search-window", type=float, default=120.0)
    parser.add_argument("--boundary-margin", type=float, default=0.02)
    parser.add_argument("--min-chunk-duration", type=float, default=10.0)
    parser.add_argument("--json-out", default="/tmp/moss_chunk_compare.json")
    parser.add_argument("--csv-out", default="/tmp/moss_chunk_compare.csv")
    args = parser.parse_args()

    records = load_records()
    index = build_alias_index(records)
    data = DataDir(args.data_dir)
    params = ChunkParams(
        max_duration=args.max_duration,
        min_silence=args.min_silence,
        search_window=args.search_window,
        boundary_margin=args.boundary_margin,
        min_chunk_duration=args.min_chunk_duration,
    )

    moss_units = load_moss_units(Path(args.results_root))
    benchmark_ids = {record["recording_id"] for record in records}
    skipped = sorted({unit.recording_id for unit in moss_units
                      if unit.recording_id not in benchmark_ids})
    moss_units = [unit for unit in moss_units if unit.recording_id in benchmark_ids]
    by_recording: dict[str, list[MossUnit]] = {}
    for unit in moss_units:
        by_recording.setdefault(unit.recording_id, []).append(unit)

    rows, details = [], []
    for recording_id, units in sorted(by_recording.items()):
        record = resolve_record(recording_id, index)
        intervals = [(iv.start, iv.end) for iv in read_intervals(data.textgrid_path(record))]
        info = sf.info(str(data.audio_path(record)))
        duration, sample_rate = float(info.duration), int(info.samplerate)
        gaps = silence_gaps(union_intervals(intervals), duration)
        row, detail = compare_recording(record, units, intervals, duration, gaps,
                                        params, sample_rate)
        rows.append(row)
        details.extend(detail)

    summary = {
        "max_duration": args.max_duration,
        "recordings": len(rows),
        "moss_units": len(moss_units),
        "split_recordings": [r["recording_id"] for r in rows if r["moss_split"]],
        "unsplit_match": sum(int(r["unsplit_match"]) for r in rows if not r["moss_split"]),
        "unsplit_total": sum(1 for r in rows if not r["moss_split"]),
        "skipped_recordings": skipped,
        "split_details": details,
    }

    Path(args.json_out).write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
                                   encoding="utf-8")
    columns = ["recording_id", "hf_duration", "n_moss_units", "n_our_chunks",
               "moss_split", "unsplit_match", "moss_cut_in_silence",
               "same_gap_at_default", "same_gap_at_moss_target",
               "target_cut_delta", "moss_windows", "our_windows", "target_windows"]
    with open(args.csv_out, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)

    print(json.dumps({k: summary[k] for k in
                      ("recordings", "moss_units", "split_recordings",
                       "unsplit_match", "unsplit_total", "skipped_recordings")},
                     ensure_ascii=False, indent=2))
    for detail in details:
        print(json.dumps(detail, ensure_ascii=False, indent=2))
    print(f"wrote {args.json_out} and {args.csv_out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
