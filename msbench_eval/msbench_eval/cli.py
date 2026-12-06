"""Command line interface: download / prepare / score / report."""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .audio import TARGET_SR, probe, write_chunk
from .chunking import (ChunkParams, drop_short_silent_tail, plan_chunks,
                       verify_chunks)
from .data import DataDir, HF_REPO, download_dataset, load_records, subset_records
from .metrics import UnitForScoring, build_hypothesis, build_reference, compute_metrics, speech_seconds
from .predictions import load_expected_units, load_predictions
from .report import ReportInput, UnitMeta, leaderboard_row, write_outputs
from .textgrid import read_intervals
from .units import Verdict, classify_unit


def _progress(iterable, desc: str):
    try:
        from tqdm import tqdm
        return tqdm(iterable, desc=desc)
    except ImportError:
        return iterable


def _parse_keys(value: str | None) -> list[str] | None:
    if not value:
        return None
    return [part.strip() for part in value.split(",") if part.strip()]


def _read_intervals(path: str | Path):
    return read_intervals(path)


def _data_version(data_dir: Path) -> str:
    info = Path(data_dir) / "download_info.json"
    if info.is_file():
        try:
            payload = json.loads(info.read_text(encoding="utf-8"))
            return f"{payload.get('repo', '')}@{payload.get('commit_sha') or payload.get('revision', '')}"
        except Exception:  # noqa: BLE001
            pass
    return f"msbench_eval-{__version__}"


# ---------------------------------------------------------------------------
# download
# ---------------------------------------------------------------------------
def cmd_download(args) -> int:
    out = download_dataset(args.out, repo=args.repo, revision=args.revision)
    print(f"dataset downloaded to {out}")
    print("Tip: set HF_ENDPOINT=https://hf-mirror.com if huggingface.co is unreachable.")
    return 0


# ---------------------------------------------------------------------------
# prepare
# ---------------------------------------------------------------------------
def _plan_recording(record: dict, data: DataDir, params: ChunkParams):
    audio = data.audio_path(record)
    textgrid = data.textgrid_path(record)
    info = probe(audio)
    intervals = [(iv.start, iv.end) for iv in _read_intervals(textgrid)]
    chunks = plan_chunks(float(info.duration), intervals, info.samplerate, params)
    errors = verify_chunks(chunks, intervals, float(info.duration), info.samplerate, params)
    if errors:
        raise RuntimeError(f"{record['recording_id']}: chunk invariant violated: {errors[:3]}")
    chunks, dropped = drop_short_silent_tail(chunks, intervals, params.min_chunk_duration)
    return audio, textgrid, info, intervals, chunks, dropped


def _unit_id_for(record: dict, index: int, num_chunks: int) -> str:
    return record["key"] if num_chunks == 1 else f"{record['key']}__part{index:04d}"


def cmd_prepare(args) -> int:
    params = ChunkParams(
        max_duration=args.max_duration,
        min_silence=args.min_silence,
        search_window=args.search_window,
        boundary_margin=args.boundary_margin,
        min_chunk_duration=args.min_chunk_duration,
    )
    params.validate()

    records = subset_records(load_records(args.recordings_manifest),
                             keys=_parse_keys(args.keys), limit=args.limit)
    data = DataDir(args.data_dir, wav_scp=args.wav_scp)
    data.validate(records, verbose=True)

    # Phase 1: plan everything first so --strict-silence can fail without
    # leaving a partially written output directory.
    plans = []
    forced_units = []
    dropped_tails = []
    for record in _progress(records, "plan"):
        audio, textgrid, info, intervals, chunks, dropped = _plan_recording(
            record, data, params)
        if dropped is not None:
            dropped_tails.append({
                "recording_id": record["recording_id"],
                "start": round(dropped.start, 6),
                "end": round(dropped.end, 6),
                "duration": round(dropped.duration, 6),
            })
        for chunk in chunks:
            unit_id = _unit_id_for(record, chunk.index, len(chunks))
            if chunk.forced:
                forced_units.append({
                    "unit_id": unit_id,
                    "recording_id": record["recording_id"],
                    "cut": round(chunk.end, 6),
                    "crossed": [[round(s, 6), round(e, 6)] for s, e in chunk.crossed[:10]],
                })
        plans.append((record, audio, textgrid, info, intervals, chunks, dropped))

    if forced_units and args.strict_silence:
        print("ERROR: --strict-silence found forced cuts:", file=sys.stderr)
        for item in forced_units[:20]:
            print(f"  {item['recording_id']} @ {item['cut']}s crosses {item['crossed']}",
                  file=sys.stderr)
        return 2

    # Phase 2: write audio and the units manifest.
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    units_path = out_dir / "units.jsonl"
    per_dataset: dict[str, dict] = defaultdict(lambda: {"recordings": 0, "units": 0, "forced": 0})
    n_units = 0
    with units_path.open("w", encoding="utf-8") as manifest:
        for record, audio, textgrid, info, intervals, chunks, _dropped in _progress(plans, "write"):
            dataset = record["source_dataset"]
            per_dataset[dataset]["recordings"] += 1
            for chunk in chunks:
                unit_id = _unit_id_for(record, chunk.index, len(chunks))
                out_wav = out_dir / f"{unit_id}.wav"
                written = write_chunk(
                    audio, chunk.start_sample, chunk.end_sample, out_wav,
                    policy=args.audio_policy, dataset=dataset,
                    target_sr=args.target_sr,
                )
                warnings = []
                if chunk.forced:
                    warnings.append(
                        f"forced cut at {chunk.end:.3f}s crosses "
                        f"{len(chunk.crossed)} reference interval(s)"
                    )
                    per_dataset[dataset]["forced"] += 1
                row = {
                    "unit_id": unit_id,
                    "key": record["key"],
                    "recording_id": record["recording_id"],
                    "source_dataset": dataset,
                    "window": {"start": round(chunk.start, 6), "end": round(chunk.end, 6)},
                    "duration": round(chunk.duration, 6),
                    "sample_rate": written["sample_rate"],
                    "channels": written["channels"],
                    "audio_path": str(out_wav.name),
                    "source_audio_path": str(audio),
                    "source_textgrid_path": str(textgrid),
                    "cut_reason": chunk.reason,
                    "forced": chunk.forced,
                    "warnings": warnings,
                }
                manifest.write(json.dumps(row, ensure_ascii=False) + "\n")
                n_units += 1
                per_dataset[dataset]["units"] += 1

    summary = {
        "schema_version": "1.0",
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "data_dir": str(Path(args.data_dir).resolve()),
        "audio_policy": args.audio_policy,
        "target_sr": args.target_sr,
        "params": {
            "max_duration": params.max_duration,
            "min_silence": params.min_silence,
            "search_window": params.search_window,
            "boundary_margin": params.boundary_margin,
            "min_chunk_duration": params.min_chunk_duration,
        },
        "num_recordings": len(plans),
        "num_units": n_units,
        "num_forced_units": len(forced_units),
        "forced_units": forced_units,
        "num_dropped_tail_units": len(dropped_tails),
        "dropped_tail_units": dropped_tails,
        "per_dataset": dict(sorted(per_dataset.items())),
    }
    (out_dir / "prepare_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"wrote {n_units} units from {len(plans)} recordings -> {out_dir}")
    if forced_units:
        print(f"WARNING: {len(forced_units)} forced cut(s); see prepare_summary.json")
    if dropped_tails:
        print(f"dropped {len(dropped_tails)} short silent tail(s) < "
              f"{params.min_chunk_duration}s; see prepare_summary.json")
    return 0


# ---------------------------------------------------------------------------
# score
# ---------------------------------------------------------------------------
def _diagnostics_dict(unit) -> dict:
    diag = unit.diagnostics
    return {
        "api_status": diag.api_status,
        "finish_reason": diag.finish_reason,
        "generated_tokens": diag.generated_tokens,
        "max_new_tokens": diag.max_new_tokens,
        "invalid_timeline": unit.invalid_timeline,
        "protocol_incomplete": diag.protocol_incomplete,
        "missing_speaker": unit.missing_speaker,
    }


def cmd_score(args) -> int:
    records = load_records(args.recordings_manifest)
    data = DataDir(args.data_dir, wav_scp=args.wav_scp)
    predictions, system = load_predictions(args.predictions, records)
    system = args.system or system or Path(args.predictions).stem

    expected = load_expected_units(args.expected_units, records) if args.expected_units else None
    if expected is not None:
        expected_ids = {unit.unit_id for unit in expected}
        extra = sorted({u.unit_id for u in predictions} - expected_ids)
        if extra:
            raise ValueError(
                f"predictions contain {len(extra)} unit(s) not in --expected-units: {extra[:5]}"
            )

    record_by_key = {row["key"]: row for row in records}
    intervals_cache: dict[str, list] = {}

    def intervals_for(key: str):
        if key not in intervals_cache:
            intervals_cache[key] = _read_intervals(
                data.textgrid_path(record_by_key[key]))
        return intervals_cache[key]

    # Validate only the recordings actually touched by predictions/expected.
    touched_keys = {u.recording["key"] for u in predictions}
    if expected is not None:
        touched_keys |= {u.recording["key"] for u in expected}
    touched = [record_by_key[key] for key in sorted(touched_keys)]
    data.validate(touched, verbose=True, require_audio=False)

    metas: list[UnitMeta] = []
    kept: list[UnitForScoring] = []
    verdicts: dict = {}

    for unit in _progress(predictions, "classify"):
        reference = build_reference(
            intervals_for(unit.recording["key"]),
            unit.window_start, unit.window_end,
        )
        ref_speech = speech_seconds(reference.rttm)
        ref_text = " ".join(text for _, _, _, text in reference.stm)
        verdict = classify_unit(
            unit,
            lang_check=not args.no_lang_check,
            ref_text=ref_text,
            ignore_ref_repeat=args.soft_deg_ignore_ref_repeat,
        )
        verdicts[unit.unit_id] = verdict
        metas.append(UnitMeta(
            unit_id=unit.unit_id,
            recording=unit.recording,
            window_start=unit.window_start,
            window_end=unit.window_end,
            verdict=verdict,
            ref_speech_seconds=ref_speech,
            language=unit.language,
            missing=False,
            diagnostics=_diagnostics_dict(unit),
            raw_len=len(unit.raw_output),
            source_line=unit.source_line,
        ))
        if verdict.excluded:
            continue
        segments = [
            {"start": seg.start, "end": seg.end,
             "speaker": seg.speaker, "text": seg.text}
            for seg in unit.segments
        ]
        hypothesis = build_hypothesis(segments, unit.diarization, unit.window_length)
        kept.append(UnitForScoring(unit.unit_id, reference, hypothesis, ref_speech))

    if expected is not None:
        submitted = {u.unit_id for u in predictions}
        for exp in expected:
            if exp.unit_id in submitted:
                continue
            reference = build_reference(
                intervals_for(exp.recording["key"]), exp.window_start, exp.window_end)
            verdict = Verdict("no_output", True, "missing prediction (expected unit)")
            verdicts[exp.unit_id] = verdict
            metas.append(UnitMeta(
                exp.unit_id, exp.recording, exp.window_start, exp.window_end,
                verdict, speech_seconds(reference.rttm), missing=True,
            ))

    # Total benchmark reference speech (used for coverage percentages).
    total_ref_speech = 0.0
    missing_tg = 0
    for record in records:
        try:
            intervals = intervals_for(record["key"])
        except FileNotFoundError:
            missing_tg += 1
            continue
        total_ref_speech += speech_seconds(
            build_reference(intervals, 0.0, float(record["duration_seconds"])).rttm)
    if missing_tg:
        print(f"WARNING: {missing_tg} TextGrid(s) missing; coverage total covers available files")

    if not args.skip_der and shutil.which("perl") is None:
        print("WARNING: perl not found; DER will be skipped. "
              "Install perl or pass --skip-der.", file=sys.stderr)

    out_dir = Path(args.out)
    metrics = compute_metrics(
        kept, out_dir,
        tcp_collar=args.tcp_collar,
        der_collar=args.der_collar,
        skip_der=args.skip_der,
    )
    overall = write_outputs(ReportInput(
        out_dir=out_dir,
        system=system,
        records=records,
        units=metas,
        metrics=metrics,
        total_ref_speech_seconds=total_ref_speech,
        data_version=_data_version(Path(args.data_dir)),
    ))

    print()
    print(f"=== {system} ===")
    for metric in ("der", "cpwer", "tcpwer", "wer"):
        value = overall[metric]
        shown = "n/a" if value is None else f"{value * 100:.2f}%"
        print(f"  {metric.upper():7s} {shown}")
    print(f"  units: {overall['scored_units']} scored, "
          f"{overall['excluded_units']} excluded, "
          f"{overall['soft_degradation_units']} soft-degradation, "
          f"{overall['total_units']} total")
    print(f"  coverage: {overall['coverage']['recordings']['covered']}/"
          f"{overall['coverage']['recordings']['total']} recordings")
    print(f"  results -> {out_dir}")
    print(leaderboard_row(system, overall))
    return 0


# ---------------------------------------------------------------------------
# report
# ---------------------------------------------------------------------------
def cmd_report(args) -> int:
    results = Path(args.results)
    overall_path = results / "overall.json"
    if not overall_path.is_file():
        print(f"ERROR: {overall_path} not found", file=sys.stderr)
        return 2
    overall = json.loads(overall_path.read_text(encoding="utf-8"))
    system = overall.get("system", results.name)
    if args.markdown:
        print(leaderboard_row(system, overall))
        return 0
    print(f"=== {system} ===")
    for metric in ("der", "cpwer", "tcpwer", "wer"):
        value = overall.get(metric)
        print(f"  {metric.upper():7s} " + ("n/a" if value is None else f"{value * 100:.2f}%"))
    print(f"  Excluded {overall.get('excluded_units', 0)}, "
          f"soft-degradation {overall.get('soft_degradation_units', 0)}, "
          f"scored {overall.get('scored_units', 0)}/{overall.get('total_units', 0)}")
    return 0


# ---------------------------------------------------------------------------
# parser
# ---------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="msbench-eval",
        description="MS-Bench evaluation toolkit (DER / cpWER / tcpWER / WER)",
    )
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("download", help="download the MS-Bench dataset from Hugging Face")
    p.add_argument("--out", required=True)
    p.add_argument("--repo", default=HF_REPO)
    p.add_argument("--revision", default="main")
    p.set_defaults(func=cmd_download)

    p = sub.add_parser("prepare", help="silence-aware chunking for inference")
    p.add_argument("--data-dir", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--max-duration", type=float, required=True)
    p.add_argument("--min-silence", type=float, default=0.1)
    p.add_argument("--search-window", type=float, default=120.0)
    p.add_argument("--boundary-margin", type=float, default=0.02)
    p.add_argument("--min-chunk-duration", type=float, default=10.0)
    p.add_argument("--strict-silence", action="store_true",
                   help="fail instead of emitting a forced cut")
    p.add_argument("--audio-policy", choices=["standard", "keep"], default="standard")
    p.add_argument("--target-sr", type=int, default=TARGET_SR)
    p.add_argument("--wav-scp", default=None)
    p.add_argument("--recordings-manifest", default=None)
    p.add_argument("--keys", default=None)
    p.add_argument("--limit", type=int, default=None)
    p.set_defaults(func=cmd_prepare)

    p = sub.add_parser("score", help="score a unified prediction JSONL")
    p.add_argument("--predictions", required=True)
    p.add_argument("--data-dir", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--system", default=None)
    p.add_argument("--expected-units", default=None)
    p.add_argument("--tcp-collar", type=float, default=5.0)
    p.add_argument("--der-collar", type=float, default=0.5)
    p.add_argument("--no-lang-check", action="store_true")
    p.add_argument("--skip-der", action="store_true")
    p.add_argument("--soft-deg-ignore-ref-repeat", action="store_true",
                   help="do not count a repetition as soft degradation when the "
                        "reference contains the same repetition run")
    p.add_argument("--wav-scp", default=None)
    p.add_argument("--recordings-manifest", default=None)
    p.set_defaults(func=cmd_score)

    p = sub.add_parser("report", help="print a stored result")
    p.add_argument("--results", required=True)
    p.add_argument("--markdown", action="store_true")
    p.set_defaults(func=cmd_report)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (ValueError, FileNotFoundError, KeyError) as exc:
        # User-facing input/data errors: show a one-line message instead of a
        # traceback.  Programming errors (RuntimeError/AssertionError) still
        # surface their traceback for debugging.
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
