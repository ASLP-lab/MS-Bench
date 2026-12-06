from msbench_eval.normalize import normalize_text, normalize_tokens


def test_chinese_per_character_english_per_word():
    assert normalize_tokens("你好世界") == ["你", "好", "世", "界"]
    assert normalize_tokens("Hello world") == ["HELLO", "WORLD"]


def test_tags_and_punctuation_and_case():
    assert normalize_text("[noise] Hello, <sil> world! 你好。") == "HELLO WORLD 你 好"


def test_apostrophe_and_hyphen_kept_inside_words():
    assert normalize_tokens("don't well-being") == ["DON'T", "WELL-BEING"]


def test_empty_and_whitespace():
    assert normalize_text("") == ""
    assert normalize_text(" [music] ") == ""
