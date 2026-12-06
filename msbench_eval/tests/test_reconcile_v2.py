"""Regression check against the internal v2 moss_td artifacts.

This reproduces the paper-table numbers from the recorded STM/RTTM files.
It is slow (~1.5 min) and depends on a private workspace path, so it only
runs when ``MSBENCH_RECONCILE=1``.
"""
import json
import os
from collections import defaultdict
from pathlib import Path

import pytest

pytest.importorskip("meeteval")

from msbench_eval.metrics import (Hypothesis, Reference, UnitForScoring,
                                  compute_metrics, speech_seconds)

RESULT_DIR = Path("/home/work_nfs25/zhzi/multispeaker/challenge100/result_v2/moss_td")
pytestmark = pytest.mark.skipif(
    os.environ.get("MSBENCH_RECONCILE") != "1" or not RESULT_DIR.is_dir(),
    reason="set MSBENCH_RECONCILE=1 and provide the moss_td result artifacts",
)


def read_stm(path):
    out = defaultdict(list)
    for line in open(path, encoding="utf-8"):
        parts = line.rstrip("\n").split(maxsplit=5)
        if len(parts) < 6:
            continue
        session, _, speaker, start, end, text = parts
        out[session].append((speaker, float(start), float(end), text))
    return out


def read_rttm(path):
    out = defaultdict(list)
    for line in open(path, encoding="utf-8"):
        fields = line.split()
        if len(fields) >= 8 and fields[0] == "SPEAKER":
            start, duration = float(fields[3]), float(fields[4])
            out[fields[1]].append((fields[7], start, start + duration))
    return out


def test_reconcile_moss_td(tmp_path):
    stm_ref = read_stm(RESULT_DIR / "stm" / "ref.stm")
    stm_hyp = read_stm(RESULT_DIR / "stm" / "hyp.stm")
    rttm_ref = read_rttm(RESULT_DIR / "rttm" / "ref.rttm")
    rttm_hyp = read_rttm(RESULT_DIR / "rttm" / "hyp.rttm")
    ids = sorted(set(stm_ref) | set(stm_hyp) | set(rttm_ref) | set(rttm_hyp))
    units = [
        UnitForScoring(
            unit_id,
            Reference(stm_ref.get(unit_id, []), rttm_ref.get(unit_id, [])),
            Hypothesis(stm_hyp.get(unit_id, []), rttm_hyp.get(unit_id, [])),
            speech_seconds(rttm_ref.get(unit_id, [])),
        )
        for unit_id in ids
    ]
    result = compute_metrics(units, tmp_path)
    target = json.loads((RESULT_DIR / "overall.json").read_text(encoding="utf-8"))
    for metric in ("wer", "cpwer", "tcpwer", "der"):
        assert result.overall[metric] == pytest.approx(target[metric], abs=1e-9), metric
