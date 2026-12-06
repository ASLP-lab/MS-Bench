from __future__ import annotations

import os
from pathlib import Path

import pytest

DEFAULT_DATA = Path("/home/work_nfs13/cjhe/MultiSpeaker-ASR-bench/huggingface_release/MS-Bench")


def _data_dir() -> Path | None:
    value = os.environ.get("MSBENCH_DATA_DIR")
    if value:
        path = Path(value)
        return path if path.is_dir() else None
    if DEFAULT_DATA.is_dir():
        return DEFAULT_DATA
    return None


@pytest.fixture(scope="session")
def real_data_dir() -> Path:
    path = _data_dir()
    if path is None:
        pytest.skip("set MSBENCH_DATA_DIR to run real-data tests")
    return path


def make_textgrid(path: Path, tiers: dict[str, list[tuple[float, float, str]]],
                  xmax: float) -> None:
    """Write a minimal long-format TextGrid (used by synthetic tests)."""
    lines = ['File type = "ooTextFile"', 'Object class = "TextGrid"', "",
             "xmin = 0", f"xmax = {xmax}", "tiers? <exists>",
             f"size = {len(tiers)}", "item []:"]
    for index, (name, intervals) in enumerate(tiers.items(), 1):
        lines += [f"    item [{index}]:", '        class = "IntervalTier"',
                  f'        name = "{name}"', "        xmin = 0",
                  f"        xmax = {xmax}", f"        intervals: size = {len(intervals)}"]
        for interval_index, (start, end, text) in enumerate(intervals, 1):
            escaped = text.replace('"', '""')
            lines += [f"        intervals [{interval_index}]:",
                      f"            xmin = {start}", f"            xmax = {end}",
                      f'            text = "{escaped}"']
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
