from pathlib import Path

from msbench_eval.data import (DataDir, build_alias_index, flat_name,
                               hf_key_from_recording_id, load_records,
                               resolve_record)

REAL_TSE = {
    "key": "Chinese__20260511下午-2",
    "recording_id": "Real-TSE-Challenge::中国人__20260511下午-2",
    "source_dataset": "Real-TSE-Challenge",
    "language": "Chinese",
    "duration_seconds": 300.0,
    "num_speakers": 2,
    "conditions": {"P": "P0", "O": "O0", "S": "S0", "T": "T0", "N": "N0"},
}


def test_hf_key_and_flat_names():
    assert hf_key_from_recording_id(REAL_TSE["recording_id"]) == REAL_TSE["key"]
    assert flat_name(REAL_TSE["recording_id"]) == "Real-TSE-Challenge__zh__20260511pm-2"


def test_alias_resolution():
    index = build_alias_index([REAL_TSE])
    for alias in ("Chinese__20260511下午-2",
                  "Real-TSE-Challenge::中国人__20260511下午-2",
                  "Real-TSE-Challenge__zh__20260511pm-2"):
        assert resolve_record(alias, index) is REAL_TSE


def test_prepared_layout_paths(tmp_path: Path):
    (tmp_path / "audio").mkdir()
    (tmp_path / "textgrids").mkdir()
    wav = tmp_path / "audio" / "Real-TSE-Challenge__zh__20260511pm-2.wav"
    tg = tmp_path / "textgrids" / "Real-TSE-Challenge__中国人__20260511下午-2.TextGrid"
    wav.write_bytes(b"")
    tg.write_text("", encoding="utf-8")
    data = DataDir(tmp_path)
    assert data.audio_path(REAL_TSE) == wav
    assert data.textgrid_path(REAL_TSE) == tg


def test_bundled_manifest_is_complete():
    records = load_records()
    assert len(records) == 99
    assert len({r["key"] for r in records}) == 99
    assert len({r["recording_id"] for r in records}) == 99
