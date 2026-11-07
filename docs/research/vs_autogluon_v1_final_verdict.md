# vs_autogluon_v1: final verdict (registered wording, reviewer ruling 11-07)

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED. Source: `vs_autogluon_v1_final_results_post.json` (final_eval_post with
corrections 1-4).

Under the pre-registered rule, **"Vixana beats AutoGluon 1.6.3" is not established.** The XL stage (10 tasks) was not
decidable on the 15.4 GiB test laptop. Per pair, 3, 5 and 3 of the 10 XL tasks were machine-limited (G-final vs best,
G-final vs extreme, V5.7.1 vs best), against a registered limit of 2. On 46684 and 46697, Vixana's own runs exceeded
memory: G-final failed with heavy swap, and V5.7.1 exceeded the swap limit. On 1483, G-final also exceeded it. On the
decidable XL tasks the results were near-ties, with medians of +0.01% to +0.09%. On S, M, L and the reserve, all three
pairs passed every stage gate.

S/M/L ran against AutoGluon's category arms in a contended 4-lane regime. The reserve ran against the raw-string arms
in the serial regime, and its margins were about 4× smaller: medians +0.4% to +0.9%, with CPU vs best at p = 0.11, a
tie by the evidence. The pooled Wilcoxon (p < 0.001, n = 71-73) mixes these regimes, so it is reported, not claimed.
On the 18 tasks where AutoGluon extreme completed, G-final won 13/3/2, median +0.50%, p = 0.005.

| Pair (raw arms) | S | M | L | Reserve | XL | Reserve+XL Wilcoxon (descriptive) |
|---|---|---|---|---|---|---|
| G-final vs AG best | PASS | PASS | PASS | PASS (11/2/1, +0.57%, p 0.008) | NOT DECIDABLE (3/10 limited) | p 0.008 |
| G-final vs AG extreme | PASS | PASS | PASS | PASS (10/3/1, +0.89%, p 0.013) | NOT DECIDABLE (5/10 limited) | p 0.0026 |
| V5.7.1 vs AG best | PASS | PASS | PASS | PASS (8/5/1, +0.40%, p 0.11) | NOT DECIDABLE (3/10 limited) | p 0.113 |

Disclosures:
- The compute regime (item 18).
- The AG_SKIP correction: 7 false re-runs, 10,551 s wasted.
- Overlap sensitivity: robust in all variants.
- The S/M/L memory-skip disclosure, corrected (L extreme 9/60).
- The Vixana memory failures on XL. This is a product defect, for which an engineering fix is registered separately.
