# Standard: Vixana journal paper after external review (Q2 journal, major revision)

The target is `paper/main.tex`, a LaTeX research paper. Red `\pend{...}` markers are numbers that a running experiment
will fill; do not raise a finding only because a value is pending. Do raise one if the surrounding claim would be wrong or
unsupported for plausible outcomes of that number, or if the text commits to a conclusion before the number exists.

## A. The external reviewer's comments (each must be resolved in the text, or honestly scoped out)
1. Headline must not rest on GPU+FM vs CPU-only baselines or on extra time; caveats must be in the abstract.
2. Code and receipts must be available to reviewers at submission (anonymised is fine).
3. Novelty must be stated precisely; components (bagging, stacking, Caruana selection, portfolios, the FM) are prior work.
4. Licence wording: Vixana is PolyForm Noncommercial; "commercial use" claims must be clear about what they refer to.
5. Row-index columns may leak the label; must be checked and reported.
6. Every system must get the same time budget under the same rule (no 1.2B for Vixana only).
7. An AI re-running scripts is not independent verification; call it an automated consistency check.
8. Failure penalty must not be arbitrary or decide results; show sensitivity (0%, 5%, rank-based...) and one symmetric policy.
9. Multiple-comparison correction must cover all comparisons.
10. Variance must be reported: more folds/seeds, confidence intervals.
11. The memory cap must not manufacture comparator failures; revisit it.
12. Ablation must change one switch at a time.
13. A foundation-model-alone baseline is required; the value of the AutoML system over the FM must be stated.
14. No critical-difference bar without a Friedman/Nemenyi test.
15. Failures must be treated the same for Vixana and comparators.
16. Ties need a practical tolerance, not 1e-12.
17. 8-10x error reductions must be explained or checked for leakage/pretraining overlap.
18. If the ablation shows the architecture adds little, the paper must say the FM drives the result.
19. Development history belongs in an appendix.
20. FM pretraining overlap is a key threat; check it or say what is unknown.
21. The conclusion must not over-claim and must carry the caveats; "should generalise" must be a stated hypothesis.

## B. General standard for an empirical systems paper
- Every claim in the abstract, introduction and conclusion is supported by a result in the body, with the same scope.
- Decision rules are stated before results and applied as stated; post hoc analyses are labelled.
- Comparisons are fair (same budget, hardware stated, same failure handling) or the asymmetry is stated next to the claim.
- Numbers are consistent across abstract, tables and text.
- Structure: a reader can find the question, the method, the protocol, the results and the limits without reading the appendix.
- No file paths, commit hashes or internal run names in the main text.
- Plain, precise prose; no marketing language.

## Severity
- Blocker: a claim is unsupported or wrong, a reviewer comment in A is unresolved, or a comparison is unfair without saying so.
- Major: a claim is scoped too broadly, a needed caveat is missing, a result is hard to find or ambiguous.
- Nit: wording, formatting, small inconsistencies.
