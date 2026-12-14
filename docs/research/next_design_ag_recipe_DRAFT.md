# next_design_ag_recipe: AutoGluon's recipe plus a foundation-model member, smoke test only (DRAFT)

**DRAFT, 2026-11-18.** Not registered, no code, no cell.

**Owner, 2026-11-18** (asked after the explanation of how AutoGluon spends its budget): "I think we could use this
from the best quality, this 4 point ... also same in the extra quality ... draft it for like maybe a smoke test for a
new design before we finish up the Q2 paper."

The reviewer decides where it fits. The frozen engines in the paper (V5.7.1 and G-final) are not changed by anything
here.

## 0. Why, and what the evidence already says

AutoGluon `best_quality` spends its budget on four things, and `extreme_quality` adds a fifth:

| # | AutoGluon | Vixana today | Tested alone on design tables |
|---|---|---|---|
| 1 | repeated k-fold bagging (n_bag_sets) until the time is used | 5-fold CV, one round; `fill_budget` exists, default off | budget_fill_v1: median +0.013%, 29/17, two large losses → not kept |
| 2 | a large zero-shot portfolio (TabRepo-style, `configs/zeroshot`, Apache-2.0) | 12-config meta-learned portfolio (`v5_2_portfolio.json`, 84 candidates, 58 tables) | not tested; fresh_descriptive_v1's `@noportfolio` ablation will measure what ours is worth |
| 3 | multi-layer stacking: L2 sees L1 out-of-fold predictions **and** the original features; weighted ensemble on top | L2 for classification (`l2`), a smaller stack for regression; Caruana selection | stacking cycle: S2 (AG-rule L2 inputs), S4 (guarded L3 selection), S5 (regression L2) → not kept (L2 regression 6/4/2, worst −1.8%) |
| 4 | feature generators (incl. RSFC) | V5.6 prep (text, dates, numbers in text) | stacking cycle A2b RSFC: 14/10/26, median 0 → not kept |
| 5 (extreme) | foundation models as members (TabICL, Mitra, TabPFN-type), on GPU | G-final: Kumo-Tabular lane on GPU; CPU line has none | **the only lever with a large effect:** G-final vs V5.7.1 on v2 19/7/3; vs AG CPU 25/3/1, +3.91% (V5.7.1: 18/11/1, +0.21%). C3k (Kumo on CPU): 26/14/5, multiclass 7/2, regression 10/3, but it hit the 3.5 GiB cap on 10 tables |

**Reading.** Items 1, 3 and 4 were each tested alone and gave nothing on CPU design tables. Item 2 was never tested
at AutoGluon's scale. Item 5 is where the gap is. What has **not** been tested is the recipe as a whole: 1–4
together, where repeated bagging and a larger portfolio give level 2 more varied inputs, plus a foundation-model
member that fits the memory. That is this design.

## 1. Design (two lines, mirroring best and extreme)

**N-cpu (best-quality analogue)** = V5.7.1 plus:
- (1) `fill_budget` (repeated CV rounds until the budget is used; exists, from budget_fill_v1);
- (2) a larger portfolio: AutoGluon's zero-shot CPU configs mapped onto Vixana's learners where a family exists
  (LightGBM, CatBoost, XGBoost, Extra Trees, RF, kNN, MLP). **New code.** The licence is Apache-2.0; the record
  states what is taken and where from;
- (3) S2 + S4 + S5 (the stacking-cycle levers; exist, default off);
- (4) A2b RSFC (exists, default off);
- (5) a **memory-safe CPU foundation member**: the C3k2 design (Kumo-small on CPU with a memory and time guard from
  `c3k2_registration_draft.md`), or TabICL-v2 on CPU if the guard cannot fit 6 GiB. **Guard code is new.**

**N-gpu (extreme-quality analogue)** = G-final plus (1)–(4). The GPU lane (Kumo) is unchanged; a second GPU member
(TabICL-v2 on GPU, already in the AutoGluon GPU venv) is optional, behind the same lane guard.

Every lever is default off and switched on only by its options block, so V5.7.1 and G-final stay byte-identical.

## 2. Smoke test (engineering only; no accuracy claim, no keep decision)

**Purpose:** does the recipe run on this laptop inside v2's limits?

**Tables:** the 12 corpus_v1 design tables of `v2_run.design_rows()` (4 per type, bands S, M, M, L, picked by the
smallest sha256(did), never v2 or fresh tables). Fold 0, 300 s.

**Arms:** V5.7.1, N-cpu, G-final, N-gpu. 48 cells, about 4–5 h serial.

**Checks (pass = all of these):**
1. Every cell finishes with a score, with no runner fault.
2. Peak memory is under the v2 caps (6 GiB S/M, 8 GiB L), and there are no cgroup OOM kills.
3. Wall time: max ≤ 1.2 × 300 s and median ≤ 1.05 × 300 s, per arm (v2's time rule).
4. Each lever fires where it should, and its share of the wall time is reported: bag rounds, portfolio items trained,
   L2/L3 used, RSFC fit, foundation member run or skipped by its guard.

**Scores are recorded and labelled "design tables, smoke, no claim".** They are reported with the checks, but they
decide nothing.

## 3. What a pass allows, and what it does not

- A pass means only that the design is runnable inside the paper's environment limits.
- **No accuracy claim is possible before a fresh decision set exists.** fresh_source_v1 failed its supply rule;
  fresh_descriptive_v1 is descriptive only; v2 is spent.
- So in the Q2 paper this appears at most as future work ("a design that combines ... is runnable on the same laptop;
  its accuracy has not been evaluated"), and no smoke number appears.
- A real test needs its own registration on tables no Vixana decision has seen.

## 4. Cost and machine time

- **Code:** the portfolio import (2), the CPU foundation-member guard (5) and one preset per line. About 1–2 days of
  agent work, done while the counted runs go on (code only, no cells).
- **Smoke:** about 4–5 h of machine time, **outside** the counted passes (nothing runs beside a counted cell).
  - It could go between the v2 1 h pass and fresh_descriptive_v1, or after fresh_descriptive_v1.
  - It adds about 5 h to the 8.5-day chain.

## 5. Questions for the reviewer

1. Is a smoke-only draft acceptable now, given that no accuracy decision can follow before the paper?
2. Where should the 5 h go: between the v2 1 h pass and fresh_descriptive_v1, or after the whole chain?
3. Item (2): AutoGluon's zero-shot configs are mapped onto Vixana's learners, not AutoGluon's models. Is that the
   right reading of "use the four points", or should N-cpu call AutoGluon's own trainers? Calling them would make it
   AutoGluon inside Vixana, which the paper would have to say.
4. Item (5): C3k2's guard or TabICL-v2 on CPU first?

## 6. Reviewer review (2026-11-18): accepted as a smoke-only, engineering-readiness draft, with conditions

1. **Smoke only.**
   - One smoke run, with engineering fixes only.
   - Any change motivated by the smoke's scores (tuning a lever, choosing a preset because it scored well) needs a
     new registration.
   - Scores stay "design, smoke, no claim" and never enter the paper. The paper may say only: "a combined design is
     runnable on the same laptop; accuracy not evaluated".
2. **Placement: after the whole chain** (v2 60 s, 1 h, fresh_descriptive_v1 main and ablations).
   - The only acceptable earlier slot is after the 1 h pass and before fresh_descriptive_v1, and only if the owner
     asks. Never beside a counted cell.
   - While the chain runs, there is code and light editing only. Anything that loads a model or runs an engine
     waits, or runs on at most 1 core and 1 GiB.
   - Development happens on a separate research branch: not the 6.2.0 branch, not PR #1, not the frozen worktrees.
   - After the code lands, a tree-hash check confirms that V5.7.1 (fb50604 trees) and G-final are byte-identical.
3. **Item 2: map AutoGluon's zero-shot configs onto Vixana's learners; never call AutoGluon's trainers.**
   - The record states:
     - the exact source: AutoGluon version, file, config ids, and the Apache-2.0 attribution;
     - what was dropped for lack of a family.
   - **Risk the paper must carry:** AutoGluon's portfolio was meta-learned on TabRepo/OpenML datasets, some of which
     may be Vixana design or v2 tables. Any later evaluation of N-cpu needs an overlap audit of the portfolio against
     the decision tables, on top of Vixana's own used set.
4. **Item 5: the C3k2 guard first.**
   - It has a registered design, measured B1b data, and a rows × columns projection of time and memory.
   - If the guard cannot fit 6 GiB on a table, the lane is skipped there, never run into the cap.
   - TabICL-v2 on CPU is the fallback. Before any code for it:
     - one uncounted pilot on 3–4 tables (memory, time per fold, 2 threads);
     - a check of its weights licence (v1 is BSD; v2 must be checked, not assumed).

**Added to §2's pass criteria:** any cell with a cgroup OOM kill or a time-rule failure is a FAIL of that arm for the
smoke. It is recorded, not rerun. Each lever's firing share is reported.

**Added to §3:** five levers are switched on at once, so a pass cannot say which lever matters. No pass is evidence
for any single lever.

**Next:** the draft becomes a registration and goes to the reviewer before the smoke code is hashed. No cell runs
before that.

## 7. Amendment: the neural members (owner idea; reviewer ruling 2026-11-18). Both default off

**Owner:** "can we get a neural net owns from Vixana, like AutoGluon have their own neural net? ... use something
already exists ... make it bigger ... and at the same time we don't have to recreate it from scratch."

V5.7.1 already has its own PyTorch net, `_TorchMLP` in `research_core_v5_7`. It has a plain MLP and a TabM-style
ensemble, both with RealMLP-style preprocessing.

**(a) Inside item 2: map AutoGluon's neural configs onto `_TorchMLP`.**
- NN_TORCH (21 configs) is mapped where the parameters correspond: layers, width, dropout, learning rate, epochs and
  embedding size.
- FASTAI (23 configs) is mapped only where `_TorchMLP` has an equivalent.
- The source record gives the AutoGluon version and file, the config ids taken, the parameter mapping table, and each
  dropped config with its reason. The Apache-2.0 attribution stays.
- **Only hyperparameter values are taken; no AutoGluon code or weights are copied.**

**(b) Item 5b, N-gpu only: a TabM-style `_TorchMLP` member on the GPU, used only when the Kumo lane guard skips the
lane.**
- It sits behind the same time and memory projection.
- It runs only on an otherwise idle GPU, never beside Kumo on the 4 GB card.
- GPU nondeterminism is recorded (seed, deterministic flags set or not), so a smoke cell's score is not taken as
  bit-for-bit reproducible.
- The firing report counts 5b separately from 5.

**Not done:** no fine-tuning of a pretrained net (kumo_ft_v1 was negative on this GPU). "Bigger" means width and
depth in the portfolio, which is (a). TabM and RealMLP serve as architecture references only; their licences are
recorded before anything is reused.

**Expected value, stated before the smoke:**
- Per-table nets on 2 CPUs at 300 s rarely beat GBDTs alone. Their value is ensemble diversity.
- G-final's large wins came from the pretrained member, not from per-table nets.
- This adds one more lever, so §3 stands: a pass says the combination is runnable, not which lever matters.
