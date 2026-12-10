# Lexical and Segmentation Errors

## Alignment

Reference and hypothesis are represented as ordered token streams. We align them with the same monotonic edit-distance alignment used for WER; segments are not matched one-to-one. Segment boundaries only provide speaker labels.

## Definition

We split the WER numerator S + I + D into two disjoint parts:

```text
E_lex = (S + I_lex + D_lex) / N_ref
E_seg = (I_seg + D_seg) / N_ref
E_lex + E_seg = WER
```

S, I, and D are the standard substitution, insertion, and deletion counts from the WER alignment. N_ref is the number of reference words or Chinese characters in scored units.

- A substitution is always lexical.
- An insertion is lexical when the extra word falls in a speech region the system recognized; it is segmentation when the system claims speech where the reference has none (false alarm).
- A deletion is lexical when the missing word belongs to a speech region the system recognized (end-to-end: an output segment with text; cascaded: a segment passed to ASR). It is segmentation when the system did not recognize that region (missed region) or, for a cascaded system, discarded it before ASR.

| Error | Lexical | Segmentation |
|---|---|---|
| S | always | — |
| I | extra word in a recognized region | extra word where the reference has no speech |
| D | missing word in a recognized region | missing word in an unrecognized region; or a discarded detected region (cascade) |

The decomposition is diagnostic. It uses the system's own speech regions and does not change WER, cpWER, tcpWER, or DER. Speaker attribution is reported separately as E_attr.
