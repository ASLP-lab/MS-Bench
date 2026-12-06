from pathlib import Path

from conftest import make_textgrid
from msbench_eval.textgrid import read_intervals, read_xmax, tier_names


def test_read_intervals_skips_silence_and_unescapes(tmp_path: Path):
    tg = tmp_path / "a.TextGrid"
    make_textgrid(tg, {
        "spk_01": [(0.0, 1.0, ""), (1.0, 2.5, 'he said "hi"'),
                   (2.5, 3.0, "<sil>")],
        "spk_02": [(0.0, 4.0, "你好")],
    }, xmax=4.0)
    intervals = read_intervals(tg)
    assert [(iv.start, iv.end, iv.tier, iv.text) for iv in intervals] == [
        (1.0, 2.5, "spk_01", 'he said "hi"'),
        (2.5, 3.0, "spk_01", "<sil>"),
        (0.0, 4.0, "spk_02", "你好"),
    ]
    assert tier_names(tg) == ["spk_01", "spk_02"]
    assert read_xmax(tg) == 4.0
