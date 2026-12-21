<div align="center">

<img src="assets/mark.svg" alt="MS-Bench icon" width="104">

<h2>MS-Bench: A Condition-Stratified Multi-Speaker ASR Benchmark</h2>

[![Paper](https://img.shields.io/badge/Paper-arXiv%3A2610.25824-b31b1b.svg)](https://arxiv.org/abs/2610.25824)
[![Demo](https://img.shields.io/badge/Demo-Project%20Page-blue.svg)](https://aslp-lab.github.io/MS-Bench/)
[![Hugging Face](https://img.shields.io/badge/Hugging%20Face-Dataset-FFD21E?logo=huggingface&logoColor=FFD21E)](https://huggingface.co/datasets/ASLP-lab/MS-Bench)

</div>

**MS-Bench** is a condition-stratified benchmark for fine-grained multi-speaker automatic speech recognition (MSASR) evaluation. It integrates public and internal benchmarks across diverse scenarios, languages, and recording devices, with recordings stratified by **speaker number, overlap ratio, speaker similarity, speaker turn interval, and acoustic quality**.

The leaderboard, detailed evaluation results, and Condition Explorer are available on the [demo page](https://aslp-lab.github.io/MS-Bench/).

## News

- **Dec 21, 2026** — We added [**dots.scribe**](https://aslp-lab.github.io/MS-Bench/demo.html#leaderboard) to the overall results.
- **Nov 10, 2026** — We evaluated **ElevenLabs Scribe v2** and **Nemotron 3.5 Transcribe 30B-A4B** on MS-Bench recordings.

## Demo Video

<p align="center">
  <a href="https://aslp-lab.github.io/MS-Bench/assets/ms-bench-demo.mp4">
    <img src="assets/ms-bench-demo-poster.jpg" alt="MS-Bench demo cover with the paper title, authors, and project links" width="100%">
  </a>
</p>

**[▶ Watch the full demo](https://aslp-lab.github.io/MS-Bench/assets/ms-bench-demo.mp4)**

## Benchmark Overview

MS-Bench contains **32.63 hours** of audio. Individual recordings range from **1.38 to 159.07 minutes**, with a median duration of **16.47 minutes**. It covers **five condition dimensions**, **2–14 speakers** per recording, and a **duration-weighted average overlap ratio of 21.87%**. We evaluate **seven systems** on the benchmark.

| Total duration | Condition dimensions | Speakers | Duration-weighted overlap | Evaluated systems |
|:--:|:--:|:--:|:--:|:--:|
| **32.63 h** | **5** | **2–14** | **21.87%** | **7** |

The benchmark spans **meetings**; **spontaneous conversations**, including dinner-party conversations, in-vehicle exchanges, and other everyday dialogue; **media content**, including podcasts, films and television, and live streams; and **classroom interactions**, including teaching and teacher–student dialogue. Audio is captured using mobile phones, smart glasses, in-vehicle microphones, and a variety of microphone arrays. The recordings primarily contain Chinese and English speech, with additional samples in Portuguese, Japanese, Italian, Thai, and Spanish.

Each recording is stratified along **speaker number, overlap ratio, speaker similarity, speaker turn interval, and acoustic quality**, enabling systematic evaluation across diverse interaction and acoustic conditions.

## Benchmark Construction

<p align="center">
  <img src="assets/data-construction-pipeline.png" alt="MS-Bench construction pipeline: sourcing and characterization, condition-space construction, candidate-pool construction, and benchmark-subset selection" width="100%">
</p>

Recordings are collected from public and internal benchmarks and characterized along the five condition dimensions. A condition space and candidate pool are then constructed, and the final subset is selected for condition coverage, co-occurring challenges, condition-profile diversity, and source diversity. Audio integrity, transcripts, speaker annotations, and timestamps are manually checked.

## Condition Space

Each tier shows its condition range, recording count, and percentage of the 99 recordings.

| Dimension | Tier 0 | Tier 1 | Tier 2 | Tier 3 | Tier 4 |
|:--|:--:|:--:|:--:|:--:|:--:|
| **P: Speaker number**<br><sub>Number of reference speakers</sub> | **P0**<br><sub>2 speakers</sub><br><sub>27 / 27.3%</sub> | **P1**<br><sub>3-4 speakers</sub><br><sub>29 / 29.3%</sub> | **P2**<br><sub>5-8 speakers</sub><br><sub>33 / 33.3%</sub> | **P3**<br><sub>≥9 speakers</sub><br><sub>10 / 10.1%</sub> | - |
| **O: Overlap ratio**<br><sub>Recording-level overlap</sub> | **O0**<br><sub>0</sub><br><sub>23 / 23.2%</sub> | **O1**<br><sub>(0, 0.10)</sub><br><sub>22 / 22.2%</sub> | **O2**<br><sub>[0.10, 0.20)</sub><br><sub>10 / 10.1%</sub> | **O3**<br><sub>[0.20, 0.40)</sub><br><sub>26 / 26.3%</sub> | **O4**<br><sub>[0.40, 1.00]</sub><br><sub>18 / 18.2%</sub> |
| **S: Speaker similarity**<br><sub>Maximum pairwise cosine similarity</sub> | **S0**<br><sub>[0.00, 0.32)</sub><br><sub>9 / 9.1%</sub> | **S1**<br><sub>[0.32, 0.49)</sub><br><sub>12 / 12.1%</sub> | **S2**<br><sub>[0.49, 0.65)</sub><br><sub>31 / 31.3%</sub> | **S3**<br><sub>[0.65, 1.00]</sub><br><sub>47 / 47.5%</sub> | - |
| **T: Speaker turn interval**<br><sub>25th percentile; higher tiers mean shorter intervals</sub> | **T0**<br><sub>≥0.45 s</sub><br><sub>10 / 10.1%</sub> | **T1**<br><sub>[0.15, 0.45) s</sub><br><sub>16 / 16.2%</sub> | **T2**<br><sub>[0.06, 0.15) s</sub><br><sub>39 / 39.4%</sub> | **T3**<br><sub>[0.00, 0.06) s</sub><br><sub>34 / 34.3%</sub> | - |
| **N: Acoustic quality**<br><sub>d_N; higher tiers mean poorer quality</sub> | **N0**<br><sub>[0.00, 0.27)</sub><br><sub>7 / 7.1%</sub> | **N1**<br><sub>[0.27, 0.51)</sub><br><sub>5 / 5.1%</sub> | **N2**<br><sub>[0.51, 0.74)</sub><br><sub>25 / 25.3%</sub> | **N3**<br><sub>[0.74, 1.00]</sub><br><sub>62 / 62.6%</sub> | - |

View the interactive condition distributions on the [demo page](https://aslp-lab.github.io/MS-Bench/demo.html#overview).

Acoustic quality is represented by `d_N = 1 - (p_D + p_N) / 2`, where `p_D` and `p_N` are the percentile ranks of DNSMOS P.835 and NISQA scores. Larger values indicate poorer acoustic quality.

## Overall Performance

**Overall performance and robustness on MS-Bench.** Results from the [paper](https://arxiv.org/abs/2610.25824). All error rates are percentages (↓ lower is better); **bold** indicates the best score.

| System | DER ↓ | cpWER ↓ | tcpWER ↓ | WER ↓ | Excluded units | Soft-degradation units |
|:--|--:|--:|--:|--:|--:|--:|
| MOSS-Transcribe-Diarize-Pro | **10.96** | **21.95** | **22.81** | **22.49** | 15 | 2 |
| MOSS-Transcribe-Diarize | 12.74 | 24.94 | 26.22 | 25.02 | 0 | 2 |
| Qwen3.8-Omni-Flash | 17.97 | 29.43 | 32.59 | 27.86 | 5 | 2 |
| VibeVoice-ASR | 20.19 | 43.41 | 44.76 | 33.11 | 10 | 12 |
| pyannote+Qwen3-ASR | 17.35 | 43.25 | 46.54 | 34.96 | 0 | 1 |
| Doubao-ASR 2.0 | 39.52 | 55.37 | 62.07 | 38.20 | 4 | 26 |
| SoulX-Transcriber (5-min segments) | 19.42 | 49.16 | 52.60 | 39.96 | 8 | 30 |

DER evaluates diarization (0.5-second collar); cpWER evaluates speaker-attributed transcription; tcpWER adds temporal constraints (5-second collar); WER ignores speaker labels. Excluded units are omitted from scoring, while soft-degradation units remain included. See [Inference units and excluded audio](docs/unit-accounting.md) for unit counts and excluded-audio shares.

**MOSS-Transcribe-Diarize-Pro achieves the lowest error on all four metrics**, followed by MOSS-Transcribe-Diarize. MOSS-Transcribe-Diarize and the cascaded system have no excluded units, highlighting the importance of output robustness alongside accuracy. Similar DERs can still mask substantial differences in speaker-attributed transcription, as seen for Qwen3.8-Omni-Flash and pyannote+Qwen3-ASR.

## Evaluation Toolkit

The standalone toolkit in [`msbench_eval/`](msbench_eval/) implements the evaluation protocol used in this benchmark. It reports **DER** (0.5-second collar), **cpWER**, **tcpWER** (5-second collar), and speaker-agnostic **WER**, together with the **Excluded unit** and **Soft-degradation unit** counts. Results are written per unit, per recording, per source dataset, and per condition tier.

The toolkit performs chunking and scoring only; it does not run model inference. For recordings that exceed a model's per-request input limit, it provides **silence-aware chunking** based on the reference TextGrids.

### Quick start

```bash
# Python >= 3.9; DER additionally requires perl
pip install -e msbench_eval

# Download the benchmark (or pass a local directory via --data-dir)
msbench-eval download --out ./MS-Bench

# Optional: chunk recordings for a model with a shorter input limit
msbench-eval prepare --data-dir ./MS-Bench --out ./chunks_5min --max-duration 300

# Run your model, write one unified prediction JSONL per inference unit, then score
msbench-eval score \
  --predictions pred.jsonl \
  --data-dir ./MS-Bench \
  --out ./results/MyModel \
  --system MyModel
```

Predictions contain one JSON object per inference unit:

```json
{"recording_id": "aishell4::M_R003S01C01", "unit_id": "M_R003S01C01",
 "language": "Chinese",
 "segments": [{"start": 1.2, "end": 3.4, "speaker": "S1", "text": "你好"}]}
```

Metrics are stored as [0,1] fractions in `overall.json` and displayed as percentages. See [`msbench_eval/README.md`](msbench_eval/README.md) for the full workflow and [`msbench_eval/docs/io_spec.md`](msbench_eval/docs/io_spec.md) for the input/output contract, metric settings, and unit-accounting rules.

### Documentation

- [Evaluation protocol](docs/evaluation-protocol.md)
- [Inference units and excluded audio](docs/unit-accounting.md)
- [Lexical vs. segmentation errors](docs/error-attribution.md)
- [Toolkit workflow](msbench_eval/README.md)
- [I/O specification](msbench_eval/docs/io_spec.md)

## Condition-wise Analysis

**Condition-wise diagnostic results across the seven evaluated systems.** Entries report paired error-rate differences (Δ, in percentage points) or Spearman correlations (ρ); **\*** marks statistical significance.

<table>
  <thead>
    <tr>
      <th rowspan="2">System</th>
      <th colspan="2">Overlap</th>
      <th>Speaker similarity</th>
      <th colspan="3">Acoustic quality</th>
      <th>Speaker turn interval</th>
      <th>Speaker number</th>
    </tr>
    <tr>
      <th>Δ<sub>lex</sub></th><th>Δ<sub>attr</sub></th>
      <th>ρ<sub>sim</sub></th>
      <th>ρ<sub>lex</sub></th><th>ρ<sub>attr</sub></th><th>ρ<sub>time</sub></th>
      <th>Δ<sub>attr</sub></th>
      <th>ρ<sub>attr∣D,O</sub></th>
    </tr>
  </thead>
  <tbody>
    <tr><td>MOSS-Transcribe-Diarize-Pro</td><td>+27.3*</td><td>+10.6*</td><td>+0.311*</td><td>+0.392*</td><td>−0.060</td><td>−0.350*</td><td>+2.49*</td><td>+0.403*</td></tr>
    <tr><td>MOSS-Transcribe-Diarize</td><td>+27.3*</td><td>+10.9*</td><td>+0.312*</td><td>+0.480*</td><td>−0.121</td><td>−0.405*</td><td>+2.48*</td><td>+0.350*</td></tr>
    <tr><td>Qwen3.8-Omni-Flash</td><td>+28.7*</td><td>+10.5*</td><td>+0.323*</td><td>+0.364*</td><td>−0.063</td><td>−0.335*</td><td>+2.74*</td><td>+0.257</td></tr>
    <tr><td>VibeVoice-ASR</td><td>+34.3*</td><td>+4.2*</td><td>+0.297*</td><td>+0.569*</td><td>+0.081</td><td>−0.436*</td><td>+3.07*</td><td>+0.054</td></tr>
    <tr><td>pyannote+Qwen3-ASR</td><td>+38.6*</td><td>+19.1*</td><td>+0.248*</td><td>+0.392*</td><td>+0.030</td><td>−0.437*</td><td>+3.43*</td><td>+0.438*</td></tr>
    <tr><td>Doubao-ASR 2.0</td><td>+27.2*</td><td>+6.3*</td><td>+0.268*</td><td>+0.304*</td><td>−0.057</td><td>−0.145</td><td>+4.17*</td><td>+0.281*</td></tr>
    <tr><td>SoulX-Transcriber (5-min segments)</td><td>+35.2*</td><td>+8.7*</td><td>+0.319*</td><td>+0.181*</td><td>−0.174*</td><td>−0.246*</td><td>+1.51*</td><td>—</td></tr>
  </tbody>
</table>

`lex` denotes lexical recognition error; `attr` denotes speaker-attribution error; `R_time` is predicted/reference speech duration. Speaker-count correlations control for dataset (`D`) and overlap (`O`), excluding the ≥9-speaker tier and SoulX.

- **Overlap** degrades both lexical recognition and speaker attribution across all seven systems.
- **Speaker similarity** increases speaker confusion even without overlapping speech.
- **Acoustic quality:** Poorer quality mainly affects lexical recognition and is associated with shorter predicted speech timelines in six of seven systems.
- **Speaker turn interval:** Errors near speaker switches mainly concern attribution, with no significant lexical or segmentation penalty.
- **Speaker number:** Higher speaker counts are associated with greater attribution difficulty after controlling for dataset and overlap, significantly in four of six systems.

Explore the results interactively on the [project page](https://aslp-lab.github.io/MS-Bench/).

## Data Sources

MS-Bench draws on both open-source and internal multi-speaker test sets. The source datasets, their licenses, and references are listed below.

| Test set | Source | License | Citation |
|:--|:--|:--|:--|
| AISHELL-4 | [OpenSLR 111](https://www.openslr.org/111/) | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) | [Fu et al., Interspeech 2021](https://www.isca-archive.org/interspeech_2021/fu21b_interspeech.html) |
| AMI | [AMI Meeting Corpus](https://groups.inf.ed.ac.uk/ami/corpus/) | [CC BY 4.0](https://groups.inf.ed.ac.uk/ami/corpus/license.shtml) | [Carletta, Language Resources and Evaluation 2007](https://doi.org/10.1007/s10579-007-9040-x) |
| AISHELL-5 | [OpenSLR 159](https://www.openslr.org/159/) | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) | [Dai et al., Interspeech 2025](https://www.isca-archive.org/interspeech_2025/dai25c_interspeech.html) |
| AliMeeting | [OpenSLR 119](https://www.openslr.org/119/) | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) | [Yu et al., ICASSP 2022](https://arxiv.org/abs/2110.07393) |
| MagicData-RAMC | [OpenSLR 123](https://www.openslr.org/123/) | [CC BY-NC-ND 4.0](https://creativecommons.org/licenses/by-nc-nd/4.0/) | [Yang et al., arXiv 2022](https://arxiv.org/abs/2203.16844) |
| MLC-SLM | [Eval annotations](https://huggingface.co/datasets/bsmu/MLC-SLM-Eval) | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)| [Mu et al., arXiv 2025](https://arxiv.org/abs/2509.13785) |
| CHiME-6 | [OpenSLR 150](https://www.openslr.org/150/) | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) | [Barker et al., Interspeech 2018](https://www.isca-archive.org/interspeech_2018/barker18_interspeech.html); [Watanabe et al., CHiME 2020](https://www.isca-archive.org/chime_2020/watanabe20b_chime.html) |
| NOTSOFAR-1 | [Microsoft NOTSOFAR-1](https://github.com/microsoft/NOTSOFAR1-Challenge) | [CC BY 4.0](https://github.com/microsoft/NOTSOFAR1-Challenge/blob/main/DATA_LICENSE) | [Vinnikov et al., Interspeech 2024](https://www.isca-archive.org/interspeech_2024/vinnikov24_interspeech.html) |
| DiPCo | [Amazon DiPCo](https://www.amazon.science/publications/dipco-dinner-party-corpus) | [CDLA-Permissive-1.0](https://cdla.dev/permissive-1-0/) | [Van Segbroeck et al., Interspeech 2020](https://www.isca-archive.org/interspeech_2020/segbroeck20_interspeech.html) |
| REAL-T | [REAL-T on Hugging Face](https://huggingface.co/datasets/REAL-TSE/REAL-T) | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) | [Li et al., Interspeech 2025](https://www.isca-archive.org/interspeech_2025/li25da_interspeech.html); [Wang et al., arXiv 2026](https://arxiv.org/abs/2607.15198) |

**Internal test sets:** Recordings spanning films and television, meetings, casual conversations, education, and live streaming.
