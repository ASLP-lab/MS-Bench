import json

import pytest

from msbench_eval.predictions import load_expected_units, load_predictions

RECORD = {
    "key": "r1",
    "recording_id": "d::r1",
    "source_dataset": "d",
    "language": "Chinese",
    "duration_seconds": 100.0,
    "num_speakers": 2,
    "conditions": {"P": "P0", "O": "O0", "S": "S1", "T": "T1", "N": "N1"},
}


def write(path, rows):
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n",
                    encoding="utf-8")


def unit(**overrides):
    base = {
        "recording_id": "d::r1",
        "unit_id": "u0",
        "segments": [{"start": 0.0, "end": 1.0, "speaker": "S1", "text": "你好"}],
    }
    base.update(overrides)
    return base


def test_load_valid_and_default_window(tmp_path):
    path = tmp_path / "p.jsonl"
    write(path, [unit()])
    units, system = load_predictions(path, [RECORD])
    assert len(units) == 1
    assert system == ""
    assert units[0].window_start == 0.0
    assert units[0].window_end == 100.0
    assert units[0].segments[0].speaker == "S1"


def test_invalid_timestamps_counted(tmp_path):
    path = tmp_path / "p.jsonl"
    write(path, [unit(segments=[{"start": 2.0, "end": 1.0, "speaker": "S1", "text": "x"}])])
    units, _ = load_predictions(path, [RECORD])
    assert units[0].invalid_timeline == 1
    assert units[0].segments[0].valid is False


def test_missing_speaker_counted(tmp_path):
    path = tmp_path / "p.jsonl"
    write(path, [unit(segments=[{"start": 0.0, "end": 1.0, "text": "x"}])])
    units, _ = load_predictions(path, [RECORD])
    assert units[0].missing_speaker == 1


def test_duplicate_id_and_overlap_rejected(tmp_path):
    path = tmp_path / "p.jsonl"
    write(path, [unit(), unit()])
    with pytest.raises(ValueError, match="duplicate unit_id"):
        load_predictions(path, [RECORD])

    path2 = tmp_path / "q.jsonl"
    write(path2, [
        unit(unit_id="a", window={"start": 0, "end": 60}),
        unit(unit_id="b", window={"start": 50, "end": 90}),
    ])
    with pytest.raises(ValueError, match="overlapping"):
        load_predictions(path2, [RECORD])


def test_unknown_recording_and_bad_window(tmp_path):
    path = tmp_path / "p.jsonl"
    write(path, [unit(recording_id="d::missing")])
    with pytest.raises(ValueError, match="unknown recording"):
        load_predictions(path, [RECORD])

    path2 = tmp_path / "q.jsonl"
    write(path2, [unit(window={"start": 0, "end": 200})])
    with pytest.raises(ValueError, match="exceeds recording duration"):
        load_predictions(path2, [RECORD])


def test_expected_units(tmp_path):
    path = tmp_path / "units.jsonl"
    write(path, [{"unit_id": "u0", "key": "r1", "window": {"start": 0, "end": 50}}])
    expected = load_expected_units(path, [RECORD])
    assert expected[0].unit_id == "u0"
    assert expected[0].window_end == 50.0
