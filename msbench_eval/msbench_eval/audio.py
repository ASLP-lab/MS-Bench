"""Audio policies and chunk writing.

Two policies:

- ``standard`` (default, matches the paper's cascade evaluation): mono 16 kHz
  PCM16.  Microphone-array recordings take channel 0; duplex recordings
  (``SmoothConv_DuplexConv``) are mean-downmixed because each channel carries
  one side of the conversation.
- ``keep``: preserve sampling rate, channels and sample subtype; only slice at
  sample boundaries.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import soundfile as sf

TARGET_SR = 16000

# Multi-channel recordings whose channels carry *different* talkers.  All
# other multi-channel datasets are microphone arrays, where channel 0 is used.
CHANNEL_POLICY = {
    "SmoothConv_DuplexConv": "mean",
}
DEFAULT_CHANNEL_POLICY = "ch0"

# Subtypes libsndfile can write into a WAV container; fall back to PCM16 for
# exotic source codecs when `keep` is requested.
WAV_SUBTYPES = {"PCM_S8", "PCM_16", "PCM_24", "PCM_32", "PCM_U8",
                "FLOAT", "DOUBLE", "ULAW", "ALAW"}


def channel_policy(dataset: str) -> str:
    return CHANNEL_POLICY.get(dataset, DEFAULT_CHANNEL_POLICY)


def probe(path: str | Path):
    """Return soundfile metadata for ``path``."""
    return sf.info(str(path))


def output_frames(start_sample: int, end_sample: int, src_sr: int,
                  policy: str, target_sr: int) -> int:
    """Number of frames the written chunk will contain."""
    frames = max(0, end_sample - start_sample)
    if policy == "standard" and src_sr != target_sr:
        # soxr changes the length; estimate to ~1 frame.  Only used for logs.
        return int(round(frames * target_sr / src_sr))
    return frames


def write_chunk(
    src_path: str | Path,
    start_sample: int,
    end_sample: int,
    out_path: str | Path,
    policy: str = "standard",
    dataset: str = "",
    target_sr: int = TARGET_SR,
) -> dict:
    """Slice ``[start_sample, end_sample)`` from ``src_path`` and write a WAV.

    Returns ``{"sample_rate", "channels", "frames", "duration", "policy"}``.
    """
    if policy not in ("standard", "keep"):
        raise ValueError(f"unknown audio policy: {policy!r}")
    start_sample = max(0, int(start_sample))
    end_sample = int(end_sample)
    if end_sample <= start_sample:
        raise ValueError(f"empty audio slice: [{start_sample}, {end_sample})")

    with sf.SoundFile(str(src_path)) as f:
        src_sr = f.samplerate
        src_channels = f.channels
        subtype = f.subtype
        f.seek(start_sample)
        wav = f.read(end_sample - start_sample, dtype="float32", always_2d=True)
    if wav.shape[0] == 0:
        raise ValueError(f"audio slice is empty: {src_path} [{start_sample}, {end_sample})")

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    if policy == "keep":
        data = wav[:, 0] if src_channels == 1 else wav
        write_subtype = subtype if subtype in WAV_SUBTYPES else "PCM_16"
        sf.write(str(out_path), data, src_sr, subtype=write_subtype)
        return {
            "sample_rate": src_sr,
            "channels": src_channels,
            "frames": int(data.shape[0]),
            "duration": float(data.shape[0]) / src_sr,
            "policy": policy,
        }

    if src_channels == 1:
        data = wav[:, 0]
    elif channel_policy(dataset) == "mean":
        data = wav.mean(axis=1)
    else:
        data = wav[:, 0]
    if src_sr != target_sr:
        import soxr
        data = soxr.resample(data, src_sr, target_sr)
    data = np.clip(data, -1.0, 1.0).astype(np.float32, copy=False)
    sf.write(str(out_path), data, target_sr, subtype="PCM_16")
    return {
        "sample_rate": target_sr,
        "channels": 1,
        "frames": int(data.shape[0]),
        "duration": float(data.shape[0]) / target_sr,
        "policy": policy,
    }
