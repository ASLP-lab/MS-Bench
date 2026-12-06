import pytest

pytest.importorskip("meeteval")

from msbench_eval.metrics import (Hypothesis, Reference, UnitForScoring,
                                  compute_metrics)


def identity_unit() -> UnitForScoring:
    # Segments must be longer than twice the 0.5 s DER collar, otherwise
    # md-eval has zero scored speaker time and DER is intentionally skipped.
    ref = Reference(
        stm=[("A", 0.0, 5.0, "HELLO WORLD"), ("B", 5.0, 10.0, "GOOD MORNING")],
        rttm=[("A", 0.0, 5.0), ("B", 5.0, 10.0)],
    )
    hyp = Hypothesis(
        stm=[("X", 0.0, 5.0, "HELLO WORLD"), ("Y", 5.0, 10.0, "GOOD MORNING")],
        rttm=[("X", 0.0, 5.0), ("Y", 5.0, 10.0)],
    )
    return UnitForScoring("u1", ref, hyp, 10.0)


def test_identity_scores_zero(tmp_path):
    result = compute_metrics([identity_unit()], tmp_path)
    for metric in ("wer", "cpwer", "tcpwer", "der"):
        assert result.overall[metric] == pytest.approx(0.0, abs=1e-12)
    assert result.counts["der_units_scored"] == 1


def test_deletion_increases_text_metrics(tmp_path):
    unit = identity_unit()
    unit.hypothesis.stm = [unit.hypothesis.stm[0]]   # drop the second speaker text
    unit.hypothesis.rttm = [unit.hypothesis.rttm[0]]
    result = compute_metrics([unit], tmp_path)
    assert result.overall["wer"] and result.overall["wer"] > 0
    assert result.overall["cpwer"] and result.overall["cpwer"] > 0
    # DER is derived from the same segments, so the second speaker is now a miss.
    assert result.overall["der"] and result.overall["der"] > 0


def test_short_der_unit_does_not_crash(tmp_path):
    ref = Reference(stm=[("A", 0.0, 0.05, "HI")], rttm=[("A", 0.0, 0.05)])
    hyp = Hypothesis(stm=[("A", 0.0, 0.05, "HI")], rttm=[("A", 0.0, 0.05)])
    result = compute_metrics([UnitForScoring("u1", ref, hyp, 0.05)], tmp_path)
    # md-eval can divide by zero after applying the 0.5 s collar; the unit is
    # skipped rather than aborting the whole evaluation.
    assert result.overall["der"] is None
    assert result.counts["der_skipped_units"] >= 1
    assert result.overall["wer"] == pytest.approx(0.0)
