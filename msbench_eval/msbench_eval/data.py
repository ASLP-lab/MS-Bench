"""Dataset location, ID mapping and the canonical 99-recording manifest.

The benchmark is distributed as a Hugging Face dataset with this layout::

    wav/<key>.wav
    textGrid/<key>.TextGrid
    metadata/metadata.json

``data/recordings.jsonl`` inside this package is the canonical manifest: one
row per recording, with the HF key, the source ``dataset::key`` recording id,
language, conditions and duration. Measurements and condition codes come from
the official HF ``metadata/metadata.json`` (mirrored at ``benchmark/metadata.json``).
The manifest also retains source IDs, durations and other context not published
in that JSON (see ``tools/build_recordings_manifest.py``).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

HF_REPO = "ASLP-lab/MS-Bench"
EXPECTED_RECORDINGS = 99
PACKAGE_DATA = Path(__file__).resolve().parent / "data"
DEFAULT_RECORDINGS = PACKAGE_DATA / "recordings.jsonl"

# Flat-name transliteration used by the team's prepared audio package
# (``script/pack_challenge99_release.py``).
TRANSLITERATE = [
    ("中国人", "zh"),
    ("外国人", "en"),
    ("下午", "pm"),
    ("上午", "am"),
]

# HF release renamed the two Real-TSE source labels.
HF_KEY_RENAME = [("中国人__", "Chinese__"), ("外国人__", "English__")]
HF_KEY_RENAME_BACK = [(dst, src) for src, dst in HF_KEY_RENAME]

AUDIO_EXTS = (".wav", ".flac", ".ogg", ".mp3", ".m4a")


def flat_name(key: str) -> str:
    """Return the ASCII flat stem used by the prepared audio packages."""
    name = key.replace("::", "__")
    for src, dst in TRANSLITERATE:
        name = name.replace(src, dst)
    name = re.sub(r"[^A-Za-z0-9_.\-]+", "_", name)
    return re.sub(r"_{3,}", "__", name).strip("_")


def hf_key_from_recording_id(recording_id: str) -> str:
    """``aishell4::M_R003S01C01`` -> ``M_R003S01C01`` with Real-TSE renames."""
    suffix = recording_id.split("::", 1)[1] if "::" in recording_id else recording_id
    for src, dst in HF_KEY_RENAME:
        suffix = suffix.replace(src, dst)
    return suffix


def original_key_from_hf_key(key: str) -> str:
    """Inverse of the Real-TSE rename (``Chinese__`` -> ``中国人__``)."""
    for src, dst in HF_KEY_RENAME_BACK:
        key = key.replace(src, dst)
    return key


def load_records(path: str | Path | None = None) -> list[dict]:
    """Load the canonical recording manifest.

    ``path=None`` loads the bundled 99-row manifest and requires exactly 99
    unique keys.  A custom path is allowed (useful for tests/subsets) but the
    same per-row fields must be present.
    """
    if path is None:
        path = DEFAULT_RECORDINGS
        strict = True
    else:
        path = Path(path)
        strict = False
    records: list[dict] = []
    with open(path, encoding="utf-8") as f:
        for lineno, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            for field_name in ("key", "recording_id", "source_dataset", "language",
                               "duration_seconds", "num_speakers", "conditions"):
                if field_name not in row:
                    raise ValueError(f"{path}:{lineno}: missing field {field_name!r}")
            records.append(row)
    keys = [r["key"] for r in records]
    if len(keys) != len(set(keys)):
        raise ValueError(f"{path}: duplicate recording keys")
    if strict and len(records) != EXPECTED_RECORDINGS:
        raise ValueError(
            f"bundled manifest must contain {EXPECTED_RECORDINGS} recordings, "
            f"found {len(records)}; regenerate it with tools/build_recordings_manifest.py"
        )
    return records


def merge_hf_metadata(metadata: list[dict], records: list[dict]) -> list[dict]:
    """Apply official HF measurements/codes while retaining recording context.

    Duration, source IDs, language, scenario, device and the original candidate-
    pool acoustic difficulty are absent from HF metadata. Keep those manifest
    fields rather than deriving new percentiles from the 99-recording subset.
    """
    if not isinstance(metadata, list):
        raise ValueError("HF metadata must be a JSON array")
    context = {row["key"]: row for row in records}
    keys = [row["key"] for row in metadata]
    if len(context) != len(records) or len(set(keys)) != len(keys):
        raise ValueError("duplicate recording keys in metadata or context")
    if set(keys) != set(context):
        raise ValueError("HF metadata and recording context must contain the same keys")
    axes = {"P": "speaker number", "O": "overlap ratio",
            "S": "speaker similarity", "T": "speaker turn interval",
            "N": "acoustic quality"}
    return [{**context[row["key"]],
             "num_speakers": row["num_speakers"],
             "overlap_ratio": row["overlap"]["ratio"],
             "speaker_similarity_max": row["speaker_similarity"]["max"],
             "speaker_switch_q25": row["speaker_switch_time"]["q25"],
             "conditions": {axis: row[field] for axis, field in axes.items()}}
            for row in metadata]


def build_alias_index(records: list[dict]) -> dict[str, dict]:
    """Map every accepted recording identifier to its manifest row."""
    index: dict[str, dict] = {}

    def add(alias: str, row: dict) -> None:
        if not alias:
            return
        old = index.get(alias)
        if old is not None and old is not row:
            raise ValueError(f"duplicate recording alias: {alias!r}")
        index[alias] = row

    for row in records:
        key = row["key"]
        dataset = row["source_dataset"]
        rid = row["recording_id"]
        aliases = {key, rid, f"{dataset}::{key}", flat_name(rid)}
        orig = original_key_from_hf_key(key)
        if orig != key:
            aliases.add(orig)
            aliases.add(f"{dataset}::{orig}")
            aliases.add(flat_name(f"{dataset}::{orig}"))
        for alias in aliases:
            add(alias, row)
    return index


def resolve_record(value: str, alias_index: dict[str, dict]) -> dict:
    """Resolve an HF key / ``dataset::key`` / Real-TSE alias to a manifest row."""
    value = str(value).strip()
    row = alias_index.get(value)
    if row is None:
        # Last resort: a flat stem (without extension) for prepared packages.
        row = alias_index.get(Path(value).stem)
    if row is None:
        raise KeyError(f"unknown recording identifier: {value!r}")
    return row


def _candidate_names(row: dict) -> list[str]:
    """Names a wav/TextGrid may have in local layouts, in priority order."""
    key = row["key"]
    dataset = row["source_dataset"]
    rid = row["recording_id"]
    orig = original_key_from_hf_key(key)
    names = [
        key,
        f"{dataset}__{key}",
        rid.replace("::", "__"),
        flat_name(rid),
    ]
    if orig != key:
        names += [
            orig,
            f"{dataset}__{orig}",
            flat_name(f"{dataset}::{orig}"),
        ]
    seen: set[str] = set()
    out: list[str] = []
    for name in names:
        if name not in seen:
            seen.add(name)
            out.append(name)
    return out


@dataclass
class DataDir:
    """Resolve audio and TextGrid paths for a local copy of the benchmark."""

    root: Path
    wav_scp: Path | None = None
    audio_dirs: list[Path] = field(default_factory=list)
    textgrid_dirs: list[Path] = field(default_factory=list)
    _scp: dict[str, str] = field(default_factory=dict, repr=False)
    _duration: dict[str, float] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        self.root = Path(self.root).expanduser().resolve()
        if not self.root.is_dir():
            raise NotADirectoryError(f"data directory not found: {self.root}")
        self.audio_dirs = self._find_dirs(("wav", "audio", "wavs"))
        self.textgrid_dirs = self._find_dirs(("textGrid", "textgrid", "textgrids"))
        if self.wav_scp is not None:
            self._scp = self._load_scp(Path(self.wav_scp))

    def _find_dirs(self, names: tuple[str, ...]) -> list[Path]:
        found = [self.root / name for name in names if (self.root / name).is_dir()]
        found.append(self.root)
        return found

    @staticmethod
    def _load_scp(path: Path) -> dict[str, str]:
        scp: dict[str, str] = {}
        with open(path, encoding="utf-8") as f:
            for lineno, line in enumerate(f, 1):
                line = line.strip()
                if not line:
                    continue
                parts = line.split(maxsplit=1)
                if len(parts) != 2:
                    raise ValueError(f"{path}:{lineno}: expected `utt path`")
                scp[parts[0]] = parts[1]
        return scp

    def _scp_lookup(self, row: dict) -> Path | None:
        for alias in (row["recording_id"], row["key"],
                      f"{row['source_dataset']}::{row['key']}",
                      flat_name(row["recording_id"])):
            path = self._scp.get(alias)
            if path:
                return Path(path).expanduser()
        return None

    def _find(self, dirs: list[Path], names: list[str], exts: tuple[str, ...]) -> Path | None:
        for directory in dirs:
            for name in names:
                for ext in exts:
                    path = directory / f"{name}{ext}"
                    if path.is_file():
                        return path
        return None

    def audio_path(self, row: dict) -> Path:
        scp_path = self._scp_lookup(row)
        if scp_path is not None:
            if not scp_path.is_file():
                raise FileNotFoundError(f"{row['recording_id']}: wav.scp points to missing {scp_path}")
            return scp_path
        path = self._find(self.audio_dirs, _candidate_names(row), AUDIO_EXTS)
        if path is None:
            tried = [str(d / f"{n}{e}") for d in self.audio_dirs
                     for n in _candidate_names(row) for e in AUDIO_EXTS]
            raise FileNotFoundError(
                f"audio not found for {row['recording_id']}; tried:\n  "
                + "\n  ".join(tried[:20])
            )
        return path

    def textgrid_path(self, row: dict) -> Path:
        path = self._find(self.textgrid_dirs, _candidate_names(row),
                          (".TextGrid", ".textgrid"))
        if path is None:
            tried = [str(d / f"{n}{e}") for d in self.textgrid_dirs
                     for n in _candidate_names(row) for e in (".TextGrid", ".textgrid")]
            raise FileNotFoundError(
                f"TextGrid not found for {row['recording_id']}; tried:\n  "
                + "\n  ".join(tried[:20])
            )
        return path

    def duration(self, row: dict) -> float:
        key = row["recording_id"]
        if key not in self._duration:
            import soundfile as sf
            self._duration[key] = float(sf.info(self.audio_path(row)).duration)
        return self._duration[key]

    def validate(self, records: list[dict], verbose: bool = True,
                 require_audio: bool = True) -> list[str]:
        """Check TextGrids (and optionally audio) and return warnings.

        Missing files raise immediately; text/reference inconsistencies are
        returned as human-readable warnings.
        """
        from .textgrid import read_intervals, read_xmax, tier_names

        warnings: list[str] = []
        for row in records:
            tg = self.textgrid_path(row)
            tiers = tier_names(tg)
            expected = int(row["num_speakers"])
            if len(tiers) != expected:
                warnings.append(
                    f"{row['recording_id']}: TextGrid has {len(tiers)} tiers, "
                    f"manifest says {expected} speakers"
                )
            if require_audio:
                audio = self.audio_path(row)
                xmax = read_xmax(tg)
                try:
                    import soundfile as sf
                    duration = float(sf.info(audio).duration)
                except Exception as exc:  # noqa: BLE001
                    warnings.append(f"{row['recording_id']}: cannot read audio info ({exc})")
                    duration = None
                # TextGrids are often trimmed to the last annotated word, so a
                # modest trailing gap is normal.  Only flag references that
                # extend beyond the audio or leave a large unannotated tail.
                if duration is not None and xmax is not None and (
                        xmax > duration + 1.0 or duration - xmax > 60.0):
                    warnings.append(
                        f"{row['recording_id']}: TextGrid xmax={xmax:.3f}s vs "
                        f"audio duration={duration:.3f}s"
                    )
            # Touch the parser so malformed files fail here rather than mid-score.
            read_intervals(tg)
        if verbose:
            for w in warnings:
                print(f"WARNING: {w}")
        return warnings


def download_dataset(
    out_dir: str | Path,
    repo: str = HF_REPO,
    revision: str = "main",
) -> Path:
    """Download the benchmark dataset (wav/textGrid/metadata) via HF Hub.

    ``HF_ENDPOINT`` (e.g. ``https://hf-mirror.com``) is honoured by
    ``huggingface_hub`` if the user needs a mirror.
    """
    try:
        from huggingface_hub import HfApi, snapshot_download
    except ImportError as exc:  # pragma: no cover - dependency error path
        raise SystemExit(
            "huggingface_hub is required for `download`; install it with "
            "`pip install huggingface_hub`"
        ) from exc

    out = Path(out_dir).expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    snapshot_download(
        repo_id=repo,
        repo_type="dataset",
        revision=revision,
        local_dir=str(out),
        allow_patterns=["wav/*", "textGrid/*", "metadata/*", "README.md"],
    )
    sha = None
    try:
        sha = HfApi().dataset_info(repo, revision=revision).sha
    except Exception:  # noqa: BLE001 - metadata only
        pass
    info = {
        "repo": repo,
        "revision": revision,
        "commit_sha": sha,
        "downloaded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    (out / "download_info.json").write_text(
        json.dumps(info, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return out


def subset_records(
    records: list[dict],
    keys: list[str] | None = None,
    limit: int | None = None,
) -> list[dict]:
    """Filter the manifest by alias/keys and/or a global limit."""
    if keys:
        index = build_alias_index(records)
        picked = [resolve_record(k, index) for k in keys]
        seen: set[str] = set()
        out = []
        for row in picked:
            if row["key"] not in seen:
                seen.add(row["key"])
                out.append(row)
        records = out
    if limit is not None:
        records = records[: max(0, int(limit))]
    return records
