# Inference Units and Excluded Audio

An inference unit is the audio segment submitted in one independent model request. Unit counts differ across systems because their input limits differ.

| System | Unit granularity | Units | Scored | Excluded | Excluded audio |
|---|---:|---:|---:|---:|---:|
| MOSS-Transcribe-Diarize | Whole recording; chime6::S01 split into 2 | 100 | 100 | 0 | 0.0% |
| MOSS-Transcribe-Diarize-Pro | Whole recording; chime6::S01 split into 2 | 100 | 85 | 15 | 17.8% |
| Qwen3.8-Omni-Flash | Whole recording | 99 | 94 | 5 | 13.1% |
| VibeVoice-ASR | Whole recording; chime6::S01 split into 3 | 101 | 91 | 10 | 11.0% |
| pyannote+Qwen3-ASR | Whole recording | 99 | 99 | 0 | 0.0% |
| Doubao-ASR 2.0 | Whole recording | 99 | 95 | 4 | 3.9% |
| SoulX-Transcriber | 5-minute chunks | 477 | 469 | 8 | 1.7% |

“Excluded audio” is the share of a system's total audio duration contained in units that were not scored.

## Why units were excluded

| System | Reasons for exclusion |
|---|---|
| MOSS-Transcribe-Diarize-Pro | Malformed output (12); API refused (3) |
| Qwen3.8-Omni-Flash | No output (3); output truncated (1); wrong language (1) |
| VibeVoice-ASR | Output truncated (6); wrong language (4) |
| Doubao-ASR 2.0 | Wrong language (3); no output (1) |
| SoulX-Transcriber | Wrong language (8) |

Excluded units are omitted from scoring. Soft-degradation units remain in scoring and are reported separately.
