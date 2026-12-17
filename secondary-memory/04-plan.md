# Plan (what we will do)

Done means: every review comment has a recorded resolution (result with receipts, or an honest scope change), the paper
is rewritten, and the review loop has two consecutive rounds with no Blocker or Major.

1. [done] Extract the 23 comments; re-analyse v2 receipts under fair rules; leakage and contamination audits.
2. [done] Build the v2_fair_v1 harness and registration (+ Amendment 1 after review round 1).
3. [blocked] Commit the harness on local branch research/v2-fair (owner approved via the parent session; this session's
   permission system still asks for the owner's own approval).
4. [waiting] Start the runs when coupling-bench frees the GPU/RAM: smoke (uncounted) -> p1 -> p3 -> p2 -> p4, as the
   systemd unit vixana-v2-fair.
5. [done 2026-12-03] Round-1 fixes applied to paper/main.tex: outcome-neutral abstract/conclusion, old numbers marked
   with a red 'old' superscript, d and Holm m defined, inner/outer folds, systems table moved to the protocol, algorithm
   to the appendix, memory-cap wording, grouped rows (Skin_Cancer), TabDPT/TabICL contamination, licence facts only.
   Builds, 11 pages. Round 2 of the review loop runs after the results are filled (pending numbers dominate now).
6. When runs finish: run the analysis (fair_analysis.py over all roots), fill every red \pend value, redraw figures,
   write the readings honestly whichever way the results fall (registration §6 decides the wording).
7. Review loop rounds until two consecutive clean rounds (cap 5).
8. Owner-side: publish the anonymised code/receipt bundle for submission (R2).

## Final phase (owner 2026-12-03): novelty — a learned component, after the comment fixes are finished
Order: finish the fair re-evaluation and the comment fixes first (steps 1-8). Then this phase. It is the last one.

Why: the system uses known parts, so the paper's novelty is weak unless something new is shown to help on fresh data.

Candidates (pick one after the v2_fair_v1 results; at most two):
- N1 Per-table routing: before training, decide from cheap table features (rows, columns, task type, categorical share,
  target spread, a 10-second probe of the FM and one GBDT) whether to run the FM alone, the full ensemble, or the CPU
  pipeline only, and how to split the budget between the GPU lane and the CPU. Learned from development-table outcomes
  (meta-learning), never from the 30 v2 tables.
- N2 Learned budget allocation: predict the marginal gain of each phase (more inner folds, portfolio items, stacking,
  FM context size) from what the run has measured so far, and spend the remaining budget where the predicted gain per
  second is highest, instead of the fixed shares 0.15 / 0.6 / 0.97.
Steps:
1. Write the design and a registration (keep rule, fresh tables, budgets, comparators) BEFORE any test; reviewer gate.
2. Build on development tables only (corpus design split), with a leave-tables-out check for generality.
3. Fresh test set: tables never seen by Vixana (the 30 v2 tables are spent), e.g. OpenML/UCI/HF tables published after
   2026-11-10 or a newly drawn sealed set; at least 30 tables, same three strata.
4. Test the learned version against frozen G-final and V5.7.1 at the same limit, same rules as v2_fair_v1.
5. Keep it only if it passes the registered rule; report it either way. Paper section: "a learned budget/routing policy".
What "new" means here: a learned decision that uses the measured cost and gain of an FM vs an ensemble on small hardware.
Check related work first (AutoGluon dynamic stacking, Auto-sklearn 2.0 policy selector, FLAML cost-aware search, TabRepo)
so the claim is precise.

## Kumo-only rerun amendment (owner 2026-12-04; do right after v2_fair_v1 p4 ends)
Problem (night of 12-04): kumo_only / kumo_only@full fail on large tables (21 of 160 cells after p1: 6 capped, 15 @full;
tables 40922, 46026, 42345, 43078, 45913). G-final@tb and @tb_icl also failed on 45913 fold2 (cell RAM cap).
Root causes found in code:
1. predict_stepdown (backend/automl/v6/research_gpu_lane.py:191) catches only torch.OutOfMemoryError; 46026 raised
   AcceleratorError "CUDA error: out of memory", so the context was never halved.
2. Host-RAM cgroup kill (exit 137) cannot be caught in-process.
Fix: (a) also catch AcceleratorError whose message contains "out of memory"; (b) size the context before the first
call from rows x columns vs the cell memory cap; (c) harness retries a killed kumo cell once with half the context.
SCOPE (deliberate, 2026-12-06, agreed with the V6/G6 version plan): the fix lives ONLY on the kumo-only harness path
(tools/research/fm_only.py: its own step-down wrapper instead of importing predict_stepdown), or as an opt-in flag that
defaults off. backend/automl/v6/research_gpu_lane.py is NOT edited: G-final's code path stays byte-identical for the
paper (the harness checks the backend tree). G6 gets the same fix in its own module later.
TIMING: do not edit the v2-fair worktree while vixana-v2-fair runs: the runner stops on any code change (identity check).
Write the amendment and the code after p4 (or in a separate branch), commit, then rerun only the failed kumo cells.
Steps: write the amendment, reviewer gate (1-2 h) -> code + smoke (1-2 h) -> rerun ONLY the failed kumo cells (1-2 h).
Report the original failures AND the reruns. Never count a memory-cap failure as a loss or a win.
Paper finding to keep: inside G-final the same lane failures are caught and the CPU result is still produced
(graceful fallback) - a measurable thing the AutoML layer adds over the FM alone.

## Novelty phase: owner-agreed direction (2026-12-04), replaces N1/N2 as separate items
Assessment: N1 (routing) is close to Auto-sklearn 2.0's policy selector / meta-learning; N2 (budget allocation) is
close to FLAML cost-aware search, Hyperband/BOHB, AG dynamic stacking. Each alone is weak novelty.
Direction: merge N1+N2 into ONE cost- and memory-aware policy for FM + AutoML on commodity hardware
(4 GB VRAM, 16 GB RAM), motivated by v2_fair_v1 evidence (Kumo alone dies on large tables, AG extreme fails under the
cap, G-final survives only by a fixed fallback rule).
1. Cost model: predict peak RAM, VRAM and time per component (FM context size, ensemble members, stacking) from table
   shape; train on development-table receipts (every cell receipt already records them). Never the 30 v2 tables.
2. Policy: choose FM alone / full ensemble / CPU only and the FM context size. OBJECTIVE (2026-12-06, V6/G6 plan review
   round 4, owner auto-accepted): pick the plan with the highest predicted gain subject to predicted time <= budget and
   predicted 90th-percentile peak memory <= cap (time and memory are constraints, not divisors; this replaces the
   earlier "expected gain per second and per GB" wording). Replaces the fixed 0.15 / 0.6 / 0.97 shares. DELIBERATE CHANGE (2026-12-06, agreed with the
   V6/G6 version plan, docs/research/vixana_v6_g6_version_plan.md): the crash fallback is KEPT as a backstop under the
   learned policy (it no longer "replaces" it); the policy decides first, the fallback catches what it mispredicts.
3. Outcomes (register all four): failure rate within the cap; accuracy at equal budget; time to a given quality;
   the policy's misprediction rate (how often the backstop had to fire).
Naming: the novelty phase is engine V6.0 (CPU) / G6.0 (GPU) in the version plan.
FAIR CLAIM (2026-12-06, V6/G6 plan review round 4): every V6/G6 arm, policy on and policy off, gets the same backstops;
no in-cell retry in the benchmark (a cgroup kill counts as a failure; the harness's second attempt stays only as the
machine-noise check). Fresh-set (S1) arms: V6.0 policy on, V6.0 policy off, G6.0 policy on, G6.0 policy off, and
AutoGluon best (descriptive). V6.0 and G6.0 are judged separately, with a Holm correction. The paper's main results stay on
V5.7.1/G-final; its novelty section reports V6.0/G6.0 policy on vs off on S1, whichever way it falls.
Note: the v2_fair_v1 Kumo-only rerun (amendment above, item c: retry a killed cell with half the context) is a separate,
labelled baseline repair, not part of the V6/G6 benchmark rule.
   Expect small accuracy gains, possibly large failure-rate/time gains.
Framing: "cost- and memory-aware AutoML for foundation models on commodity hardware". Comparators for related work:
Auto-sklearn 2.0 selector, FLAML, AG dynamic stacking, TabRepo.
Timeline (~1.5-2 weeks): design + related work + registration + reviewer gate 1-2 d; build on dev tables with
leave-tables-out check 3-4 d; assemble >= 30 fresh never-seen tables (3 strata) 1-2 d; test runs vs frozen G-final and
V5.7.1 (~450-600 cells) 1-2 d; analysis + paper section + review rounds 2-3 d.
Risk: the fresh test may show only a small gain; the registered keep rule decides and we report it either way.

## D0 record-name collision: fix plan (drafted 2026-12-16, needs reviewer sign-off; problem in 03-problems-found.md)
Facts checked 2026-12-16 13:53 (receipts read, not assumed):
- 1404 records exist (1230 main, 174 b60): 1381 valid, 23 machine-memory-limited. Every record is one real cell at the cap
  its receipt says (`isolation.cgroup_memory_max_mb`): 1239 at 8 GiB, 48 at 3, 42 at 4, 41 at 5, 34 at 6 GiB. None is at a cap
  outside the plan, so all 1404 are usable cells once they sit under a label that names their cap.
- 840 cells still need a run: 281 at 8 GiB (242 grid, 26 b60, 13 additivity) and 559 pressure (3 GiB 133, 4 GiB 139, 5 GiB 140,
  6 GiB 147). This is the registered 2244 minus the 1404, so the plan loses nothing.
- Nothing reads the D0 folders yet (fitting is build step 7), so relabelling is safe. No test covers the grid specs.

Fix (one small code change, no change to what any cell computes):
1. Wait: let the running unit finish its 212 distinct-name cells (about 6 h at ~36 cells/h). They run at the cap their first spec
   has, which the receipt records, so they stay usable. Do not stop it and do not commit in `research-v6` while it runs.
2. Code (`tools/research/v6_grid.py`, `_spec`): label_suffix = `_cap{cap_mb}` for pressure cells (the b60 suffix stays). Pressure
   cells then write to `v6_0_d0_cap3072 .. _cap6144`, so no two of the 2244 cells share a record name. Add a test that the
   (label, record name) pairs of `specs()` are unique and number 2244 (this is the guard that was missing).
3. Relabel (move, never delete; keep a manifest `docs/research/v6_0_d0_relabel.json` with from, to and receipt cap): move each
   existing record whose receipt cap is not 8192 from `v6_0_d0` (cell_env json + `dev_*/fold*/<system>` folder) to
   `v6_0_d0_cap{cap}`. Expected: 165 records. Check that counts before and after match and that no record is left that
   disagrees with its folder.
4. Re-register: commit on research/v6, `v6_grid register` (new identity record; options file unchanged, same sha 55aad1ebc...),
   reviewer signs a short amendment: "cap added to the pressure label; 1404 earlier cells relabelled by receipt; same cells, same
   seeds, same order".
5. Run the 840 with the same command and unit settings; D0 then has 2244 distinct cells. Pace ~36/h gives ~23 h (the low-cap
   pressure cells may be slower or end in recorded cap kills, which count as failures, not reruns).
6. Check at the end: records = 2244, none skipped, `v6_grid plan` still prints 2244 and the part counts
   (pressure 724, grid 1260, b60 200, additivity 60).
Timeline: 6 h (current run) + about 1 day review and sign-off + about 23 h run = about 2.5 days.
Reviewer decisions: (a) accept relabel-by-receipt for the 165; (b) keep the 23 machine-memory-limited records as recorded
(no rerun beyond the registered single repeat); (c) the amendment text; (d) whether to stop the current run now instead of
waiting (no gain expected: its cells are all usable).
Do not: edit frozen V5.7.1/G-final code, change cell content or order, or fit anything from D0 before all 2244 are in.

## Two-model routing release (owner, 2026-12-16; draft 1, needs reviewer review)
Full plan: `docs/research/vixana_v6_routing_release_plan.md` (main checkout, untracked).
- Built on the S1 winner: V6.0/G6.0 if they pass S1, else the frozen line (= V6 policy off). Proposed name V6.1/G6.1;
  lever bundle moves to V6.2 (owner to confirm).
- Owner's idea: 2-3 top models, each best in part of the data; explicit regions (thresholds on real columns), each region
  uses the best blend there; fallback to today's blend when evidence is weak. No extra model fits (uses existing OOF).
- Prior art: FWLS 2009, DESlib 2018, Regularized Neural Ensemblers (AutoML 2025), Hellsemble 2025, Zhang et al. 2025
  (subgroup trees), AutoGluon L2 with original features (Vixana already has this: `l2~mlp`, `l2~lgbxt` with_x).
- Anti-overfit: depth <= 2, min region max(300, 15%), cross-fitted halves, Holm-corrected one-sided bound per region,
  shrinkage to global weights, whole-model check vs one fold SE, tables < 600 rows off.
- First step is a free go/no-go: `save_member_predictions` receipt option in the D0b commit, then offline headroom check
  on the 58 design tables. Stop there if no headroom.
