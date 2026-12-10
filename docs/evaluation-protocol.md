# Evaluation protocol

This document summarizes the evaluation protocol used in MS-Bench. The executable implementation is in [msbench_eval](../msbench_eval/); see the [toolkit README](../msbench_eval/README.md) and the [I/O specification](../msbench_eval/docs/io_spec.md) for the input/output contract.

## Metrics

- **DER** measures speaker diarization error with a 0.5-second collar.
- **cpWER** measures speaker-attributed transcription error under the optimal speaker permutation.
- **tcpWER** adds a 5-second temporal constraint to the permutation-based score.
- **WER** ignores speaker labels and measures lexical recognition error.

The reported values are percentages. Lower is better.

## Inference policies

- Both MOSS-Transcribe-Diarize-Pro and MOSS-Transcribe-Diarize use inputs up to 90 minutes.
- VibeVoice-ASR accepts inputs up to 60 minutes.
- SoulX-Transcriber is evaluated on segments up to 5 minutes.
- Other systems process complete recordings according to the paper.
- Each independently submitted window is scored against its matching reference window.


## Inference units and output validity

An inference unit is the audio segment submitted in one independent request. Each unit is scored separately.

Excluded units are units that are not scored because the output is missing, truncated, malformed, or in the wrong language. Soft-degradation units are parseable outputs with repetition collapse; they remain in scoring and are reported separately.

Per-system unit counts and the share of excluded audio are in [Inference units and excluded audio](unit-accounting.md).

## Error attribution

The WER numerator is split into lexical and segmentation errors. The alignment and definitions are in [Lexical and segmentation errors](error-attribution.md).

## Condition-wise analysis

Condition-wise results compare error rates across overlap, speaker similarity, acoustic quality, speaker turn interval, and speaker number. The definitions follow the paper, and the results are reported in the paper's Table 2.

## Reproducibility

The scoring backend is pinned to `meeteval==0.4.3` and md-eval-22. Toolkit installation, chunking, prediction format, and scoring commands are documented in the [toolkit README](../msbench_eval/README.md) and the [I/O specification](../msbench_eval/docs/io_spec.md).
