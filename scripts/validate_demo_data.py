#!/usr/bin/env python3
"""Validate demo data, paper tables, and representative assets."""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

from build_demo_data import ROOT, SAMPLE, SUMMARY, derive, load_rows

EXPECTED_TIERS = {
    "P": {"P0": 27, "P1": 29, "P2": 33, "P3": 10},
    "O": {"O0": 23, "O1": 22, "O2": 10, "O3": 26, "O4": 18},
    "S": {"S0": 9, "S1": 12, "S2": 31, "S3": 47},
    "T": {"T0": 10, "T1": 16, "T2": 39, "T3": 34},
    "N": {"N0": 7, "N1": 5, "N2": 25, "N3": 62},
}
EXPECTED_SYSTEMS = ["moss_pro", "moss", "qwen_omni", "vibevoice", "pyannote_qwen", "doubao", "soulx"]
WORD_LEVEL_SYSTEMS = ["elevenlabs_scribe_v2", "nemotron_35_transcribe"]
ADDITIONAL_SYSTEMS = WORD_LEVEL_SYSTEMS + ["dots_scribe_15min"]


def fail(message: str) -> None:
    raise AssertionError(message)


def validate_predictions(examples: list[dict], leaderboard: list[dict]) -> None:
    data = json.loads((ROOT / 'demo-data/case_predictions.json').read_text(encoding='utf-8'))
    systems = [row['system_id'] for row in leaderboard]
    if data['systems'] != [{'id': row['system_id'], 'name': row['system']} for row in leaderboard]:
        fail('Comparison model IDs and names must match the leaderboard')
    if [case['recording_id'] for case in data['cases']] != [example['recording_id'] for example in examples]:
        fail('Predictions must cover every audio example exactly once and in gallery order')
    for case, example in zip(data['cases'], examples):
        label = example['recording_id']
        for field in ('slug', 'clip_start_seconds', 'clip_duration_seconds'):
            if case[field] != example[field]:
                fail(f'{label}: prediction {field} differs from the audio example')
        if [output['system_id'] for output in case['outputs']] != systems:
            fail(f'{label}: missing or duplicated model output')
        for output in case['outputs']:
            if output['status'] not in {'available', 'partial', 'invalid', 'missing', 'unmapped', 'failed'}:
                fail(f'{label}: unknown prediction status')
            if output['status'] == 'failed' and (output['segments'] or not output['warnings']):
                fail(f'{label}: failed inference must explain why it has no transcript')
            if output['system_id'] == 'dots_scribe_15min':
                if not output['segments'] or len(output['sources']) != 1:
                    fail(f'{label}: expected one dots.scribe source covering the audio example')
                source = output['sources'][0]
                if source.get('independent_window') is not True or source.get('whole_recording') is not False:
                    fail(f'{label}: dots.scribe examples must identify their independent input')
                length = source['source_duration_seconds']
                start = source['source_start_seconds']
                offset = case['clip_start_seconds'] - start
                if not (0 <= offset and offset + case['clip_duration_seconds'] <= length <= 900):
                    fail(f'{label}: example falls outside the dots.scribe input')
                partial = source['finish_reason'] == 'length'
                if source['finish_reason'] not in {'stop', 'length'} or output['status'] != ('partial' if partial else 'available'):
                    fail(f'{label}: dots.scribe output status differs from its source')
                if partial and not output['warnings']:
                    fail(f'{label}: truncated dots.scribe output needs an explanation')
            for segment in output['segments']:
                index = segment['source_unit']
                if not isinstance(index, int) or not 0 <= index < len(output['sources']):
                    fail(f'{label}: invalid prediction source index')
                offset = output['sources'][index]['source_start_seconds']
                if offset is None or not math.isfinite(offset):
                    fail(f'{label}: playable prediction has no source offset')
                start, end = segment['start'], segment['end']
                if not all(math.isfinite(time) for time in (start, end)):
                    fail(f'{label}: non-finite prediction interval')
                point = output['system_id'] in WORD_LEVEL_SYSTEMS and end == start
                intersects = (0 <= start < case['clip_duration_seconds'] if point else
                              end > start and end > 0 and start < case['clip_duration_seconds'])
                if segment['valid_timing'] and not intersects:
                    fail(f'{label}: prediction does not intersect the audio example')
                if not isinstance(segment['text'], str) or not isinstance(segment['speaker'], str):
                    fail(f'{label}: invalid prediction text or speaker')


def main() -> None:
    rows = load_rows()
    ids = [row["recording_id"] for row in rows]
    if len(rows) != 99 or len(set(ids)) != 99:
        fail("Canonical metadata must contain 99 unique recording_id values")
    for row in rows:
        for field in ("source_dataset", "language", "scenario", "recording_device", "duration_seconds", "conditions"):
            if field not in row:
                fail(f"{row.get('recording_id', '<unknown>')}: missing {field}")
        if not math.isfinite(row["duration_seconds"]) or row["duration_seconds"] <= 0:
            fail(f"{row['recording_id']}: invalid duration_seconds")
        for axis, tier in row["conditions"].items():
            if tier not in EXPECTED_TIERS.get(axis, {}):
                fail(f"{row['recording_id']}: invalid {axis} tier {tier}")

    derived_sample, derived_summary = derive(rows)
    sample = json.loads(SAMPLE.read_text(encoding="utf-8"))
    summary = json.loads(SUMMARY.read_text(encoding="utf-8"))
    if sample != derived_sample:
        fail("demo-data/sample_metadata.json is not derived from benchmark/metadata.json")
    for key in ("recordings", "language_distribution", "scenario_distribution", "condition_distribution"):
        if summary[key] != derived_summary[key]:
            fail(f"demo-data/summary.json mismatch: {key}")
    if summary["condition_distribution"] != EXPECTED_TIERS:
        fail("Condition distribution does not match the paper")

    leaderboard = json.loads((ROOT / "demo-data/leaderboard.json").read_text(encoding="utf-8"))
    if [row["system_id"] for row in leaderboard] != EXPECTED_SYSTEMS + ADDITIONAL_SYSTEMS:
        fail("Leaderboard must contain the seven paper systems and all three additional evaluations")
    dots = next(row for row in leaderboard if row["system_id"] == "dots_scribe_15min")
    soulx = next(row for row in leaderboard if row["system_id"] == "soulx")
    if soulx["system"] != "SoulX-Transcriber (5-min segments)" or dots["system"] != "dots.scribe (15-min segments)":
        fail("Segment durations must be visible in both system names")
    if dots.get("paper_comparable") is not False or dots.get("unit_type") != "segment" or dots.get("max_duration_seconds") != 900:
        fail("dots.scribe uses independently scored segments up to 15 minutes")
    if (dots.get("total_units"), dots.get("scored_units"), dots.get("excluded")) != (192, 172, 20):
        fail("dots.scribe unit counts do not match the evaluation")
    if "soft_degradation" not in dots or dots["soft_degradation"] is not None:
        fail("Soft degradation was not assessed for dots.scribe")
    for metric in ("der", "cpwer", "tcpwer", "wer"):
        if type(dots.get(metric)) not in (float, int) or not math.isfinite(dots[metric]) or dots[metric] < 0:
            fail(f"Invalid dots.scribe {metric}")
    if any(row["system"] == "DiaScriber" for row in leaderboard):
        fail("DiaScriber must not appear in the paper main table")

    diagnostics = json.loads((ROOT / "demo-data/condition_results.json").read_text(encoding="utf-8"))
    if [row["id"] for row in diagnostics["systems"]] != EXPECTED_SYSTEMS:
        fail("Diagnostic systems do not align with leaderboard stable IDs")
    if len(diagnostics["acoustic"]["series"]) != 3:
        fail("Acoustic diagnostics must include lexical, attribution, and R_time series")

    examples = json.loads((ROOT / "demo-data/representative_examples.json").read_text(encoding="utf-8"))
    if len(examples) != 12 or len({example["recording_id"] for example in examples}) != 12:
        fail("Reference gallery must contain twelve unique recordings")
    if len({example["slug"] for example in examples}) != len(examples):
        fail("Reference gallery slugs must be unique")
    if any(example["slug"] in {"japanese", "glasses", "many-speakers"} for example in examples):
        fail("Removed examples must not appear in the reference gallery")
    added = {example["slug"]: example for example in examples if example["slug"].startswith("english-")}
    if len(added) != 4 or any(example["language"] != "English" for example in added.values()):
        fail("Reference gallery must include four selected English examples")
    if not any(example["conditions"]["P"] == "P3" for example in examples):
        fail("Reference gallery must include a P3 case")
    canonical = {row["recording_id"]: row for row in rows}
    for example in examples:
        recording_id = example["recording_id"]
        if recording_id not in canonical:
            fail(f"Unknown representative recording_id: {recording_id}")
        if example["conditions"] != canonical[recording_id]["conditions"]:
            fail(f"{recording_id}: representative conditions differ from canonical metadata")
        if example.get("key") != canonical[recording_id]["key"]:
            fail(f"{recording_id}: example key differs from official HF metadata")
        for field in ("audio", "textgrid"):
            asset = ROOT / example[field]
            if asset.stem != example["key"]:
                fail(f"{recording_id}: {field} filename must use its official HF key")
            if not asset.is_file():
                fail(f"{recording_id}: missing {field} asset {example[field]}")
        for field in ("num_speakers", "overlap_ratio", "speaker_similarity_max", "speaker_switch_q25", "noise_difficulty"):
            if not math.isclose(example["stats"][field], canonical[recording_id][field], abs_tol=1e-6):
                fail(f"{recording_id}: displayed {field} differs from benchmark metadata")
        source_duration = example["source_duration_seconds"]
        if not math.isclose(source_duration, canonical[recording_id]["duration_seconds"], abs_tol=.1):
            fail(f"{recording_id}: source duration differs from benchmark metadata")
        expected_scope = "full_recording" if source_duration < 600 else "excerpt"
        expected_duration = source_duration if source_duration < 600 else 299.9
        if example["audio_scope"] != expected_scope or not math.isclose(example["clip_duration_seconds"], expected_duration, abs_tol=.001):
            fail(f"{recording_id}: short recordings must be whole; long recordings use five-minute excerpts")
        for segment in example["timeline"]:
            if segment["start"] < 0 or segment["end"] < segment["start"] or segment["end"] > example["clip_duration_seconds"] + 0.5:
                fail(f"{recording_id}: invalid timeline interval {segment}")
        clip = example["clip_stats"]
        speakers = {segment["speaker"] for segment in example["timeline"]}
        if clip["speakers"] != len(speakers):
            fail(f"{recording_id}: excerpt speaker count does not match timeline")
        regions = example["overlap_regions"]
        boundaries = sorted({time for segment in example["timeline"]
                             for time in (segment["start"], segment["end"])})
        expected_overlap = reference_speech = 0.0
        peak_speakers = 0
        for start, end in zip(boundaries, boundaries[1:]):
            midpoint = (start + end) / 2
            active = {segment["speaker"] for segment in example["timeline"]
                      if segment["start"] <= midpoint < segment["end"]}
            peak_speakers = max(peak_speakers, len(active))
            if active:
                reference_speech += end - start
            if len(active) >= 2:
                expected_overlap += end - start
        if not math.isclose(reference_speech, clip["reference_speech_seconds"], abs_tol=1e-5):
            fail(f"{recording_id}: excerpt reference speech duration is inconsistent")
        if not math.isclose(expected_overlap, clip["overlap_seconds"], abs_tol=1e-5):
            fail(f"{recording_id}: excerpt overlap annotations omit or duplicate reference overlap")
        if clip["peak_concurrent_speakers"] != peak_speakers:
            fail(f"{recording_id}: peak concurrent speakers is inconsistent")
        expected_ratio = expected_overlap / reference_speech if reference_speech else 0.0
        if not math.isclose(expected_ratio, clip["overlap_ratio"], abs_tol=1e-6):
            fail(f"{recording_id}: excerpt overlap ratio is inconsistent")
        if any(first["end"] > second["start"] for first, second in zip(regions, regions[1:])):
            fail(f"{recording_id}: overlap regions must be sorted and disjoint")
        for region in regions:
            if not (0 <= region["start"] < region["end"] <= example["clip_duration_seconds"]):
                fail(f"{recording_id}: invalid overlap region")
            midpoint = (region["start"] + region["end"]) / 2
            active = {segment["speaker"] for segment in example["timeline"]
                      if segment["start"] <= midpoint < segment["end"]}
            if len(active) < 2 or active != set(region["speakers"]):
                fail(f"{recording_id}: overlap band is inconsistent with reference speakers")
        overlap_duration = sum(region["end"] - region["start"] for region in regions)
        if not math.isclose(overlap_duration, clip["overlap_seconds"], abs_tol=1e-5):
            fail(f"{recording_id}: excerpt overlap duration does not match highlighted bands")
        maximum = example["speaker_similarity"]["maximum"]
        if not math.isclose(maximum["cosine_similarity"], canonical[recording_id]["speaker_similarity_max"], abs_tol=1e-6):
            fail(f"{recording_id}: source similarity maximum differs from benchmark metadata")
        if maximum["mapping_status"] == "merged" and len(set(maximum["reference_speakers"])) != 1:
            fail(f"{recording_id}: merged source pair must refer to the same corrected speaker")
        pair = example["speaker_similarity"]["distinct_reference_pair"]
        if pair and (len(set(pair["speakers"])) != 2 or not set(pair["speakers"]).issubset(speakers)):
            fail(f"{recording_id}: highlighted similarity pair must be two reference speakers in the excerpt")
        for window in example.get("focus_windows", []):
            if not (0 <= window["start"] < window["end"] <= example["clip_duration_seconds"]):
                fail(f"{recording_id}: invalid listening shortcut interval")

    validate_predictions(examples, leaderboard)
    print(f"Validated {len(rows)} recordings, {len(leaderboard)} systems, {len(examples)} representative cases, and {len(examples) * len(leaderboard)} model outputs.")


if __name__ == "__main__":
    try:
        main()
    except (AssertionError, KeyError, TypeError, ValueError) as error:
        print(f"Validation failed: {error}", file=sys.stderr)
        raise SystemExit(1)
