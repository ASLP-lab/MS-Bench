from msbench_eval.predictions import Diagnostics, PredictionUnit, Segment
from msbench_eval.units import classify_unit, raw_repeat_detail, repeated_pattern

RECORD = {
    "key": "r1",
    "recording_id": "d::r1",
    "source_dataset": "d",
    "language": "Chinese",
    "duration_seconds": 100.0,
    "num_speakers": 2,
    "conditions": {},
}


def make(**overrides) -> PredictionUnit:
    base = dict(
        unit_id="u0",
        recording=RECORD,
        window_start=0.0,
        window_end=100.0,
        segments=[Segment(0.0, 1.0, "S1", "你好世界")],
        diagnostics=Diagnostics(),
    )
    base.update(overrides)
    return PredictionUnit(**base)


def test_repeat_detection_thresholds():
    assert repeated_pattern("啊" * 25).startswith("char")
    assert repeated_pattern("hello world " * 10).startswith("phrase")
    assert repeated_pattern("正常文本没有重复") is None
    detail = raw_repeat_detail("hello world " * 10)
    assert detail and detail["run"] >= 8 and detail["tail_repeat"]


def test_classification_kinds():
    cases = {
        "hard_refuse": make(diagnostics=Diagnostics(api_status="error_timeout")),
        "hard_maxlen": make(diagnostics=Diagnostics(finish_reason="length")),
        "bad_timeline": make(invalid_timeline=1),
        "no_output": make(segments=[Segment(0, 1, "S1", "")]),
        "bad_format": make(missing_speaker=1),
        "lang_mismatch": make(language="English"),
        "ok": make(),
        "soft_degenerate": make(segments=[Segment(0, 1, "S1", "你好世界" * 10)]),
        "user_declared": make(diagnostics=Diagnostics(exclude_reason="manual")),
    }
    for expected, unit in cases.items():
        verdict = classify_unit(unit)
        assert verdict.kind == expected, (expected, verdict)
        assert verdict.excluded == (expected not in ("ok", "soft_degenerate"))
        assert verdict.soft_degradation == (expected == "soft_degenerate")


def test_priority_maxlen_before_bad_timeline():
    unit = make(diagnostics=Diagnostics(finish_reason="length"), invalid_timeline=3)
    assert classify_unit(unit).kind == "hard_maxlen"


def test_declared_language_precedence():
    record = dict(RECORD, language="Portuguese")
    unit = make(recording=record, language="English",
                segments=[Segment(0, 1, "S1", "good morning")])
    assert classify_unit(unit).kind == "lang_mismatch"
    ok = make(recording=record, language="Portuguese",
              segments=[Segment(0, 1, "S1", "bom dia")])
    assert classify_unit(ok).kind == "ok"


def test_soft_degradation_override():
    unit = make(segments=[Segment(0, 1, "S1", "正常")],
                diagnostics=Diagnostics(soft_degradation=True))
    verdict = classify_unit(unit)
    assert verdict.kind == "soft_degenerate" and not verdict.excluded


def test_ignore_reference_inherent_repeat():
    record = dict(RECORD, language="English")
    unit = make(recording=record, language="English",
                segments=[Segment(0, 10, "S1", "Mm-hmm " * 23)])
    assert classify_unit(unit).kind == "soft_degenerate"
    # Reference itself contains the same run -> not a model degradation.
    assert classify_unit(unit, ref_text="Mm-hmm " * 23,
                         ignore_ref_repeat=True).kind == "ok"
