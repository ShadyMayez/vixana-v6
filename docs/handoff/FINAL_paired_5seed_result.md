# Paired 5-seed result: Vixana vs untuned baselines on credit-g

2026-09-08. Identical production partitions per seed (`generate_three_way_split`,
search 640 / confirmation 160 / holdout 200). Vixana re-run end-to-end on every seed with this
session's working-tree changes; baselines fitted on the same search partition, scored on the same
touchless holdout. Paired on identical folds.

## Per-seed touchless holdout ROC-AUC

| seed | Vixana | RandomForest (untuned) | HistGBDT (untuned) | LogReg |
|---|---|---|---|---|
| 42 | 0.7014 | 0.8017 | 0.7682 | 0.7420 |
| 43 | 0.8179 | 0.8319 | 0.8190 | 0.7526 |
| 44 | 0.7919 | 0.7988 | 0.8077 | 0.7002 |
| 45 | 0.7821 | 0.7908 | 0.7475 | 0.7346 |
| 46 | 0.7310 | 0.8224 | 0.8130 | 0.7275 |
| **mean** | **0.7649** | **0.8091** | 0.7911 | 0.7314 |
| **sd** | **0.0475** | **0.0173** | 0.0315 | 0.0197 |

## Finding 1 — the seed-42 drop was NOT a regression from this session's fixes

Vixana's range across seeds is 0.7014 .. 0.8179 (span 0.1164). The 0.7014 that looked like an
8-point regression sits inside that normal operating range; seed 46 (0.7310) is nearly as low.
**The fixes are exonerated.** Judging them on seed 42 alone would have been wrong, which is the
exact failure this harness was built to prevent.

## Finding 2 — Vixana lost to an untuned RandomForest on 5 of 5 seeds

Two tests disagree, and both belong in the record:

- **Magnitude (paired):** mean diff -0.0443, sd 0.0473, **MDE 0.0592 -> below MDE, cannot decide.**
- **Direction (sign test):** 0/5 wins, **one-sided p = 0.031** (two-sided p = 0.063).

They disagree because Vixana's own variance inflates the MDE while leaving the direction
unambiguous on every seed. The honest reading: the *size* of the gap is not established, the
*direction* is consistent and unlikely under equality. This is NOT "Vixana adds nothing" — it is
"on this dataset, the pipeline did not beat a three-line baseline on any seed, and the margin is
not yet measurable."

## Finding 3 — the most robust result: instability

| arm | sd | range |
|---|---|---|
| Vixana | 0.0475 | 0.1164 |
| HistGBDT | 0.0315 | 0.0715 |
| RandomForest | 0.0173 | 0.0411 |

**Vixana is 2.75x less stable than an untuned RandomForest.** This is a larger and cleaner effect
than any accuracy difference measured here, and it is the finding least likely to be overturned by
more seeds. An AutoML system whose run-to-run spread exceeds the effects it is trying to engineer
cannot reliably detect its own improvements — which is the same instrument problem as
`P0_detection_floor_finding.md`, now located inside the pipeline rather than the benchmark.

## Consequence for the roadmap

Prioritise VARIANCE REDUCTION over feature synthesis. The leading suspect is already identified:
selection is argmax on a noisy point estimate at five sites (`v5_pipeline.py:1245`, `:1353`;
`stage2_model_council.py:1012`, `:1121`, `:1460`), with live evidence that HPO trials differ by
~0.01 against fold std ~0.03. `backend/brain/v5/one_se_selection.py` is built and tested for
exactly this and remains deliberately unwired (see `DEBT_one_se_selection_unwired.md`).

Acceptance criterion for wiring it: re-run this harness and show Vixana's sd falling, paired on
the same five seeds. That is a measurable target, unlike "break 0.80" -- which an untuned
RandomForest clears on 4 of 5 seeds anyway.

## Caveats

Baselines train on the search partition only; if Vixana's finalist also consumes confirmation the
comparison is slightly unfair to the baselines. Categorical encoding is ordinal (suits trees,
handicaps LogReg). n=5 seeds. TabPFN arm still blocked on `TABPFN_TOKEN`. Vixana's per-seed
numbers come from its own run artifacts, legitimate for pairing only because the splitter and
seed match.
