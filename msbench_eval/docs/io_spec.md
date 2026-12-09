# MS-Bench Evaluation Toolkit: Input/Output Specification

This document is the input/output contract for `msbench_eval`. When changing a
schema, a classification rule or a metric definition, update this document
first and the code second.

- Toolkit version: 0.1.0 (`schema_version = 1.0`)
- Metrics backend: meeteval 0.4.3; DER uses md-eval-22
- Time unit: seconds (float); STM/RTTM use 3 decimal places

---

## 1. Dataset layout and resolution

### 1.1 Hugging Face layout

```text
<data-dir>/
├── wav/<key>.wav
├── textGrid/<key>.TextGrid
└── metadata/metadata.json
```

`<key>` is the key used by the HF release (e.g. `S01`, `MTG_32041`,
`Chinese__20260511下午-4`).

### 1.2 Prepared package layout (compatibility)

```text
<data-dir>/
├── audio/<flat>.wav
└── textgrids/<dataset>__<key>.TextGrid
```

Flat-name rule (legacy prepared packages): `:: -> __`,
`中国人 -> zh`, `外国人 -> en`, `下午 -> pm`, `上午 -> am`; other characters
outside `[A-Za-z0-9_.-]` become `_`.
Example: `Real-TSE-Challenge::中国人__20260511下午-2` ->
`Real-TSE-Challenge__zh__20260511pm-2.wav`.

### 1.3 Arbitrary audio paths

`--wav-scp PATH` accepts a Kaldi-style two-column file:

```text
<recording_id or HF key> <wav_path>
```

The scp path takes precedence over directory scanning; TextGrids are still
resolved from `<data-dir>`.

### 1.4 File lookup order

Audio and TextGrid files are tried in this order:

```text
<key>.<ext>
<dataset>__<key>.<ext>
<dataset>::<key> -> <dataset>__<key>.<ext>
flat_name(recording_id).<ext>
<original_key>.<ext>                      # Real-TSE: Chinese__ -> 中国人__
<dataset>__<original_key>.<ext>
```

Audio extensions: `.wav .flac .ogg .mp3 .m4a`; TextGrid: `.TextGrid .textgrid`.
Directory order: audio `wav/ audio/ <root>/`; TextGrid
`textGrid/ textgrid/ textgrids/ <root>/`.

### 1.5 ID resolution

`recording_id` in predictions and unit manifests accepts:

| Form | Example |
|---|---|
| HF key | `S01`, `Chinese__20260511下午-4` |
| `dataset::key` | `chime6::S01`, `Real-TSE-Challenge::中国人__20260511下午-4` |
| Prepared flat stem | `Real-TSE-Challenge__zh__20260511pm-2` |

Values are normalized to the canonical manifest's `key`. Unknown IDs are a
hard error.

### 1.6 Data integrity checks

- `prepare`: checks that audio and TextGrid exist for every selected
  recording; the number of distinct TextGrid tiers should equal
  `num_speakers`, otherwise a warning is printed.
- `score`: checks TextGrids only for recordings touched by predictions or
  expected units (audio is not required).
- A warning is printed if the TextGrid `xmax` exceeds the audio duration by
  more than 1 s, or if the audio has more than 60 s of unannotated tail. This
  does not affect scoring.

---

## 2. Canonical recordings manifest

`msbench_eval/data/recordings.jsonl`, 99 rows, one recording per row:

| Field | Type | Description |
|---|---|---|
| `key` | str | HF file key |
| `recording_id` | str | `source_dataset::original key` |
| `source_dataset` | str | Source dataset name |
| `language` | str | `Chinese` / `English` / `Japanese` / `Thai` / `Portuguese` / `Italian` / `Spanish` |
| `scenario` | str | Scenario (Meeting / Conversation / ...) |
| `recording_device` | str | Recording device |
| `duration_seconds` | float | Recording duration |
| `num_speakers` | int | Number of reference speakers (= number of TextGrid IntervalTiers) |
| `overlap_ratio` | float | Recording-level overlap ratio |
| `speaker_similarity_max` | float | Maximum pairwise speaker similarity |
| `speaker_switch_q25` | float | 25th percentile of speaker-turn intervals |
| `noise_difficulty` | float | Acoustic difficulty d_N |
| `conditions` | dict | `{"P": "...", "O": "...", "S": "...", "T": "...", "N": "..."}` |

Updated by `tools/build_recordings_manifest.py` from the official HF
`metadata/metadata.json` (mirrored at `benchmark/metadata.json`). Measurements
and condition codes use that JSON; source IDs, durations, language, scenario,
device and candidate-pool acoustic difficulty are retained from the bundled
recording context. HF keys match the published WAV and TextGrid basenames;
source aliases apply `中国人__ -> Chinese__` and `外国人__ -> English__`.

---

## 3. Evaluation unit (inference unit)

- **A unit is the audio span submitted in one independent model request.**
- For whole-recording inference, the unit covers the entire recording; for
  chunked inference, each chunk is one unit.
- Each unit is scored independently: the reference TextGrid is clipped to the
  unit's `window` and rebased to 0.
- Speaker IDs do **not** need to be consistent across units; cpWER/tcpWER
  solve the optimal permutation per unit.
- `window`s of units from the same recording must not overlap; duplicate
  `unit_id`s are not allowed.

---

## 4. Unified prediction format

### 4.1 File

JSONL (UTF-8), one JSON object per line, one object per unit.

### 4.2 Fields

| Field | Required | Type | Description |
|---|---|---|---|
| `recording_id` | yes | str | Recording identifier, see §1.5; `key` is also accepted |
| `unit_id` | no | str | Unique unit ID; defaults to `recording_id`. Must not contain whitespace |
| `window` | no | `{start,end}` or `[start,end]` | Unit range on the original timeline; omitted = `[0, duration_seconds]` |
| `language` | no | str | Dominant language of the model output (full name or ISO code, case-insensitive) |
| `segments` | no | list | Speaker-attributed transcript segments, see §4.3; omitted = empty |
| `diarization` | no | list | Independent speaker activity intervals, see §4.4; omitted = derived from segments |
| `raw_output` | no | str | Raw model output text, used for repetition detection and auditing |
| `diagnostics` | no | object | Generation/API diagnostics, see §4.5 |
| `schema_version` | no | str | Recommended: `"1.0"` |
| `system` | no | str | System name; should be consistent within a file; used in reports |

### 4.3 segments

```json
{"start": 1.23, "end": 3.45, "speaker": "S1", "text": "你好"}
```

- `start`/`end`: **unit-local seconds** (starting at 0), `end` may be greater
  than `start`; `start < 0` is invalid.
- `speaker`: speaker label local to this unit; non-empty text without a
  speaker triggers `bad_format` exclusion.
- `text`: transcript text; segments whose normalized text is empty (pure
  punctuation/tags) do not enter the STM and do not contribute to
  segment-derived DER.
- Segments with invalid timestamps (non-finite, `end < start`, or
  `start < 0`) increment `invalid_timeline`; the unit is excluded as
  `bad_timeline`.
- **Adapter note**: if an adapter drops or repairs invalid segments before
  writing predictions, it must report the count via
  `diagnostics.invalid_timeline_count`; otherwise the unit will not be
  classified as `bad_timeline`. Similarly, generation diagnostics such as
  `finish_reason`, token counts and `protocol_incomplete` must be passed
  through by the adapter; the toolkit cannot infer them from text.
- `speaker` and `unit_id` must not contain whitespace (STM/RTTM fields are
  whitespace-separated); replace spaces in TextGrid tier names first.

### 4.4 diarization

```json
{"start": 1.23, "end": 3.45, "speaker": "S1"}
```

- When provided, used as the DER hypothesis timeline (suitable for cascaded
  systems where ASR segments and diarization are independent).
- When omitted, derived from segments with non-empty normalized text merged
  per speaker (adjacent/overlapping intervals are merged).
- Any invalid entry (non-finite, `end <= start`, `start < 0`, or empty
  speaker) is a format error.

### 4.5 diagnostics

| Field | Type | Description |
|---|---|---|
| `api_status` | str | API/task status; a top-level `status` is also accepted |
| `refused` | bool | Explicit API refusal/failure; `false` overrides the `api_status` inference |
| `finish_reason` | str | Generation stop reason; `"length"` -> `hard_maxlen` |
| `generated_tokens` | int | Number of generated tokens |
| `max_new_tokens` | int | Token limit; `generated >= max` -> `hard_maxlen` |
| `invalid_timeline_count` | int | Invalid/dropped timestamp count; the larger of this and the detected count is used |
| `protocol_incomplete` | bool | Structured protocol generation incomplete (e.g. missing terminator) -> `hard_maxlen` |
| `language` | str | Same as top-level `language` (top-level wins) |
| `language_mismatch` | bool/null | Explicit override for language consistency; null = automatic |
| `soft_degradation` | bool/null | Explicit override for soft degradation; null = automatic detection |
| `exclude_reason` | str/null | Explicit exclusion reason; non-empty means excluded (see §6.1) |

### 4.6 Time and window semantics

- Prediction timestamps are **unit-local**. If the model returns global time,
  the adapter must subtract `window.start` first.
- `window.end` beyond `duration_seconds + 1.0 s` is an error; within the
  tolerance it is clipped to the recording duration.
- Reference clipping: TextGrid intervals are intersected with `window`;
  non-empty intersections are kept and rebased by `-window.start`.
- Text is not truncated at time boundaries (matching the benchmark reference
  protocol): intervals crossing a boundary keep their full text. Because cuts
  are placed in reference silence, this should not occur in practice.

### 4.7 Validation rules (fail-fast)

- Each line must be a valid JSON object;
- `recording_id` must resolve to the manifest;
- `unit_id` must be unique and contain no whitespace;
- windows from the same recording must not overlap;
- `segments`/`diarization` must have valid types and fields.

### 4.8 Example

```json
{"schema_version":"1.0","system":"MyModel","recording_id":"aishell4::M_R003S01C01","unit_id":"M_R003S01C01__part0000","window":{"start":0.0,"end":300.0},"language":"Chinese","segments":[{"start":1.2,"end":3.4,"speaker":"S1","text":"你好"}],"diarization":[{"start":1.2,"end":3.4,"speaker":"S1"}],"raw_output":"...","diagnostics":{"api_status":"success","finish_reason":"stop","generated_tokens":1234,"max_new_tokens":8192,"invalid_timeline_count":0,"protocol_incomplete":false}}
```

---

## 5. Silence-aware chunking (prepare)

### 5.1 Parameters

| Parameter | Default | Description |
|---|---|---|
| `--max-duration` | required | Hard upper bound M per chunk (seconds) |
| `--min-silence` | 0.1 | Minimum usable silence length |
| `--search-window` | 120 | Maximum backward search distance from the target |
| `--boundary-margin` | 0.02 | Safety margin from the silence edge |
| `--min-chunk-duration` | 10 | Minimum length of a non-final chunk |
| `--strict-silence` | off | Fail instead of writing a forced cut |
| `--audio-policy` | standard | `standard` = 16 kHz mono PCM16; `keep` = preserve sample rate/channels/subtype (falls back to PCM16 if the source codec cannot be written to WAV) |
| `--target-sr` | 16000 | Output sample rate for the standard policy |

### 5.2 Speech/silence definitions

- **Speech intervals**: all intervals with non-empty `text` in any tier
  (including tag-only intervals such as `<sil>`/`[noise]`, treated
  conservatively).
- **Speech union**: union across tiers (overlapping/adjacent intervals
  merged).
- **Silence intervals**: the complement of the speech union in `[0, D]`.

### 5.3 Chunking algorithm

```text
start = 0
while start < D:
    target = start + M
    if target >= D: cut = D (final chunk)
    else:
        candidate silence gap=(g0,g1) must satisfy:
          cut = min(target, g1 - boundary_margin)
          g1 - g0 >= min_silence
          cut >= g0 + boundary_margin
          cut >= start + min_chunk_duration
          cut >= target - search_window
        choose the candidate with the largest cut (nearest target)
        if none: cut = target, mark forced
    quantize cut to a sample boundary (floor), clamp to start + floor(M*sr)
    start = cut
```

- Only search backwards: a chunk must not exceed M.
- If the target lies inside silence -> cut at the target; the chunk is not
  shortened.
- If the nearest silence ends before the target -> the chunk is shorter than M
  (by at most `search_window`).
- If no silence exists -> forced cut; the crossed reference intervals are
  recorded. `--strict-silence` makes this an error.
- A final **pure-silence** chunk shorter than `min_chunk_duration` is dropped
  (to avoid meaningless units) and recorded in `prepare_summary.json`; a short
  final chunk containing reference speech is kept.
- Invariants (before dropping the tail): chunks are contiguous, cover
  `[0, D]`, have no gaps/overlaps, each chunk <= M, and non-forced cuts do not
  cross a reference interval. After dropping a pure-silence tail, the unit
  set covers up to the last cut; the dropped range is recorded in
  `prepare_summary.json`.

### 5.4 Outputs

Each line of `units.jsonl`:

```json
{"unit_id":"S01__part0000","key":"S01","recording_id":"chime6::S01",
 "source_dataset":"chime6","window":{"start":0.0,"end":296.02},
 "duration":296.02,"sample_rate":16000,"channels":1,
 "audio_path":"S01__part0000.wav","source_audio_path":"...",
 "source_textgrid_path":"...","cut_reason":"silence","forced":false,"warnings":[]}
```

- If a recording yields a single chunk, `unit_id = key`; otherwise
  `unit_id = <key>__partNNNN`.
- `cut_reason`: `silence` / `forced` / `end`.

`prepare_summary.json` contains the parameter snapshot, recording/unit counts,
the forced-cut list, dropped-tail list and per-dataset statistics.

---

## 6. Excluded / Soft-degradation classification

### 6.1 Priority

The first matching rule wins:

| # | kind | excluded | Condition |
|---|---|---|---|
| 1 | `user_declared` | yes | `diagnostics.exclude_reason` is non-empty (recorded as `hard_refuse` if the reason contains refus/reject) |
| 2 | `hard_refuse` | yes | `refused=true`; when `refused` is absent, `api_status` starts with `error`, is failed/refused/rejected/timeout, or is a non-2xx number |
| 3 | `hard_maxlen` | yes | `finish_reason == "length"`, or `generated_tokens >= max_new_tokens`, or `protocol_incomplete` |
| 4 | `bad_timeline` | yes | Any invalid segment timestamp (non-finite, `end < start`, `start < 0`), or `invalid_timeline_count > 0` |
| 5 | `no_output` | yes | No token remains after normalizing all segments |
| 6 | `bad_format` | yes | Any non-empty text segment without a speaker |
| 7 | `lang_mismatch` | yes | See §6.3 |
| 8 | `soft_degenerate` | **no** | See §6.2 |
| 9 | `ok` | no | Otherwise |

`bad_format` is an extension of the public toolkit: the paper's five excluded
categories are refuse/maxlen/bad_timeline/no_output/lang_mismatch; a missing
speaker makes speaker-attributed scoring impossible, so it is reported
separately.

### 6.2 Soft-degradation (repetition) detection

For `raw_output` (or concatenated segment text if absent), strip
`<...>`/`[...]` tags and remove whitespace:

- one character repeated **>= 20** times: `char_run`;
- a 2–30 character phrase repeated **>= 8** times: `phrase_run`;
- an additional check of whether the last 240 characters themselves form a
  repetition run (phase-independent), to catch outputs truncated while
  looping;
- long texts are scanned only in the last 500,000 characters (tail
  repetitions are the most common failure mode).

Any hit is `soft_degenerate`: **kept in scoring**, and counted in
`soft_degradation_units`. `diagnostics.soft_degradation` can override the
automatic result with true/false.

Note: by default the detector looks only at the output, not the reference. If
the reference itself repeats (natural speech), a faithful copy is also counted
as soft degradation; this affects only the count, not the four metrics
(soft-deg units still participate in scoring).
To isolate genuine model degeneration, pass `--soft-deg-ignore-ref-repeat`:
a repetition is not counted when the reference window contains the same
repetition run after normalization.

### 6.3 Language consistency

The reference language comes from the canonical manifest's `language`.

1. If the prediction declares `language`, normalize it to an ISO code and
   compare with the reference; a difference is `lang_mismatch`.
   Supported names/codes: Chinese/zh, English/en, Japanese/ja, Thai/th,
   Portuguese/pt, Italian/it, Spanish/es, German/de, French/fr, Korean/ko,
   Vietnamese/vi, Russian/ru, Cantonese/yue.
2. Without a declaration, fall back to script detection: zh requires CJK; ja
   requires kana; th requires Thai; ko requires hangul; ru requires Cyrillic;
   en/pt/it/es/de/fr/vi require Latin.
   - Latin languages cannot be distinguished from each other (e.g. English
     output for a Portuguese reference is not caught);
   - Japanese written almost entirely in kanji may be detected as zh; declare
     `language` in that case;
   - empty output is not a mismatch (handled by `no_output`).
3. `diagnostics.language_mismatch` (true/false) overrides the decision;
   `--no-lang-check` disables the check entirely.

---

## 7. Metrics

### 7.1 Reference side

- Parse all non-empty intervals of every `IntervalTier` in the TextGrid.
- Per unit window: intersect intervals with the window, keep non-empty
  intersections and rebase by `-window.start`.
- **STM**: intervals with non-empty normalized text (speaker = tier name).
- **RTTM**: all non-empty intervals (including tag-only) for DER.

### 7.2 Hypothesis side

- **STM**: `segments` with non-empty normalized text and a non-empty speaker.
- **RTTM**:
  - if `diarization` is provided -> use it directly;
  - otherwise -> merge STM segments per speaker (adjacent/overlapping).

### 7.3 Text normalization

Reference and hypothesis share `normalize_text`:

1. strip `<...>` and `[...]`;
2. split ideographs (Chinese etc.) per character;
3. split other scripts into words at whitespace/non-ASCII boundaries;
4. uppercase; remove punctuation and symbols; keep `'` and `-` inside words
   (don't / well-being).

### 7.4 The four metrics

| Metric | Implementation | Notes |
|---|---|---|
| WER | `meeteval.wer.wer.siso.siso_word_error_rate_multifile` | One speaker-agnostic SISO stream per unit |
| cpWER | `meeteval.wer.cpwer` | One session per unit; optimal speaker permutation per unit |
| tcpWER | `meeteval.wer.tcpwer(..., collar=5)` | Time-constrained |
| DER | `meeteval.der.api.md_eval_22(..., collar=0.5)` | md-eval-22 |

- Aggregation: `meeteval.wer.combine_error_rates`, i.e.
  `sum(errors) / sum(length)`; DER uses
  `sum(miss+FA+spkerr) / sum(scored_speaker_time)` (micro average).
- Results are stored as [0,1] fractions; display multiplies by 100.
- **Short units**: if no speech remains after the collar, DER would divide by
  zero; that unit's DER is skipped and counted in `der_skipped_units`; the
  evaluation continues.
- **Empty reference**: units with no reference tokens do not enter
  WER/cpWER/tcpWER and are counted in `ref_empty_units`.
- **Speaker limit**: meeteval 0.4.3's `>20` sanity guard is raised to
  `MSBENCH_MAX_SPEAKERS` (default 512) and fallback keys are expanded to 8192;
  if the patch no longer applies (version change), the toolkit fails loudly.
- meeteval/md-eval per-word warnings are suppressed; the Perl stderr is
  written to `<out>/der_md_eval.stderr.log`.

### 7.5 Relationship to the paper table

The toolkit reproduces the paper's **protocol**: the same reference,
normalization, meeteval/md-eval settings and micro averaging.
Absolute numbers are directly comparable only when the model outputs, audio
preprocessing, chunking and reference version also match.

---

## 8. Result artifacts

### 8.1 overall.json

| Field | Description |
|---|---|
| `wer` / `cpwer` / `tcpwer` / `der` | [0,1] fractions; null if no usable units |
| `excluded_units` | Number of excluded units (including missing expected units) |
| `soft_degradation_units` | Number of soft-degradation units (kept in scoring) |
| `scored_units` | Number of units used for scoring |
| `total_units` | All units = attempted + missing expected |
| `kind_counts` | Counts per classification kind |
| `coverage.recordings` | `{covered,total}`: recordings actually submitted / manifest recordings |
| `coverage.reference_speech_seconds` | `{covered,total}`: reference speech covered by submitted units / locally available reference speech |
| `metric_units` | Number of units contributing to each metric |
| `der_units_scored` / `der_skipped_units` | DER scored/skipped unit counts |
| `ref_empty_units` / `hyp_empty_units` | Units with no reference/hypothesis tokens |

Coverage counts only **submitted** units; missing expected units are counted
as Excluded but not as coverage.

### 8.2 per_unit.csv

One row per unit (including excluded and missing units). Key columns:

`unit_id, recording_id, key, source_dataset, window_start, window_end, duration,
decision, kind, detail, ref_language, hyp_language, missing,
wer, cpwer, tcpwer, der, ref_words, ref_speech_seconds, hyp_speech_seconds,
api_status, finish_reason, generated_tokens, max_new_tokens, invalid_timeline,
protocol_incomplete, missing_speaker, raw_len, source_line`

### 8.3 per_recording.csv

Per-recording aggregation of units: `n_units, n_excluded, n_soft, n_scored`
plus the four metrics (micro average). For chunked systems, recording-level
metrics sum per-chunk errors/lengths rather than averaging chunk rates.

### 8.4 per_dataset.csv / per_condition.csv

- `per_dataset.csv`: grouped by `source_dataset`.
- `per_condition.csv`: grouped by the tiers of the `P/O/S/T/N` axes; each
  recording belongs to exactly one tier per axis.

### 8.5 exclusions.csv

`unit_id, recording_id, source_dataset, decision, kind, detail, ref_language,
hyp_language, api_status, finish_reason, generated_tokens, max_new_tokens,
invalid_timeline, protocol_incomplete, missing_speaker, raw_len, source_line`

### 8.6 summary.md

Overall table, unit accounting, coverage, kind breakdown and a paper-style
leaderboard row.

### 8.7 Audit files

- `stm/{ref,ref_siso,hyp,hyp_siso}.stm`
- `rttm/{ref,hyp}.rttm` (all submitted units) and
  `rttm/{ref_der,hyp_der}.rttm` (the actual DER inputs)
- `der_md_eval.stderr.log`

---

## 9. Expected units and missing predictions

`--expected-units units.jsonl` (a `prepare` output) defines the set of units
that should be submitted:

- a prediction unit not in expected -> error;
- an expected unit not in the predictions -> a row is generated with
  `decision=excluded`, `kind=no_output`,
  `detail="missing prediction (expected unit)"`, `missing=1`;
- missing units count toward `excluded_units` / `total_units`, but not toward
  coverage and not toward any metric;
- without `--expected-units`, only submitted units are scored and no
  excluded units are invented.

---

## 10. Versioning and known limitations

- Prediction schema version `1.0`; result schema version `1.0`.
- meeteval is pinned to 0.4.3; upgrading requires re-validation and updating
  `meeteval_patch.py`.
- Latin-language detection limits are described in §6.3.
- Chunking uses reference TextGrids only and has no audio/VAD fallback; if the
  reference has no usable silence, a forced cut occurs.
- For end-to-end systems, the DER hypothesis timeline is derived from ASR
  segments, so DER is coupled to recognition; provide `diarization` when an
  independent timeline is available.
- Units with very short speech (<= 2 x collar) have no defined DER and are
  skipped.
