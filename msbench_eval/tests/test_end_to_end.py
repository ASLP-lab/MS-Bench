import json
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from conftest import make_textgrid
from msbench_eval.cli import main
from msbench_eval.textgrid import read_intervals

SR = 16000
DURATION = 20.0
SPEECH = [(0.0, 3.0, "spk_01", "你好"),
          (4.0, 7.0, "spk_02", "hello"),
          (10.0, 13.0, "spk_01", "世界")]


def build_dataset(root: Path) -> Path:
    (root / "wav").mkdir(parents=True)
    (root / "textGrid").mkdir(parents=True)
    t = np.arange(int(DURATION * SR)) / SR
    wav = np.zeros_like(t)
    for start, end, _, _ in SPEECH:
        mask = (t >= start) & (t < end)
        wav[mask] = 0.1 * np.sin(2 * np.pi * 440 * t[mask])
    sf.write(root / "wav" / "r1.wav", wav, SR, subtype="PCM_16")
    make_textgrid(root / "textGrid" / "r1.TextGrid", {
        "spk_01": [(0.0, 3.0, "你好"), (10.0, 13.0, "世界")],
        "spk_02": [(4.0, 7.0, "hello")],
    }, xmax=DURATION)
    record = {
        "key": "r1",
        "recording_id": "synth::r1",
        "source_dataset": "synth",
        "language": "Chinese",
        "scenario": "Meeting",
        "recording_device": "synthetic",
        "duration_seconds": DURATION,
        "num_speakers": 2,
        "conditions": {"P": "P0", "O": "O0", "S": "S1", "T": "T1", "N": "N1"},
    }
    manifest = root / "recordings.jsonl"
    manifest.write_text(json.dumps(record, ensure_ascii=False) + "\n", encoding="utf-8")
    return manifest


def _predictions_for_units(root: Path, units_path: Path, out_path: Path) -> None:
    rows = [json.loads(line) for line in units_path.read_text(encoding="utf-8").splitlines()]
    intervals = read_intervals(root / "textGrid" / "r1.TextGrid")
    with out_path.open("w", encoding="utf-8") as f:
        for row in rows:
            start, end = row["window"]["start"], row["window"]["end"]
            segments, diarization = [], []
            for iv in intervals:
                a, b = max(iv.start, start), min(iv.end, end)
                if b <= a:
                    continue
                a -= start
                b -= start
                segments.append({"start": a, "end": b, "speaker": iv.tier, "text": iv.text})
                diarization.append({"start": a, "end": b, "speaker": iv.tier})
            payload = {
                "recording_id": "synth::r1",
                "unit_id": row["unit_id"],
                "window": row["window"],
                "language": "Chinese",
                "segments": segments,
                "diarization": diarization,
            }
            f.write(json.dumps(payload, ensure_ascii=False) + "\n")


def test_prepare_and_score_synthetic(tmp_path: Path):
    data = tmp_path / "data"
    manifest = build_dataset(data)
    chunks = tmp_path / "chunks"

    assert main([
        "prepare", "--data-dir", str(data), "--out", str(chunks),
        "--recordings-manifest", str(manifest),
        "--max-duration", "10", "--min-chunk-duration", "1",
        "--strict-silence",
    ]) == 0

    units = [json.loads(line) for line in
             (chunks / "units.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(units) == 2
    summary = json.loads((chunks / "prepare_summary.json").read_text(encoding="utf-8"))
    assert summary["num_dropped_tail_units"] == 1
    assert summary["num_forced_units"] == 0
    for unit in units:
        assert (chunks / unit["audio_path"]).is_file()
        assert unit["duration"] <= 10.0 + 1e-6

    preds = tmp_path / "preds.jsonl"
    _predictions_for_units(data, chunks / "units.jsonl", preds)
    results = tmp_path / "results"
    assert main([
        "score", "--predictions", str(preds), "--data-dir", str(data),
        "--out", str(results), "--recordings-manifest", str(manifest),
        "--expected-units", str(chunks / "units.jsonl"),
    ]) == 0

    overall = json.loads((results / "overall.json").read_text(encoding="utf-8"))
    for metric in ("wer", "cpwer", "tcpwer", "der"):
        assert overall[metric] == pytest.approx(0.0, abs=1e-12)
    assert overall["scored_units"] == 2
    assert overall["excluded_units"] == 0
    assert overall["coverage"]["recordings"] == {"covered": 1, "total": 1}
    for name in ("per_unit.csv", "per_recording.csv", "per_dataset.csv",
                 "per_condition.csv", "exclusions.csv", "summary.md"):
        assert (results / name).is_file()
