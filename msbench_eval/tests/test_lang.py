from msbench_eval.lang import language_mismatch, normalize_language, script_language


def test_normalize_language():
    assert normalize_language("Chinese") == "zh"
    assert normalize_language("EN") == "en"
    assert normalize_language("português") is None  # not an alias; unknown -> None
    assert normalize_language("Portuguese") == "pt"


def test_script_language():
    assert script_language("你好世界") == "zh"
    assert script_language("hello world") == "latin"
    assert script_language("こんにちは世界") == "ja"
    assert script_language("สวัสดี") == "th"
    assert script_language("") == "empty"


def test_declared_language_beats_script():
    mismatch, detail = language_mismatch("Portuguese", "English", "bom dia")
    assert mismatch and "hyp_declared=en" in detail
    mismatch, _ = language_mismatch("Portuguese", "Portuguese", "good morning")
    assert not mismatch
    # Without a declaration Latin languages are indistinguishable.
    mismatch, _ = language_mismatch("Portuguese", None, "good morning")
    assert not mismatch


def test_script_fallback_for_zh():
    assert language_mismatch("Chinese", None, "hello world")[0]
    assert not language_mismatch("Chinese", None, "你好世界")[0]
    assert not language_mismatch("Chinese", None, "")[0]
