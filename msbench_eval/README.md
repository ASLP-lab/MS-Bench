# msbench_eval — Standalone MS-Bench Evaluation Toolkit

Compute **DER / cpWER / tcpWER / WER** for multi-speaker ASR, and report
**Excluded units / Soft-degradation units**. The toolkit also provides
**silence-aware chunking** built from reference TextGrids for recordings that
exceed a model's per-request input limit.

It performs chunking and scoring only; model inference is not included. The
workflow is:

```text
download/prepare data → (optional) silence-aware chunking → run your model per unit
→ unified prediction JSONL → score → report
```

- Data: Hugging Face `ASLP-lab/MS-Bench` (99 recordings, ~12.5 GB) plus a
  bundled 99-row canonical manifest.
- Metrics backend: `meeteval==0.4.3`; DER uses md-eval-22 (0.5 s collar),
  matching the benchmark protocol.
- I/O contract: [`docs/io_spec.md`](docs/io_spec.md).

---

## Installation

```bash
cd msbench_eval
python -m pip install -e .          # or: pip install -r requirements.txt
```

Dependencies: `meeteval==0.4.3`, `numpy`, `soundfile`, `soxr`,
`huggingface_hub`. **DER requires `perl`** (meeteval bundles
`md-eval-22.pl`).

If `huggingface.co` is unreachable, use a mirror:

```bash
export HF_ENDPOINT=https://hf-mirror.com
```

## Quick start

### 1. Download the data (or point to a local copy)

```bash
msbench-eval download --out ./MS-Bench
# layout: wav/<key>.wav  textGrid/<key>.TextGrid  metadata/metadata.json
```

If you already have the data locally (either the HF layout or the legacy
prepared layout `audio/<flat>.wav` + `textgrids/<dataset>__<key>.TextGrid`),
skip this step and pass the directory via `--data-dir`. An arbitrary audio
path can be supplied with `--wav-scp`.

### 2. (Optional) silence-aware chunking by model limit

```bash
# Example: the model accepts at most 5 minutes per request
msbench-eval prepare \
  --data-dir ./MS-Bench \
  --out ./chunks_5min \
  --max-duration 300 \
  --audio-policy standard          # default: 16 kHz mono; "keep" preserves input
```

Outputs: `chunks_5min/<unit_id>.wav`, `units.jsonl`,
`prepare_summary.json`. Cut points are searched only inside reference
TextGrid silence. If no usable silence exists, the audio is hard-cut at the
target and marked `forced_cut`; `--strict-silence` makes this an error.

See [`docs/io_spec.md` §5](docs/io_spec.md#5-silence-aware-chunking-prepare)
for the algorithm.

If the model can process the full recording, **prepare is not needed**; run
inference on the whole recording directly.

### 3. Model inference → unified prediction JSONL

One line per inference unit (whole recording or one chunk). Minimal example:

```json
{
  "recording_id": "aishell4::M_R003S01C01",
  "unit_id": "M_R003S01C01",
  "language": "Chinese",
  "segments": [
    {"start": 1.23, "end": 3.45, "speaker": "S1", "text": "你好"},
    {"start": 3.50, "end": 5.10, "speaker": "S2", "text": "hello"}
  ]
}
```

- Timestamps are **unit-local** seconds starting at 0.
- For chunked inference, add `"window": {"start": 0, "end": 300}` (matching
  `units.jsonl`) and emit one line per chunk.
- Also provide `raw_output` (raw model text) and `diagnostics`
  (`finish_reason`, token counts, API status, ...). The toolkit uses them for
  repetition-degradation and truncation-based Excluded/Soft-deg decisions.
- The model may declare `language` (e.g. `"Portuguese"`) for language
  consistency checks; without it, script detection is used.

See [`docs/io_spec.md` §4](docs/io_spec.md#4-unified-prediction-format) for
all fields.

A converter from an existing output typically takes a dozen lines:

```python
import json

with open("pred.jsonl", "w", encoding="utf-8") as f:
    for rec in my_model_outputs:        # your per-unit outputs
        payload = {
            "recording_id": rec["key"],             # or dataset::key
            "unit_id": rec.get("unit_id", rec["key"]),
            "window": rec.get("window"),            # {start,end} for chunks
            "language": rec.get("language"),        # recommended
            "segments": rec["segments"],            # [{"start","end","speaker","text"}]
            "raw_output": rec.get("raw_text", ""),  # recommended
            "diagnostics": {
                "api_status": rec.get("status", "success"),
                "finish_reason": rec.get("finish_reason", ""),
                "generated_tokens": rec.get("generated_tokens"),
                "max_new_tokens": rec.get("max_new_tokens"),
            },
        }
        f.write(json.dumps(payload, ensure_ascii=False) + "\n")
```

`examples/predictions_example.jsonl` is a ready-to-inspect example.
For a smoke test, reference-derived identity predictions can be generated:

```bash
python tools/make_identity_predictions.py \
  --data-dir ./MS-Bench --keys MTG_32054 --permute-speakers \
  --out /tmp/identity.jsonl
```

### 4. Score

```bash
msbench-eval score \
  --predictions /tmp/identity.jsonl \
  --data-dir ./MS-Bench \
  --out ./results/MyModel \
  --system MyModel
```

When the `prepare` unit manifest is available, add
`--expected-units ./chunks_5min/units.jsonl`: missing units are counted as
excluded units with no output (paper-style accounting). Without it, only the
submitted units are scored and coverage is reported.

Outputs:

```text
results/MyModel/
├── overall.json          # four metrics + Excluded/Soft-deg + coverage
├── per_unit.csv
├── per_recording.csv
├── per_dataset.csv
├── per_condition.csv     # micro averages per P/O/S/T/N tier
├── exclusions.csv
├── summary.md
├── stm/  rttm/           # auditable intermediate files
└── der_md_eval.stderr.log
```

Metrics in `overall.json` are **[0,1] fractions** (benchmark protocol);
`summary.md` and the terminal display percentages.

### 5. Print an existing result

```bash
msbench-eval report --results ./results/MyModel
msbench-eval report --results ./results/MyModel --markdown   # paper-style row
```

---

## Metrics and unit accounting

- **DER**: md-eval-22 with a 0.5 s collar.
- **cpWER**: meeteval with optimal speaker permutation.
- **tcpWER**: meeteval with a 5 s collar.
- **WER**: speaker-agnostic (each unit is merged into one SISO stream).
- Aggregation: `sum(errors) / sum(length)`; DER uses
  `sum(error_time) / sum(scored_speaker_time)` (micro average).
- **Inference unit** = the audio segment submitted in one independent request.
  Each unit is scored separately; the reference is clipped to `window` and
  rebased.
- **Excluded units**: units that are not scored because the output is refused, truncated, malformed,
  missing, or in the wrong language. See [Inference units and excluded audio](../docs/unit-accounting.md)
  for the per-system summary. The raw `kind` values are defined in the
  [I/O specification](docs/io_spec.md).
- **Soft-degradation units**: parseable outputs with repetition collapse
  (a character repeated ≥20 times, a 2–30 character phrase repeated ≥8 times,
  or repetition continuing to the end of the output); **kept in scoring** and
  only counted.
  The default detector ignores the reference. If the reference itself repeats
  (natural speech), a faithful copy is also counted; use
  `--soft-deg-ignore-ref-repeat` to suppress reference-inherent repetitions.

Text normalization: Chinese characters are split per character, other text
per word; uppercase; punctuation removed; `<...>`/`[...]` tags stripped first.
Reference and hypothesis share the same function.

---

## Data and IDs

HF files are key-only (e.g. `wav/S01.wav`). The official metadata is a JSON
array at [`metadata/metadata.json`](https://huggingface.co/datasets/ASLP-lab/MS-Bench/blob/main/metadata/metadata.json),
mirrored in this repository as `benchmark/metadata.json`. The toolkit's bundled
manifest also retains source `dataset::key` IDs and recording context absent
from the official JSON. In the HF release, Real-TSE keys were renamed
(`中国人__ -> Chinese__`, `外国人__ -> English__`). The toolkit accepts any of the following and
normalizes it:

- HF key: `Chinese__20260511下午-4`, `S01`, `MTG_32041`
- `dataset::key`: `Real-TSE-Challenge::中国人__20260511下午-4`, `chime6::S01`
- Prepared-package flat stem: `Real-TSE-Challenge__zh__20260511pm-2`

The 99-row mapping lives in `msbench_eval/data/recordings.jsonl` and can be
updated from the official HF metadata while retaining the bundled recording context:

```bash
python tools/build_recordings_manifest.py
```

---

## FAQ

**Q: `prepare` reports a `forced cut`.**
There is no reference silence of at least `--min-silence` inside that window
(common for dense overlapping conversations with a 60 s limit). The cut is
placed at the target and the crossed reference intervals are recorded. For a
formal evaluation, increase `--max-duration`, decrease `--min-silence`, or use
`--strict-silence` and handle the recording manually.

**Q: DER is empty for a recording.**
For very short units there is no scoreable speech after applying the 0.5 s
collar and md-eval would divide by zero. The unit is skipped and counted in
`der_skipped_units`; the rest of the evaluation continues.

**Q: The model emits dozens of speakers and cpWER reports `Are you sure?`.**
The toolkit raises meeteval's 20-speaker sanity guard to 512 and expands the
fallback keys (`MSBENCH_MAX_SPEAKERS` can override). If you exceed 512
speakers, inspect the output for degeneration.

**Q: The reference language is Portuguese but English output is not caught.**
Without a declared `language` only the script can be detected, and Latin
languages are indistinguishable. Have the converter write the model's dominant
language into `language` for exact comparison.

**Q: Can I score a partial download?**
Yes. `score` validates only the recordings touched by the predictions; the
coverage denominator uses locally available TextGrids and a warning is
printed if some are missing.

---

## Verification

```bash
# unit + synthetic end-to-end tests (offline)
python -m pytest -q

# real-data smoke test (point MSBENCH_DATA_DIR at a local dataset)
MSBENCH_DATA_DIR=/path/to/MS-Bench python -m pytest -q tests/test_real_data.py
```

The metric backend is pinned to `meeteval==0.4.3` + md-eval-22.

## Citation

When using this toolkit or the MS-Bench data, please cite the MS-Bench paper
(arXiv:2610.25824) and the original papers of the source datasets. Data
licenses follow the source datasets; code licensing follows the final license
of the MS-Bench repository.
