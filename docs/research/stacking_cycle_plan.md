# Stacking cycle: plan (revision 2, after reviewer, 2026-11-11)

**Superseded in detail by `stacking_cycle_levers.md`** (lever spec, arms, keep rule). Where the two differ, the
spec governs: S1' is folded into S5, S3b is not built, and P1, A1, A2, P3a and P2 are not carried.

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED.

Owner, 2026-11-11: "go on in the accuracy enhancement cycle a little bit more so to make vixana stacking better and
also to figure out what parts of the engine could be enhanced to be better than the current version and better than
autogluon". The entry gate for the sealed set is replaced by `vs_autogluon_v2_registration.md` §9 (Amendment 2).

## 1. Compressed cycle: result and loss review

Source: `compressed_cycle_result.json` (168 cells, 0 failures, 1 machine-limited cell: 312 fold 2).

| Line | Won / lost / tied | Median gain | Owner rule (+1%, 10/14) |
|---|---|---|---|
| G-next vs G-final | 7 / 5 / 2 | +0.002% | **failed** |
| CPU-next vs V5.7.1 | 7 / 4 / 3 | +0.001% | **failed** |

These reserve numbers are contaminated and used here for diagnosis only.
- **Gains were on small CV tables.**
  - Both lines: profb +1.08% / +0.92%.
  - G-next: waveform +0.57%, hill-valley +0.51%.
  - CPU-next: scene +0.68%.
- **Ceiling:** 2 of 14 tasks (mushroom, cjs) are at the ceiling on both lines.
  - seattlecrime6 has identical scores on both arms: no lever fired, so this is not a ceiling.
  - The +1% rule was too demanding for incremental levers.
- **Tables above 30k rows:** −0.08% to +0.01%. P1, P4 and L2 do not run there, because the core switches to
  holdout above `cv_max_rows` = 30,000.
- **P3a fired 2 times in 84 cells.** The P2 GPU GBMs got weight only on holdout tables, with no gain.
- **P1 and A1 are not grandfathered.**
  - P1 raised the frozen median wall time from 139–152 s to 257 s, for +0.002%.
  - A1's group went 4 wins / 1 loss on the GPU line. On the CPU line, the same 5 tables gave 2 / 2 with median 0,
    and the CPU line has no A1.
  - Both go through the design ablation in §4.

## 2. Losses against AutoGluon, and the lever that targets each

Sources: `vs_autogluon_v1_losses_{S,M,L,reserve}.md`. "Real" means the loss survived the paired-bootstrap noise
check.

| Task (stage) | Loss, pair | Cause (loss review) | Targeting lever | Did a compressed-cycle lever fire? |
|---|---|---|---|---|
| mozilla4 (reserve, 15k × 5) | −1.15% G vs extreme, real | T9: AutoGluon's PrepLightGBM generated features | **A2b** (§3) | A2 fired with weight 0.04–0.18; gain +0.003% / +0.04%; gap not closed |
| nafld1 (L) | −4.35% G vs extreme, real | T9 | **A2b** | not in reserve |
| open_payments (L) | −1.85% G vs extreme, real | T9 | **A2b** | not in reserve |
| scene (reserve, CPU) | −0.73% vs best, real | selection overfit among near-equal candidates (1 CV repeat) | **S4** guard, P1 repeats | P1 fired: +0.68% |
| Indicators_of_Anxiety (L) | −20.5% V5.7.3 | T8: budget-bound at 10k+ rows; the L2 stack cuts log loss 0.23 → 0.16 when it finishes | **S1'** (cheaper level 1 so L2 finishes) | not in reserve |
| ae_price (L) | −16.6% V5.7.3 | T8: 4 of 25 candidates, no stack level | **S1'** | not in reserve |
| IEEE80211aa-GATS, mtp (M) | −4.5%, −0.9% V5.7.1 | T4: budget-bound regression | fixed in V5.7.3 (cheap-first screen) | – |
| USPS (M) | −11.5% V5.7.1 | network weaker on pixel data | out of scope | – |
| OSMI (M) | −0.8% V5.7.1 | RandomForest missing | T4 (fixed) | – |
| seeds, autoUniv (S/M) | −0.2% to large | T5: TabICL weight from a 20% holdout | lane TabICL out-of-fold (<1k rows) | fired on 470 only |
| airlines, BitcoinHeist (L) | −0.34%, −0.18% | T4 member mix | low priority | – |
| profb, waveform, hill-valley, albert, higgs (reserve) | various | **noise** by the bootstrap | none | – |

**Reading:**
- The largest real losses come from feature generation (T9) and budget-bound stacking (T8).
- Only scene is a pure selection loss.
- Tables above 30k rows are not a loss source. On the reserve, G-final beat AutoGluon best and extreme on 4 of 4
  above 30k rows. The S1 premise of revision 1 ("largest structural gap") is withdrawn.

## 3. What stacking gives AutoGluon (existing receipts, free)

AutoGluon logs, 300 s budget:
- **CPU best_quality** stacked (`num_stack_levels=1`) in only 125 of 361 cells:
  - 15 of 48 raw-string cells;
  - 110 of 313 category cells.
  - The rest ran `levels=0`: bagging plus WeightedEnsemble_L2 only.
- **GPU extreme_quality** never ended on a stacked model at 300 s: its best model was WeightedEnsemble_L2 or none in all 283 cells.
- In the 122 stacked runs with both scores, WeightedEnsemble_L3 beat WeightedEnsemble_L2 on validation in 102,
  tied in 20 and lost in 0. The median gain was +1.22% (quartiles +0.24% / +10.3%).
- This is AutoGluon's own OOF validation, which is optimistic for a stack fitted on the same folds. It is a ceiling
  on what L2 adds, not a measured test gain.

Compare Vixana's L2 on the 10 reserve CV tables (fold 0):
- G-final: L2's best model beat L1's best model on 2 of 10.
- V5.7.1: it did so on 5 of 10.
- Caruana weight on L2 is usually 0.

This is not like for like: AutoGluon compares ensemble against ensemble, while this compares the best L2 model against the best L1 model. Arm L records Caruana(L1) against Caruana(L1 ∪ L2) on every design cell (`stacking_cycle_levers.md` S4). No conclusion is drawn until then.

## 4. Levers (default-off, general by construction)

| Id | Lever | Fires on | Ablation / record |
|---|---|---|---|
| S2 | **L2 inputs, size-adaptive.** Per-family caps follow AutoGluon's `max_base_models_per_type="auto"` (1 per family below 1,000 rows, rising to 12 at ≥ 50,000; `stacker_ensemble_model.py:52–60`), taken after the P1 fill. Two arms: AutoGluon rule vs all L1 models. | All CV tasks | Both arms on design |
| S3 | **L2 stackers.** A regularised LightGBM (capped leaves, strong L2 penalty) and ridge on logits, each bagged on the same folds and repeated by the fill. | All CV tasks | Against the current `l2~*` |
| S3b | **Kumo / TabICL as an L2 stacker.** G only. | G, CV tasks | Own ablation; record VRAM peak |
| S4 | **L3 selection.** Caruana over L1 ∪ L2, with an xfit check that L2 helps; ties go to L1. | All CV tasks with L2 | Unit tests and design evidence first (P4's xfit fired on 1 reserve task) |
| S5 | **Regression L2:** S2–S4 ported to `core/regression.py`, replacing `stack~*` when on. | Regression CV | Most relevant to v2 (16 of 30 are regression); evidence so far is one table (sulfur) |
| S1' | **Cheaper level 1 on budget-bound tables.** Fires only when the projection shows that L2 cannot finish. Full-row k=3 folds only when that projection fits; **never subsample rows to make it fit**. Record `memory.peak`. | T8-type tables | Confirmation has 12 tables above 30k rows but only 1 is regression, so large regression cannot be confirmed |
| A2b | **RSFC member** (`stacking_cycle_levers.md` §1, §3): AutoGluon's RandomSubsetFeatureCompression, which closes all 3 T9 gaps in the free diagnostic | CV tasks | Arm R |
| P1, A1 | Re-tested, not kept by default | as before | Design ablation (§1) |
| P3a, P2 | Dropped | – | Cycle evidence: no effect |

## 5. Protocol

1. **Develop on the `corpus_v1` design split** (58 tasks, cached, disjoint from the sealed v2 set and the reserve;
   reviewer-confirmed: 0 matches by did, name and containment).
   - Folds 0–1, 300 s, against the frozen arm, with an ablation per lever.
   - Keep or drop decisions use the design split only.
   - Rounds are run only on the subset where a lever fires.
2. **At most two development rounds**, then freeze one combined version per line and register its code identity.
3. **Confirmation read, once per line,** on the 57-task confirmation split. This is the second development split, not
   fresh. The gate is Amendment 2: Wilcoxon p < 0.05, median ≥ 0 within each task type, and the time rule.
4. **Reserve and XL:** re-ranking only, never adoption.
5. **Before spending v2:** give the owner an estimate of the odds from the serial receipts.
   - Reserve, G vs best: +0.57%, p = 0.008.
   - Reserve, CPU vs best: +0.40%, p = 0.11, a tie.
   - v2 needs every stratum to pass on 10 tasks, plus Wilcoxon p < 0.05.
   - The owner decides.
6. **Sealed vs_autogluon_v2:** only after the owner decides, under its registered rule.

## 6. Cost

- One design round on the firing subset: about 6–10 h.
- Two rounds plus a combined check: about 1.5 days.
- Confirmation: about 19 h per line.
- Sealed v2: 1–1.5 days.
- Total: about 4–5 days.
- Counted runs need the machine quiet (Jarvis and Ollama off, ≥ 9 GiB free).
