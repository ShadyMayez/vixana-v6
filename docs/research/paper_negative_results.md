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
