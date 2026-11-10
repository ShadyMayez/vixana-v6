# Compressed accuracy cycle (owner directive, registered before any build or test)

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED. Registered 2026-11-06, during XL. **Owner decision:** the 13-15-day cycle in
`next_cycle_plan_v2.md` (2f3b9468…) is too long. It is replaced, for this project, by the compressed cycle below.
Its claims are limited as stated in §4.

## 1. What is built (after XL ends)

The seven levers of next_cycle_plan_v2 §2, as deltas to the frozen G-final and V5.7.1 options (lever state:
`engine_P1_contract.md` §11):
1. P1, budget filling with a time model;
2. P3a;
3. P2, the GPU second worker;
4. A1, Kumo-Medium;
5. P4;
6. the queued network fix and lane TabICLv2;
7. A2 Prep members, with the source rules of `vs_autogluon_v1_losses_reserve.md` §4.

They are built in `backend/vixana_engine/`, after its P3 parity gate passes. The result is one new version per line,
**G-next** and **CPU-next**.

## 2. Test (one shot per version, no tuning on its outcome)

- **Tables:** the 14 reserve tasks × folds 0-2, 300 s, under `final_eval`'s serial regime and gates (memory, disk,
  GPU, power, spawner, swap, item 19). That is 42 cells per version.
- **Baseline:** the existing final-evaluation receipts of `vixana_g1_2@final` and `vixana_core_v5_7_1`, not re-run.
  Valid because the regime is identical and the frozen arms are reproducible within 1e-12 at threads=2 (corrected 11-10: the identity check showed 0.0 on two small tables, which does not prove exactness; at threads=2 the frozen arm differs from itself by up to 1.1e-16, see §6). The
  AutoGluon receipts are reused for the secondary comparison.
- **Pairs:** G-next vs G-final, and CPU-next vs V5.7.1. Per task, the fold mean, with the final_eval.pair rule (a
  failure takes the other's score worsened by 10%). Secondary: each new version vs AutoGluon best and extreme (raw).

## 3. Decision rule (owner, fixed now)

A version is a **large gain** if, against its own frozen predecessor on the 14 reserve tasks, both hold:
- **median relative gain ≥ +1.0%**;
- **≥ 10 of 14 tasks won.**

| Outcome | Next step |
|---|---|
| Either line is a large gain | Build a fresh benchmark for the paper: a new, never-seen draw through the copy audit, registered before any run, testing the new versions against AutoGluon. |
| Neither line is a large gain | Close the project with the final evaluation's result. The new code may still ship as an engineering improvement only if it never loses by more than 2% on any reserve task; it carries no accuracy claim. |

## 4. Limits, stated before the result

- **Contaminated decision set.** The reserve is final-evaluation data, and the levers' re-ranking used its loss
  review (S3). A gain measured here is optimistic. It licenses only the decision to build a fresh benchmark. It is
  never cited as evidence in the paper.
- **No re-tuning.** If the rule fails, nothing is tuned and re-tested on the reserve.
- **Supersession.** next_cycle_plan_v2's per-lever screens and system checks on gen_v3 are not run. Lever-level
  attribution is therefore unknown, and the paper may not credit an individual lever.

## 5. Amendment 1 (reviewer, 11-06 ~12:20, before any build or test)

1. **Reproducibility control before the baseline is reused.** The identity check covered only 2 small Stage S tasks,
   and the cores make time-dependent screen and cap decisions (P1 contract A1).
   - First re-run both frozen arms on fold 0 of all 14 reserve tasks: 28 cells, about 3 h.
   - If every score matches its final-evaluation receipt to within 1e-12, the receipts are the baseline.
   - If any differs, the whole frozen baseline (84 cells) is re-run, interleaved with the new versions in a seeded
     order in the same window.
2. **Time rule, part of the decision.** Max wall ≤ 1.2 × budget and median ≤ 1.05 × budget. An over-budget run
   counts as a loss.
3. **Fresh benchmark sealed before any new-version reserve score is read.** After XL ends and before G-next/CPU-next
   reserve cells are scored, the following are registered, with the manifest sha256:
   - pool count, then draw, copy audit and hash of the fresh-benchmark manifest;
   - its strata, including a large bucket for any large-table claim;
   - its opponents: AutoGluon best and extreme, raw arms;
   - its gates and its claim wording.
4. **Per line.** The §3 rule applies per line. Only a line that passes goes to the fresh benchmark. The other line's
   code ships under rule 6 only.
5. **Coverage.** Before the run, list per lever the reserve tasks it fires on (from rows, width and classes).
   - A lever that fires on 2 or fewer of the 14 tasks is reported as untested by this cycle.
   - The reserve has no 1,800 s or XL cells, so it supports no large-table claim.
6. **Shipping rule (replaces §3's "never loses > 2%").** The new versions ship as an opt-in preset `best_next`. The
   frozen versions stay the defaults until a fresh benchmark passes. Shipping also requires:
   - P3 parity of the frozen presets;
   - zero failures on the reserve run;
   - the time rule.
7. **Additional limits (extends §4):**
   - (a) The reserve is doubly contaminated: it was seen, and its loss review shaped the levers (A2 priority, the
     scene and mozilla4 diagnoses).
   - (b) 10/14 wins is a go-gate, not a significance claim. A one-sided sign test gives p ≈ 0.09.
   - (c) Any paper states that the next versions were built after the reserve and its loss review were seen.

**Extra time from this amendment:**
- 3 h for the control;
- if the control fails, about 8 h for the full baseline;
- 2-4 h of draws and audits for the fresh benchmark.

## 6. Amendment 2 (reviewer, 11-10 ~01:00; registered while the control runs, before its result is read)

1. **The environment changed under the frozen arms.** The laptop went to Fedora 45:
   - Python 3.14.8 → 3.14.10, glibc 2.43 → 2.44, kernel 7.2.15, NVIDIA driver 615.78.08;
   - helper packages added to the user site: python-dateutil, six, typing_extensions, packaging, psutil, cffi, httpx,
     pillow, PyYAML, requests;
   - the gpu venv's python3 now links to /usr/bin/python3.14.

   The numeric stack is unchanged (numpy 2.4.6, scipy 1.17.1, sklearn 1.8.0, pandas 2.3.3, lightgbm 4.6.0,
   xgboost 3.3.0, catboost 1.2.10, flaml 2.6.0, torch 2.13.0+cu126). The full record is in
   `environment_after_fedora45/`: environment() per interpreter, pip freeze of both interpreters and of the user site,
   kernel, driver, OS.

   **Fallback, now unconditional:** any score difference > 1e-12, or any difference in route or members, for any
   reason, means the full frozen baseline (84 cells) is re-run, interleaved with the new versions in a seeded order in
   the same window. A difference is never explained away, and its cause is not attributed to time-dependent decisions
   alone.
2. **Tolerance.** The frozen arm is not bit-repeatable at threads=2: it differs from itself by up to 1.1e-16
   (engine_P1_contract.md §12). The control's 1e-12 score tolerance covers that. A different route or member set is a
   fail regardless of score.
3. **Engine coverage statement**, carried by every G-next/CPU-next claim:
   - P3 passed on synthetic and small tables (≤ 600 rows), both presets, light and full profiles, including the GPU
     lane on 3 tables at threads=1.
   - Not covered: real tables with text or dates, tables > 5k rows, the GPU lane at threads=2 and at the 60 s budget.
   - Engine paths for those cases stay off until they are covered.
4. **Wall-time context.** `compare()` also reports each control cell's wall time against the evaluation's, as context
   for any difference: the new kernel, driver and Python may shift time-based decisions.

## 7. Amendment 3 (reviewer, 11-10; registered before any G-next/CPU-next cell exists)

1. **Seed.** The interleaved run orders the 4 arms (G-final, V5.7.1, G-next, CPU-next) by a seeded permutation per
   task and fold, as final_eval does.
   - **CYCLE_ORDER_SEED = 20261110.**
   - It differs from final_eval.ORDER_SEED (20261105) and from the control, which used final_eval's order.
   - 168 cells: 14 tasks × folds 0-2 × 4 arms.
2. **Baseline.**
   - Each new version is paired only with its own frozen arm from the same window: G-next vs G-final, CPU-next vs
     V5.7.1. Final-evaluation receipts and control cells are never mixed in.
   - Noise floor: frozen run 1 (final evaluation) against frozen run 2 (this window), reported per task.
3. **Sequence.** The fresh benchmark is sealed (pool count, draw, copy audit, manifest sha) before the 168 cells
   start. No draw, download or audit runs beside a counted cell.
4. **Size of the sealed set: the owner's call (Q1).** If unanswered at draw time, the plan v2 default applies.
   - Amendment 1 requires a large bucket (> 100k rows) for any large-table claim.
   - If the owner chooses a set limited to ≤ 100k rows, the paper makes no large-table claim.
   - Any large bucket needs the registered memory guard before its result can carry a claim.
5. **Control report note.** The member differences in the control were on 312 G-final, 45038 G-final (GPU-lane
   cases) and 312 V5.7.1, which is a CPU-line case with an identical score.
   - The GPU lane, and the CPU line on 312, are not repeatable across the environment change.
   - The old receipts and the new frozen runs are **not interchangeable**.
