"""Relax meeteval 0.4.3's speaker-count limits.

meeteval hard-codes two limits that real model outputs can exceed:

1. ``wer/wer/cp.py::_minimum_permutation_word_error_rate`` raises
   ``RuntimeError('Are you sure?')`` when either side has more than 20
   speakers.  Hallucinating systems can emit dozens of speaker labels.
2. ``apply_cp_assignment`` / ``CPErrorRate.apply_assignment`` use
   ``string.ascii_letters`` (62 keys) as fallback keys for unmatched speakers.

The patch rewrites the guard in place and replaces the fallback-key default.
It fails loudly if meeteval's source no longer matches, so a version bump is
not silently mis-scored.
"""
from __future__ import annotations

import inspect
import os
import string
import sys
import textwrap
import warnings

MAX_SPEAKERS = int(os.environ.get("MSBENCH_MAX_SPEAKERS", "512"))
BIG_FALLBACK_KEYS = [f"__fb{i}" for i in range(8192)]

_APPLIED = False


def _patch_guard():
    import meeteval.wer.wer.cp as cp

    original = cp._minimum_permutation_word_error_rate
    source = textwrap.dedent(inspect.getsource(original))
    if "> 20" not in source:
        raise RuntimeError(
            "meeteval's speaker guard changed (cannot find '> 20' in "
            f"{original.__module__}); review num_speaker_limits before updating this patch"
        )
    namespace = dict(cp.__dict__)
    exec(compile(source.replace("> 20", f"> {MAX_SPEAKERS}"),
                 f"<msbench patched {original.__module__}>", "exec"), namespace)
    patched = namespace[original.__name__]

    replaced = []
    for module in list(sys.modules.values()):
        if module is None or not getattr(module, "__name__", "").startswith("meeteval"):
            continue
        for name, value in list(vars(module).items()):
            if value is original:
                setattr(module, name, patched)
                replaced.append(f"{module.__name__}.{name}")
    if not replaced:
        raise RuntimeError("could not replace any meeteval reference to the guard")
    return replaced


def _patch_fallback_keys():
    import meeteval.wer.wer.cp as cp

    patched = []
    for fn in (cp.apply_cp_assignment, cp.CPErrorRate.apply_assignment):
        defaults = list(fn.__defaults__ or ())
        hit = False
        for index, value in enumerate(defaults):
            if value == string.ascii_letters:
                defaults[index] = BIG_FALLBACK_KEYS
                hit = True
        if not hit:
            raise RuntimeError(
                f"{fn.__qualname__}: fallback_keys default changed; patch is stale"
            )
        fn.__defaults__ = tuple(defaults)
        patched.append(fn.__qualname__)
    return patched


def apply() -> None:
    """Apply the patches once.  Raises on an incompatible meeteval version."""
    global _APPLIED
    if _APPLIED:
        return
    try:
        import meeteval
    except ImportError as exc:
        raise SystemExit(
            "meeteval==0.4.3 is required for scoring; install it with "
            "`pip install -r requirements.txt`"
        ) from exc

    version = getattr(meeteval, "__version__", "unknown")
    if version != "0.4.3":
        warnings.warn(
            f"meeteval version {version} != 0.4.3; scores may not be comparable "
            "to the MS-Bench paper",
            RuntimeWarning,
            stacklevel=2,
        )
    _patch_guard()
    _patch_fallback_keys()
    _APPLIED = True
