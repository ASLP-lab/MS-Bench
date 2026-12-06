#!/usr/bin/env python3
"""Regenerate ``msbench_eval/data/recordings.jsonl``.

The canonical manifest is derived from the MS-Bench GitHub
``benchmark/metadata.jsonl``.  The HF release drops the dataset prefix from
file names and renames the two Real-TSE source labels
(``中国人__ -> Chinese__``, ``外国人__ -> English__``), so we recompute the
HF key and verify it is unique.

Usage:
    python tools/build_recordings_manifest.py                 # fetch from GitHub
    python tools/build_recordings_manifest.py --source path/to/metadata.jsonl
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from pathlib import Path

DEFAULT_URL = ("https://raw.githubusercontent.com/ASLP-lab/MS-Bench/main/"
               "benchmark/metadata.jsonl")
OUT = Path(__file__).resolve().parents[1] / "msbench_eval" / "data" / "recordings.jsonl"

FIELDS = [
    "recording_id", "source_dataset", "language", "scenario", "recording_device",
    "duration_seconds", "num_speakers", "overlap_ratio",
    "speaker_similarity_max", "speaker_switch_q25", "noise_difficulty",
    "conditions",
]


def hf_key(recording_id: str) -> str:
    suffix = recording_id.split("::", 1)[1]
    return suffix.replace("中国人__", "Chinese__").replace("外国人__", "English__")


def load_source(source: Path | None, url: str) -> list[dict]:
    if source is not None:
        text = Path(source).read_text(encoding="utf-8")
    else:
        with urllib.request.urlopen(url, timeout=60) as response:
            text = response.read().decode("utf-8")
    rows = [json.loads(line) for line in text.splitlines() if line.strip()]
    if not rows:
        raise SystemExit("source metadata is empty")
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", type=Path, default=None,
                        help="local benchmark/metadata.jsonl (default: fetch from GitHub)")
    parser.add_argument("--url", default=DEFAULT_URL)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()

    rows = load_source(args.source, args.url)
    manifest = []
    for row in rows:
        missing = [f for f in FIELDS if f not in row]
        if missing:
            raise SystemExit(f"{row.get('recording_id')}: missing fields {missing}")
        out = {f: row[f] for f in FIELDS}
        out["key"] = hf_key(row["recording_id"])
        manifest.append(out)

    keys = [r["key"] for r in manifest]
    if len(keys) != len(set(keys)):
        raise SystemExit("duplicate HF keys after renaming")
    ids = [r["recording_id"] for r in manifest]
    if len(ids) != len(set(ids)):
        raise SystemExit("duplicate recording_ids in source metadata")
    manifest.sort(key=lambda r: r["recording_id"])

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8") as f:
        for row in manifest:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    from collections import Counter
    print(f"wrote {len(manifest)} recordings -> {args.out}")
    print("datasets:", dict(Counter(r["source_dataset"] for r in manifest)))
    print("languages:", dict(Counter(r["language"] for r in manifest)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
