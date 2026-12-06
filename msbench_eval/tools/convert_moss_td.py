#!/usr/bin/env python3
"""Convert MOSS-TD's internal result files into the unified prediction JSONL.

This is an *adapter example* and an internal verification tool: it reads the
cjhe ``100_results/MOSS-Transcribe-Diarize`` manifest + JSON outputs and emits
one prediction per inference unit plus a matching expected-units manifest.

Speaker labels are unit-local; chunk windows come from ``chunk_start`` /
``chunk_end``.  The raw model text is preserved in ``raw_output`` so repetition
detection sees what the model actually generated.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from msbench_eval.data import build_alias_index, load_records, resolve_record  # noqa: E402

DEFAULT_RESULTS = "/home/work_nfs13/cjhe/MultiSpeaker-ASR-bench/100_results/MOSS-Transcribe-Diarize"


def _float(value):
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def invalid_timeline_count(segments) -> int:
    """Count ``end < start`` segments (the v2 raw_bad_timeline rule)."""
    count = 0
    for seg in segments or []:
        start, end = _float(seg.get("start")), _float(seg.get("end"))
        if start is None or end is None:
            continue
        if end < start - 1e-9:
            count += 1
    return count


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--results-root", default=DEFAULT_RESULTS)
    parser.add_argument("--recordings-manifest", default=None)
    parser.add_argument("--predictions-out", default="/tmp/moss_td_predictions.jsonl")
    parser.add_argument("--units-out", default="/tmp/moss_td_units.jsonl")
    parser.add_argument("--declare-language", action="store_true",
                        help="also write the reference language into each prediction")
    args = parser.parse_args()

    results_root = Path(args.results_root)
    records = load_records(args.recordings_manifest)
    index = build_alias_index(records)
    manifest = results_root / "result_manifest.csv"
    rows = list(csv.DictReader(open(manifest, encoding="utf-8-sig")))

    n_units = 0
    n_skipped = 0
    with open(args.predictions_out, "w", encoding="utf-8") as pred_f, \
            open(args.units_out, "w", encoding="utf-8") as unit_f:
        for row in rows:
            try:
                record = resolve_record(row["audio_id"], index)
            except KeyError:
                n_skipped += 1
                continue
            dests = [d.strip() for d in (row.get("destination_result") or "").split(";")
                     if d.strip()]
            for dest in dests:
                path = Path(dest)
                data = json.loads(path.read_text(encoding="utf-8"))
                split = len(dests) > 1
                unit_id = (f"{row['source_dataset']}::{path.stem}" if split
                           else row["audio_id"])
                segments = sorted(data.get("segments") or [],
                                  key=lambda s: (_float(s.get("start")) or 0.0,
                                                 _float(s.get("end")) or 0.0))
                payload = {
                    "schema_version": "1.0",
                    "system": "MOSS-Transcribe-Diarize",
                    "recording_id": row["audio_id"],
                    "unit_id": unit_id,
                    "segments": segments,
                    "raw_output": str(data.get("text") or ""),
                    "diagnostics": {
                        "api_status": str(row.get("result_status") or data.get("status") or ""),
                        "finish_reason": str(data.get("finish_reason")
                                              or row.get("finish_reason") or ""),
                        "generated_tokens": data.get("generated_tokens"),
                        "max_new_tokens": data.get("max_new_tokens"),
                        "invalid_timeline_count": invalid_timeline_count(segments),
                        "protocol_incomplete": False,
                    },
                }
                if split:
                    window = {"start": float(data["chunk_start"]),
                              "end": float(data["chunk_end"])}
                    payload["window"] = window
                if args.declare_language:
                    payload["language"] = record["language"]
                pred_f.write(json.dumps(payload, ensure_ascii=False) + "\n")

                unit = {"unit_id": unit_id, "recording_id": row["audio_id"]}
                if split:
                    unit["window"] = payload["window"]
                unit_f.write(json.dumps(unit, ensure_ascii=False) + "\n")
                n_units += 1

    print(f"wrote {n_units} prediction units -> {args.predictions_out}")
    print(f"wrote {n_units} expected units -> {args.units_out}")
    if n_skipped:
        print(f"skipped {n_skipped} manifest row(s) outside the benchmark manifest")
    return 0


if __name__ == "__main__":
    sys.exit(main())
