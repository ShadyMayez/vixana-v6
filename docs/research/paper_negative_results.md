# Negative results for the paper

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED. One entry per pre-registered experiment that did not pass, with its numbers
and where the evidence is. Results are not retuned or rerun.

## kumo_ft_v1, classification head (2026-11-18)

**What was tried.** Full fine-tuning of Kumo-Tabular small (classifier) on 143 real OpenML tables:
- 20,000 steps, lr 1e-5, L2-SP 1e-3;
- NVIDIA's training recipe, contexts of 256–2,048 rows;
- one laptop GPU (GTX 1650 4 GB).

**Result.** No checkpoint beat the original weights on the validation-select tables. The registered stop rule fired
(best step 0, WiSE α = 0).

| Context | Tables | Relative log-loss gain at step 20,000 | Range over the 20 checks |
|---|---|---|---|
| 8k | 11 | −0.68% | always negative, about −0.3% to −1.5% |
| 4k | 15 | −1.04% | about −0.7% to −1.4% |
| 1k | 20 | −0.03% | about −0.9% to +0.3% |

**Evidence.** `docs/research/kumo_ft_v1_freeze/classification/` (summary.json, log.jsonl, weight shas); registration
`docs/research/kumo_ft_v1_registration.md` §10.

**Reading.** At this scale (143 tables, short contexts, a 4 GB GPU), fine-tuning on real tables did not improve a
foundation model pretrained on synthetic data, even on held-out tables from the same pool.

## kumo_ft_v1, why no gate could be reached (design limit, 2026-11-18)

- kumo_ft_v1 ends with **no shippable or claimable result**.
- The classification head stopped at model level.
- A regression-only gate A was undecidable by design:
  - the gate-A holdout holds 6 regression tables, and the registered minimum is 8 non-tied tasks;
  - the regression head's 8k checkpoint selection rests on 4 validation tables.
- Any model-level regression number is listed here or under limitations only, **never as an improvement**.
- **For a next attempt, if any:** register it only with a pool that has enough regression tables of 8k+ rows, both
  for selection and for a gate subset of at least 8 tables.
- **Regression head:** stopped by the owner after under 1,000 steps (no validation check reached, no result), once
  amendment 6 had made gate A undecidable.

## budget_fill_v1: use the whole time budget on CPU (2026-11-18)

V5.7.1 with `fill_budget` (more CV repeat rounds) and focus off, against frozen V5.7.1, 57 design tables, 300 s, fold 0.
Keep failed: median +0.013%, 29 wins / 17 losses (rule needs 2:1), worst task auction_verification −18.6% MAE and
letter −10.8% log loss. Counts: 29 wins / 17 losses / 11 ties. Wall time rose from a 153 s to a 258 s median.
The CF losses are real: the same frozen C0 run twice (void run and rerun) differs by at most 0.46% on any table.

Limitation (registration defect): §4 imputes a failed C0 cell from CF while §5 excludes the unit. `decide` followed §4.
Under §5 (excluding the four invalid-swap tasks) the result is 26 wins / 16 losses with the worst task still −18.6%,
so the verdict does not depend on the clause.
More search time on the same portfolio does not buy accuracy at the median and adds heavy-tailed losses.
Receipt: `docs/research/budget_fill_v1_result.md`.
