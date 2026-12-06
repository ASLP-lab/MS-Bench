"""Reference-driven, silence-aware chunk planning.

Chunks are at most ``max_duration`` seconds.  Cut points are searched backwards
from the per-chunk target and placed inside a reference silence interval (a
span where no speaker tier is active).  If no usable silence exists inside the
search window the audio is cut at the target and the chunk is marked
``forced`` (optionally an error with ``--strict-silence``).

Reference intervals are the *union of all non-empty TextGrid intervals across
all speaker tiers*, so overlapping speech is covered and tag-only intervals
are treated conservatively as speech.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

EPS = 1e-9


@dataclass(frozen=True)
class ChunkParams:
    max_duration: float
    min_silence: float = 0.1
    search_window: float = 120.0
    boundary_margin: float = 0.02
    min_chunk_duration: float = 10.0

    def validate(self) -> None:
        if self.max_duration <= 0:
            raise ValueError("max_duration must be > 0")
        if self.min_silence < 0 or self.search_window < 0 or self.boundary_margin < 0:
            raise ValueError("min_silence/search_window/boundary_margin must be >= 0")
        if self.min_chunk_duration <= 0:
            raise ValueError("min_chunk_duration must be > 0")
        if self.min_chunk_duration > self.max_duration:
            raise ValueError("min_chunk_duration must be <= max_duration")


@dataclass
class Chunk:
    index: int
    start_sample: int
    end_sample: int
    start: float
    end: float
    reason: str                  # silence | forced | end
    forced: bool = False
    crossed: list[tuple[float, float]] = field(default_factory=list)

    @property
    def duration(self) -> float:
        return self.end - self.start

    @property
    def duration_samples(self) -> int:
        return self.end_sample - self.start_sample


def union_intervals(intervals: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Merge overlapping/adjacent intervals."""
    cleaned = sorted((float(s), float(e)) for s, e in intervals if e > s)
    merged: list[tuple[float, float]] = []
    for start, end in cleaned:
        if merged and start <= merged[-1][1] + EPS:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def silence_gaps(speech: list[tuple[float, float]],
                 duration: float) -> list[tuple[float, float]]:
    """Complement of the speech union inside ``[0, duration]``."""
    gaps: list[tuple[float, float]] = []
    cursor = 0.0
    for start, end in speech:
        start = max(0.0, min(start, duration))
        end = max(0.0, min(end, duration))
        if start > cursor + EPS:
            gaps.append((cursor, start))
        cursor = max(cursor, end)
        if cursor >= duration:
            break
    if cursor < duration - EPS:
        gaps.append((cursor, duration))
    return gaps


def _crossed(intervals: list[tuple[float, float]], cut: float) -> list[tuple[float, float]]:
    return [(s, e) for s, e in intervals if s + EPS < cut < e - EPS]


def plan_chunks(
    duration: float,
    intervals: list[tuple[float, float]],
    sample_rate: int,
    params: ChunkParams,
) -> list[Chunk]:
    """Plan chunks covering ``[0, duration]`` without gaps or overlaps.

    ``intervals`` are reference speech intervals (any order, may overlap).
    """
    params.validate()
    if duration <= 0 or sample_rate <= 0:
        raise ValueError("duration and sample_rate must be > 0")
    total_samples = int(math.floor(duration * sample_rate))
    if total_samples <= 0:
        raise ValueError(f"recording too short for sample rate {sample_rate}")

    speech = union_intervals(intervals)
    gaps = silence_gaps(speech, duration)
    max_samples = int(math.floor(params.max_duration * sample_rate))

    # A target within one sample of the end should be treated as the final
    # chunk (avoids a one-sample "tail" chunk after a balanced split).
    end_tolerance = 1.0 / sample_rate

    chunks: list[Chunk] = []
    start_sample = 0
    index = 0
    while start_sample < total_samples:
        start = start_sample / sample_rate
        target = start + params.max_duration

        if target >= duration - end_tolerance:
            end_sample = total_samples
            reason, forced = "end", False
            crossed: list[tuple[float, float]] = []
        else:
            min_cut = max(start + params.min_chunk_duration,
                          target - params.search_window)
            best_cut: float | None = None
            for gap_start, gap_end in gaps:
                if gap_end - gap_start < params.min_silence - EPS:
                    continue
                cut = min(target, gap_end - params.boundary_margin)
                if cut < gap_start + params.boundary_margin - EPS:
                    continue
                if cut < min_cut - EPS or cut > target + EPS:
                    continue
                if best_cut is None or cut > best_cut:
                    best_cut = cut

            if best_cut is None:
                cut = target
                reason, forced = "forced", True
            else:
                cut = best_cut
                reason, forced = "silence", False
            end_sample = min(int(math.floor(cut * sample_rate)),
                             start_sample + max_samples, total_samples)

        if end_sample <= start_sample:  # safety net; should be unreachable
            end_sample = min(start_sample + max(1, max_samples), total_samples)
            reason, forced = "forced", True

        end = end_sample / sample_rate
        crossed = _crossed(intervals, end)
        if crossed and not forced:
            # Quantization can only shave < 1 sample, but be conservative.
            forced = True
            reason = "forced"
        chunks.append(Chunk(index=index, start_sample=start_sample,
                            end_sample=end_sample, start=start, end=end,
                            reason=reason, forced=forced,
                            crossed=crossed if forced else []))
        start_sample = end_sample
        index += 1
        if index > 1_000_000:
            raise RuntimeError("chunk planning did not converge")

    return chunks


def verify_chunks(
    chunks: list[Chunk],
    intervals: list[tuple[float, float]],
    duration: float,
    sample_rate: int,
    params: ChunkParams,
) -> list[str]:
    """Return a list of invariant violations (empty = OK)."""
    errors: list[str] = []
    if not chunks:
        return ["no chunks produced"]
    total_samples = int(math.floor(duration * sample_rate))
    max_error = 1.0 / sample_rate + EPS
    if chunks[0].start_sample != 0:
        errors.append(f"first chunk starts at {chunks[0].start} != 0")
    if chunks[-1].end_sample != total_samples:
        errors.append(f"last chunk ends at {chunks[-1].end} != {duration}")
    for i, chunk in enumerate(chunks):
        if chunk.end_sample <= chunk.start_sample:
            errors.append(f"chunk {i}: non-positive length")
        if chunk.duration > params.max_duration + max_error:
            errors.append(
                f"chunk {i}: duration {chunk.duration:.6f} > max {params.max_duration}"
            )
        if i and chunk.start_sample != chunks[i - 1].end_sample:
            errors.append(f"chunk {i}: gap/overlap at sample {chunk.start_sample}")
        if not chunk.forced:
            crossed = _crossed(intervals, chunk.end)
            if crossed:
                errors.append(
                    f"chunk {i}: non-forced cut {chunk.end:.3f}s crosses "
                    f"{crossed[:2]}"
                )
    return errors


def drop_short_silent_tail(
    chunks: list[Chunk],
    intervals: list[tuple[float, float]],
    min_chunk_duration: float,
) -> tuple[list[Chunk], Chunk | None]:
    """Drop a final chunk shorter than ``min_chunk_duration`` if it is silent.

    A tiny trailing unit is useless to send to a model and would inflate the
    unit count (and likely the Excluded count).  Only pure-silence tails are
    dropped; a short tail containing reference speech is retained.
    """
    if len(chunks) <= 1:
        return chunks, None
    last = chunks[-1]
    if last.duration >= min_chunk_duration - EPS:
        return chunks, None
    if any(s < last.end - EPS and e > last.start + EPS for s, e in intervals):
        return chunks, None
    return chunks[:-1], last


def summarize_chunks(chunks: list[Chunk]) -> dict:
    return {
        "num_chunks": len(chunks),
        "num_forced": sum(1 for c in chunks if c.forced),
        "total_duration": round(sum(c.duration for c in chunks), 6),
        "min_duration": round(min((c.duration for c in chunks), default=0.0), 6),
        "max_duration": round(max((c.duration for c in chunks), default=0.0), 6),
    }
