"""Language consistency check for unit exclusion.

Two modes:

1. The prediction may *declare* the dominant language of the hypothesis
   (``language`` field).  If present, it is compared directly with the
   reference language from the benchmark manifest.  This catches confusions
   inside the Latin script (e.g. Portuguese output for a Portuguese reference
   that is actually English) that script detection cannot see.
2. Without a declaration, a script-based fallback is used: CJK vs Latin vs
   kana vs Thai vs hangul vs Cyrillic.  Latin languages remain indistinguishable
   from each other in this mode, which is documented in the IO spec.
"""
from __future__ import annotations

import re

# Reference language names used by MS-Bench -> ISO code.
LANGUAGE_ALIASES = {
    "chinese": "zh", "mandarin": "zh", "zh": "zh", "zho": "zh", "cmn": "zh",
    "english": "en", "en": "en", "eng": "en",
    "japanese": "ja", "ja": "ja", "jpn": "ja",
    "thai": "th", "th": "th", "tha": "th",
    "portuguese": "pt", "pt": "pt", "por": "pt",
    "italian": "it", "it": "it", "ita": "it",
    "spanish": "es", "es": "es", "spa": "es",
    "german": "de", "de": "de", "deu": "de", "ger": "de",
    "french": "fr", "fr": "fr", "fra": "fr", "fre": "fr",
    "korean": "ko", "ko": "ko", "kor": "ko",
    "vietnamese": "vi", "vi": "vi", "vie": "vi",
    "russian": "ru", "ru": "ru", "rus": "ru",
    "cantonese": "yue", "yue": "yue",
}

LATIN_FAMILY = {"en", "pt", "it", "es", "de", "fr", "vi"}

CJK = re.compile(r"[㐀-䶿一-鿿豈-﫿]")
KANA = re.compile(r"[぀-ヿㇰ-ㇿ]")
HANGUL = re.compile(r"[ᄀ-ᇿ가-힯]")
THAI = re.compile(r"[฀-๿]")
CYRILLIC = re.compile(r"[Ѐ-ӿ]")
LATIN = re.compile(r"[A-Za-zÀ-ɏ]")


def normalize_language(value: str | None) -> str | None:
    """Map a language name or ISO code to a short code (``None`` if unknown)."""
    if value is None:
        return None
    key = str(value).strip().lower().replace("_", "-")
    if not key:
        return None
    return LANGUAGE_ALIASES.get(key)


def script_language(text: str) -> str:
    """Return the dominant script of ``text``.

    One of ``zh``/``ja``/``th``/``ko``/``ru``/``latin``/``empty``.  Kana/Thai/
    hangul are given priority over raw counts so Japanese/Thai text that is
    mostly kanji/Latin is still recognised.
    """
    text = str(text or "")
    n_cjk = len(CJK.findall(text))
    n_kana = len(KANA.findall(text))
    n_hangul = len(HANGUL.findall(text))
    n_thai = len(THAI.findall(text))
    n_cyr = len(CYRILLIC.findall(text))
    n_lat = len(LATIN.findall(text))
    total = n_cjk + n_kana + n_hangul + n_thai + n_cyr + n_lat
    if total == 0:
        return "empty"
    if n_hangul and n_hangul >= 0.2 * total:
        return "ko"
    if n_kana and n_kana >= 0.10 * (n_kana + n_cjk):
        return "ja"
    if n_thai and n_thai >= 0.2 * total:
        return "th"
    if n_cyr > n_cjk and n_cyr > n_lat:
        return "ru"
    if n_cjk >= n_lat:
        return "zh"
    return "latin"


def is_script_compatible(ref_code: str | None, script: str) -> bool:
    """Whether a hypothesis script can plausibly match the reference language."""
    if script == "empty" or ref_code is None:
        return True
    if ref_code in LATIN_FAMILY:
        return script == "latin"
    return script == ref_code


def language_mismatch(
    ref_language: str | None,
    declared_hyp_language: str | None,
    hyp_text: str,
) -> tuple[bool, str]:
    """Return ``(is_mismatch, detail)``.

    A declared hypothesis language takes precedence over script detection.
    """
    ref_code = normalize_language(ref_language)
    if declared_hyp_language is not None and str(declared_hyp_language).strip():
        hyp_code = normalize_language(declared_hyp_language)
        if hyp_code is not None:
            if ref_code is None:
                return False, f"ref={ref_language!r} hyp_declared={hyp_code}"
            return ref_code != hyp_code, f"ref={ref_code} hyp_declared={hyp_code}"
        # Unknown declaration: fall through to the script rule but keep a note.
        script = script_language(hyp_text)
        ok = is_script_compatible(ref_code, script)
        return (not ok), f"ref={ref_code} hyp_declared={declared_hyp_language!r} hyp_script={script}"
    script = script_language(hyp_text)
    ok = is_script_compatible(ref_code, script)
    return (not ok), f"ref={ref_code} hyp_script={script}"
