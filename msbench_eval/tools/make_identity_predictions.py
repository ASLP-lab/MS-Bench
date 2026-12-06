#!/usr/bin/env python3
"""Generate reference-derived predictions (useful for smoke tests).

The output should score 0 for WER/cpWER/tcpWER/DER when speaker IDs are
permuted (DER is permutation invariant through optimal speaker mapping).
Tag-only reference intervals are emitted through the explicit ``diarization``
field so DER sees the full reference timeline.

Examples:
    # whole recordings
    python tools/make_identity_predictions.py --data-dir DATA --out pred.jsonl \
        --keys S01 --permute-speakers

    # one prediction per prepared chunk
    python tools/make_identity_predictions.py --data-dir DATA --out pred.jsonl \
        --units chunks/units.jsonl --permute-speakers
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from msbench_eval.data import DataDir, build_alias_index, load_records, resolve_record  # noqa: E402
from msbench_eval.textgrid import read_intervals  # noqa: E402


def permutation(tiers: list[str]) -> dict[str, str]:
    ordered = sorted(set(tiers))
    if len(ordered) <= 1:
        return {tier: tier for tier in ordered}
    labels = [f"spk_{i + 1:02d}" for i in range(len(ordered))]
    return dict(zip(ordered, labels[::-1]))


def record_segments(intervals, window, mapping):
    start, end = window
    segments, diarization = [], []
    for iv in intervals:
        a, b = max(iv.start, start), min(iv.end, end)
        if b <= a:
            continue
        a -= start
        b -= start
        speaker = mapping.get(iv.tier, iv.tier)
        diarization.append({"start": round(a, 6), "end": round(b, 6), "speaker": speaker})
        segments.append({"start": round(a, 6), "end": round(b, 6),
                         "speaker": speaker, "text": iv.text})
    return segments, diarization


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data-dir", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--recordings-manifest", default=None)
    parser.add_argument("--keys", default=None)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--units", default=None,
                        help="prepare-style units.jsonl; emit one prediction per unit")
    parser.add_argument("--permute-speakers", action="store_true")
    args = parser.parse_args()

    records = load_records(args.recordings_manifest)
    data = DataDir(args.data_dir)
    by_key = {row["key"]: row for row in records}

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with out.open("w", encoding="utf-8") as f:
        if args.units:
            rows = [json.loads(line) for line in open(args.units, encoding="utf-8")
                    if line.strip()]
            if args.limit:
                rows = rows[: args.limit]
            for row in rows:
                record = by_key[row["key"]]
                intervals = read_intervals(data.textgrid_path(record))
                tiers = [iv.tier for iv in intervals]
                mapping = permutation(tiers) if args.permute_speakers else {}
                window = (float(row["window"]["start"]), float(row["window"]["end"]))
                segments, diarization = record_segments(intervals, window, mapping)
                payload = {
                    "schema_version": "1.0",
                    "system": "IdentityReference",
                    "recording_id": record["recording_id"],
                    "unit_id": row["unit_id"],
                    "window": {"start": window[0], "end": window[1]},
                    "language": record["language"],
                    "segments": segments,
                    "diarization": diarization,
                }
                f.write(json.dumps(payload, ensure_ascii=False) + "\n")
                count += 1
        else:
            keys = ([k.strip() for k in args.keys.split(",") if k.strip()]
                    if args.keys else None)
            index = build_alias_index(records)
            selected = [resolve_record(k, index) for k in keys] if keys else records
            if args.limit:
                selected = selected[: args.limit]
            for record in selected:
                intervals = read_intervals(data.textgrid_path(record))
                tiers = [iv.tier for iv in intervals]
                mapping = permutation(tiers) if args.permute_speakers else {}
                window = (0.0, float(record["duration_seconds"]))
                segments, diarization = record_segments(intervals, window, mapping)
                payload = {
                    "schema_version": "1.0",
                    "system": "IdentityReference",
                    "recording_id": record["recording_id"],
                    "unit_id": record["key"],
                    "language": record["language"],
                    "segments": segments,
                    "diarization": diarization,
                }
                f.write(json.dumps(payload, ensure_ascii=False) + "\n")
                count += 1

    print(f"wrote {count} prediction unit(s) -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
