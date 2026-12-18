# Review of the multi-agent paper, round 1 (skeptical reviewer, cold read)

Scope: `paper-v5-agents/main.tex` at `work/d-multi-agent-paper`. Only existing results were used. No number or citation was added that is not computed from, or quoted from, a file in this repository. "Status" says what round 1 did.

## What I checked and found sound

- Liveness table: 2,525 + 82 + 494 = 3,101; 82 + 494 = 576 (18.6%); runs A and B sum to 100 and to 73%.
- Tally table: every column sums to 15 or 12 tasks; the "no rescue" counts match the text.
- Code size: 96 files / 32,373 lines (`backend/brain/v5`) and 24 files / 12,988 lines (`backend/brain/v4`) recomputed with `wc -l`.
- Fold wall times: median 1,125 s, p10 796 s, p90 2,154 s, max 5,235 s match `evidence/v5_logs.json`.
- All 43 cited keys exist in `refs/references.bib` (16 entries are unused).

## Findings

| # | Severity | Finding | Evidence | Status |
|---|---|---|---|---|
| 1 | Major | "Four of six roles added nothing" overstates the ablation. The sixth role, memory retrieval, was **not** ablated: the record says `MECHANISM_ABSENT` ("memory was never built"). The honest count is four of the **five** roles that could be removed. | `docs/v7/v7_contribution_table.json`, row `drop_memory_retrieval` | Fixed in abstract, introduction, design, RQ2 and conclusion; table label now "full team (six roles)" |
| 2 | Major | The role-ablation null is bounded by the harness, and the paper did not say how. The record states that identical results are "a property of the aggregation" (top-three vote over five candidates), and that role opinions are cached per condition at temperature 0, so the five seeds vary only the fold assignment. The paper's seed deviations therefore measure fold noise only. | same file, `proposals` and `limitations` | Added a two-sentence caveat paragraph to RQ2 and extended the limitations |
| 3 | Moderate | "Removing the strategist changed both studies in opposite directions" is not supported for classification. The balanced-accuracy drop is 0.0126 against a seed deviation of 0.0119 (about 1.06 deviations), and the record says to read a delta smaller than its dispersion as no effect. Only the regression change (0.65 against 0.015) is clear. | per-study means and deviations in the same file | Fixed in abstract, RQ2 and conclusion |
| 4 | Moderate | The accuracy claim ("13 of 15 below AutoGluon") has no quantification beyond counts. | Table `tally` | Added a sign test across tasks: 13 of the 14 non-level pairs are worse, two-sided p = 0.0018 (2 x 15 / 2^14, computed from the counts, caveated: tasks as units, hardware and budget differ) |
| 5 | Moderate | "All numbers were recomputed ... by an independent reviewer" cannot be traced to a file; it rests on review sessions visible only in commit messages. | `git log -- paper-v5-agents` | Reworded to say what the repository can show |
| 6 | Open | The paper cannot say how much of the accuracy gap the agents cause. An agents-off arm of the same pipeline has never been run. An agents-off switch already exists in the code (`VIXANA_DETERMINISTIC_AGENTS=1`, per `EVIDENCE_INVENTORY.md`). | `EVIDENCE_INVENTORY.md`, "What is missing" 1 to 4 | **Not fixable from existing results.** Needs the registered study; blocked on RAM and D0. Already stated in the limitations |
| 7 | Open | One run per fold, with sampling stochastic: run-to-run noise of the pipeline is unknown, and the comparison with AMLB uses different hardware and budgets (3 h per task against 1 h per fold). | limitations section | Already disclosed; not fixable without runs |
| 8 | Open | The call logs behind the liveness table and the per-fold logs are not in the repository, so the liveness counts can be quoted but not recomputed here. | `EVIDENCE_INVENTORY.md` "What is missing" 5 | Disclosed in the reproducibility text; the original logs are outside this repo |
| 9 | Minor | The compiled `main.pdf` in the folder is now older than `main.tex`. | file dates | Rebuild when a LaTeX install with `booktabs` is available; this machine lacks `booktabs.sty` and I did not install packages |

## Verification of the round-1 edits

- Brace and dollar-sign balance of `main.tex` checked by script (391 / 391, even dollars).
- **Not compiled**: `pdflatex` stops on the missing `booktabs.sty`. The edits are text-only and do not add packages, labels or references, so the risk is low, but a real build is still owed.

## Round 2 (re-read of my own fixes)

- Searched the paper folder for leftover "four of six" and "opposite directions" wording: none remain in `main.tex`; `EVIDENCE_INVENTORY.md` row E4 had the same overclaim and is corrected.
- Re-derived the sign test: 14 non-level pairs, 13 worse; two-sided p = 2 x (14 + 1) / 2^14 = 0.00183, matches the text.
- Checked that no new citation key or label was introduced (43 keys, all in the bibliography).
- Remaining open items are the ones that need runs or a LaTeX install: findings 6 to 9 above. Two rounds used.
