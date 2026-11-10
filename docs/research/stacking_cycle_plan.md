# Stacking cycle: plan (draft for reviewer, 2026-11-11)

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED. Owner, 2026-11-11: "go on in the accuracy enhancement cycle a little bit
more so to make vixana stacking better and also to figure out what parts of the engine could be enhanced to be
better than the current version and better than autogluon".

## 1. Where the compressed cycle left us

Source: `compressed_cycle_result.json` (168 cells, 0 failures, 1 machine-limited cell: 312 fold 2).

| Line | Won / lost / tied | Median gain | Owner rule (+1%, 10/14) |
|---|---|---|---|
| G-next vs G-final | 7 / 5 / 2 | +0.002% | not a large gain |
| CPU-next vs V5.7.1 | 7 / 4 / 3 | +0.001% | not a large gain |

Loss review (reserve, contaminated, used here for diagnosis only):
- **Gains sit on small CV tables:** profb +1.08% / +0.92%, waveform +0.57% (G), hill-valley +0.51% (G),
  scene +0.68% (CPU). There, the P1 fill and A1 Kumo-Medium fired.
- **The reserve is saturated:** mushroom, cjs, hill-valley (G), scene and seattlecrime6 sit at or near the ceiling
  for both arms. On this set, +1% median against the predecessor is close to unreachable for any change.
- **Tables above 30k rows did not move:** road-safety, albert, higgs and seattlecrime6 gained -0.08% to +0.01%.
  On these tables, P1, P4 and L2 never run, because the core switches to holdout above `cv_max_rows` = 30,000.
- **P3a fired twice in 84 cells; the P2 GPU GBMs got weight only on the holdout tables, with no gain.**

## 2. Stacking diagnosis (frozen arms, fold 0 receipts)

1. **No stacking above 30k rows.** Above `cv_max_rows`, the selection scheme is holdout. There is no bagging and
   no level 2; Caruana runs on one holdout split. These cells also leave budget unused: frozen G-final finished in
   72–331 s, and frozen V5.7.1 in 54–336 s. AutoGluon bags and stacks at every size. In the v2 benchmark, part of
   the L stratum (10k–100k rows) is in this regime.
2. **Level 2 rarely beats level 1.** On the 10 CV tables:
   - G-final: the best L2 model beat the best L1 model on 2 of 10.
   - V5.7.1: it did so on 5 of 10.
   - Ensemble weight on L2 is usually 0.
   - The gain over the best single model comes from Caruana over L1 (+0.1% to +2.2%).

   Today's L2 takes only the top 6 L1 models, at most 2 per family, as log-probabilities. Its stackers are
   `l2~linear`, `l2~mlp` and `l2~lgbxt`, each fitted once per fold and never repeated.
3. **Regression has no AutoGluon-style L2.** It has only `stack~lightgbm` and `stack~linear` on the top 6 OOF. On
   sulfur, `stack~lightgbm` was 13.6% worse than the best L1 model.
4. **Classification L2 never sees the fill's extra repeats.** L2 is fitted before P1 adds repeats, so its inputs
   are single-pass OOF.

## 3. Candidate levers (all default-off, general by construction)

| Id | Lever | Fires on | Why |
|---|---|---|---|
| S1 | **Bagged CV above 30k rows.** k = 3 folds, row-subsampled level 1 fits when the projection does not fit, then L2 and Caruana on full OOF. | 30k–100k rows | The largest structural gap to AutoGluon, and these cells have idle budget |
| S2 | **L2 inputs:** all completed L1 models (not top 6), probabilities and log-probabilities as AutoGluon does, after the P1 fill. | All CV tasks | L2 sees what Caruana sees, and the repeated OOF is less noisy |
| S3 | **L2 stackers:** a regularised LightGBM (more leaves capped, strong L2 penalty), a ridge on logits, and Kumo/TabICL as stacker where the GPU lane exists. Each is bagged with the same folds and repeated by the fill. | All CV tasks | The current stackers overfit the OOF (L2 < L1 on most tables) |
| S4 | **L3 selection:** Caruana over L1 ∪ L2, with an xfit check (P4 logic) that L2 helps; otherwise L1 only. | All CV tasks | Protects against the losses in item 2 |
| S5 | **Regression L2:** port S2–S4 to `core/regression.py` (replaces `stack~*` when on). | Regression CV | Item 3 |
| K1 | **Keep P1 fill and A1 Kumo-Medium; drop P3a and P2 GPU GBMs** (no effect, cost time). | — | Cycle evidence |

## 4. Protocol (short; nothing touches the sealed set)

- **Develop** on the `corpus_v1` **design** split (58 tasks, all cached, disjoint from the sealed v2 set and from the
  reserve). Use folds 0–1 at 300 s, one lever at a time against the frozen arm, with an ablation per lever.
- **Generality check** on the `corpus_v1` **confirmation** split (57 tasks), folds 0–1. A lever is kept only if it
  does not lose on the median and wins more than it loses there too (memory: fixes must be general).
- **Reserve and XL:** re-ranking only, never adoption.
- **Freeze** the chosen levers as one new version per line, then register code identity.
- **Claim:** the frozen new version(s) run the still-unread **sealed vs_autogluon_v2** benchmark (30 tasks,
  ≤100k rows) against AutoGluon 1.6.3 `best_quality` and `extreme_quality`, under its registered rule. The
  development and confirmation tables are excluded from that set by construction (§3 of its registration).
- **Owner gate before the sealed run:** the new version must beat its frozen predecessor on the confirmation split
  (more wins than losses, median > 0, beyond the frozen arm's repeat noise). The reserve's +1% / 10-of-14 rule is
  not reused: the saturation in §1 makes it close to unreachable.

## 5. Cost

- Development: about 58 tasks × 2 folds × 2 arms × ~5 min ≈ 19 h per comparison round. Single-lever rounds use the
  design subset where the lever fires: S1 only on the 7 design tables above 30k rows, so ≈ 2.5 h.
- Confirmation: ≈ 19 h per line.
- Sealed v2: 1–1.5 days.
- Total ≈ 4–5 days if two development rounds suffice.

## 6. Open questions for the owner and the reviewer

1. Is the confirmation-split gate in §4 acceptable in place of the reserve rule?
2. Should development be capped, for example at two rounds, before the sealed run happens regardless?
