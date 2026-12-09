#!/usr/bin/env python3
"""Regenerate ``msbench_eval/data/recordings.jsonl``.

Official measurements and condition codes come from HF metadata. Source IDs,
durations, language, scenario, device and acoustic difficulty are retained from
the bundled recording context because the official JSON does not include them.

Usage:
    python tools/build_recordings_manifest.py                 # fetch from HF
    python tools/build_recordings_manifest.py --source ../benchmark/metadata.json
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from msbench_eval.data import DEFAULT_RECORDINGS, load_records, merge_hf_metadata

DEFAULT_URL = ("https://huggingface.co/datasets/ASLP-lab/MS-Bench/resolve/main/"
               "metadata/metadata.json")
OUT = DEFAULT_RECORDINGS


def load_source(source: Path | None, url: str) -> list[dict]:
    if source is not None:
        text = Path(source).read_text(encoding="utf-8")
    else:
        with urllib.request.urlopen(url, timeout=60) as response:
            text = response.read().decode("utf-8")
    rows = json.loads(text)
    if not rows:
        raise SystemExit("source metadata is empty")
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", type=Path, default=None,
                        help="local official metadata.json (default: fetch from HF)")
    parser.add_argument("--mapping", type=Path, default=DEFAULT_RECORDINGS,
                        help="existing JSONL recording context for fields absent from HF metadata")
    parser.add_argument("--url", default=DEFAULT_URL)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()

    manifest = merge_hf_metadata(load_source(args.source, args.url), load_records(args.mapping))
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
