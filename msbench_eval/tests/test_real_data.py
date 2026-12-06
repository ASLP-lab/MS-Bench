import json
from pathlib import Path

import pytest
import soundfile as sf

from msbench_eval.chunking import ChunkParams, plan_chunks, verify_chunks
from msbench_eval.cli import main
from msbench_eval.data import DataDir, load_records
from msbench_eval.textgrid import read_intervals


def test_s01_chunk_count_and_invariants(real_data_dir: Path):
    audio = real_data_dir / "wav" / "S01.wav"
    textgrid = real_data_dir / "textGrid" / "S01.TextGrid"
    intervals = [(iv.start, iv.end) for iv in read_intervals(textgrid)]
    duration = float(sf.info(audio).duration)
    params = ChunkParams(max_duration=300)
    chunks = plan_chunks(duration, intervals, 16000, params)
    assert len(chunks) == 33
    assert sum(1 for c in chunks if c.forced) == 0
    assert verify_chunks(chunks, intervals, duration, 16000, params) == []


def test_identity_score_on_two_recordings(real_data_dir: Path, tmp_path: Path):
    records = load_records()
    picked = sorted([r for r in records if 30 <= r["duration_seconds"] <= 600],
                    key=lambda r: r["duration_seconds"])[:2]
    data = DataDir(real_data_dir)
    pred_path = tmp_path / "identity.jsonl"
    with pred_path.open("w", encoding="utf-8") as f:
        for record in picked:
            intervals = read_intervals(data.textgrid_path(record))
            segments, diarization = [], []
            for iv in intervals:
                segments.append({"start": iv.start, "end": iv.end,
                                 "speaker": iv.tier, "text": iv.text})
                diarization.append({"start": iv.start, "end": iv.end,
                                    "speaker": iv.tier})
            f.write(json.dumps({
                "recording_id": record["recording_id"],
                "unit_id": record["key"],
                "language": record["language"],
                "segments": segments,
                "diarization": diarization,
            }, ensure_ascii=False) + "\n")

    out = tmp_path / "results"
    assert main([
        "score", "--predictions", str(pred_path),
        "--data-dir", str(real_data_dir), "--out", str(out),
    ]) == 0
    overall = json.loads((out / "overall.json").read_text(encoding="utf-8"))
    for metric in ("wer", "cpwer", "tcpwer", "der"):
        assert overall[metric] == pytest.approx(0.0, abs=1e-12)
    assert overall["scored_units"] == 2
    assert overall["excluded_units"] == 0
