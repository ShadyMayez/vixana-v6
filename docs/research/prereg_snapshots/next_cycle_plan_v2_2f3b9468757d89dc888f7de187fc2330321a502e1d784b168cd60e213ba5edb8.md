# Next cycle (V5.8 / G2): plan v2, draft for registration

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED. Draft written 2026-11-05 21:30 EET, during `vixana-final`; reviewer round 3
applied the same evening (§8). **Cleared by the reviewer for registration.**

This draft is an **amendment of `next_cycle_plan_v1.md`** (sha256 `f0089fc1…710e6`). Everything in v1 stands unless a
row in §0 changes it. v2 merges in the surviving parts of "Beating AutoGluon research plan" after review rounds 2 and
3 ("Plan review round 2.md"; findings are cited as R1-x and Nx; round 3 in §8).

**Registration:** the ML session registers it as `next_cycle_plan_v2.md`, with its sha256 and a snapshot. Nothing in
it touches the final evaluation, `final_eval.py` or any frozen file.

Owner goal (unchanged): keep improving until Vixana beats AutoGluon on unseen data, with general improvements only.

## 0. Changes from v1

| Area | v1 | v2 |
|---|---|---|
| Compute regime | not stated | Every counted cell runs serially under the final evaluation's gates (§3), including screens. Development and confirmation use the same regime (R1-2). |
| IDs | P1, P2, P3a, P4, plus the queued network fix and lane TabICLv2 | Kept. New candidates are **A1-A6**, so they cannot collide with v1's IDs or with the architecture round's P5-P8 (log:75). The research plan's P0-P6 are retired (R1-3). |
| Time rule | P1 only: max ≤ 1.2 × budget (else a loss), median ≤ 1.05 × | Applies to **every** candidate. The share of cells above 1.05 × is reported and is not a gate. The research plan's "≤ 5% per cell" rule is dropped (R1-3). |
| Sealed set | S1 `vs_autogluon_v2`, "same strata" | Kept as the only sealed set (no `confirm_v1`). Its size and strata are an owner question (Q1), because of serial cost (N9). |
| Draw order | gen_v3 after the gen_xl cells | Only after the final evaluation ends. Order: pool count, then `vs_autogluon_v2`, then `gen_v3` (N7, N8). |
| Baselines | S/M/L numbers | Re-based on the final evaluation's one-regime analysis before any target is fixed (N1). |
| Large tables (> 30k rows) | not covered | Holdout stays. Subsample arms (c)/(d) are closed. Only full CV (arm b) may be re-tested, as A3 (R1-1). |
| Engine | not covered | Candidates are built as plugins in `backend/vixana_engine/` once consolidation P3 (equivalence) passes; until then, flags in the research wrapper (R1-4). |
| New candidates | none | A1 Kumo-Medium on 4 GB, A2 clean Prep feature members, A3 large-table full CV, A4 Mitra-v2 (research), A5 portfolio re-learning, A6 foundation-model settings. |

## 1. Honest expected margins

**Measured so far** (S/M/L stages, 4 contended lanes on SMT siblings, power state unrecorded; log:20, 42, 56):

| Pair | S | M | L |
|---|---|---|---|
| G line vs AutoGluon best_quality | 15/3/2, +2.26% | 17/1/2, +2.54% | 14/4/2, +2.00% |
| G line vs AutoGluon extreme_quality | 11/7/2, +0.18% | 13/5/2, +3.51% | Completed tasks only: 6/2, +0.37%. Of AutoGluon's 30 failed L runs, 12 were memory skips (machine-limited) |
| CPU line (V5.7.1/V5.7.3) vs AutoGluon best_quality | 14/4/2, +1.63% | 12/6/2, +0.54% (a tie by the evidence) | 12/6/2, +0.12% (a tie by the evidence) |

These numbers are probably optimistic for Vixana. In the serial regime AutoGluon gets about 3.5 × more compute per
fit, and more compute favours the system that fills its budget (prereg item 18).

**Expected after this cycle.** These are estimates, to be replaced by the one-regime numbers before registration:

| Opponent | Expected median / win rate | Why not more |
|---|---|---|
| best_quality, G line | +1.5 to +3%, 70-85% wins | The baseline is likely inflated (N1). The levers are mostly budget use. |
| best_quality, CPU line | 0 to +1.5%, 55-70% wins | The portfolio already exists, and its measured gain was +0.0 to +0.2% (N4). P1 is the main lever. |
| extreme_quality, completed tasks | 0 to +2%, 50-65% wins | `extreme` already has TabPrep and three foundation models. Foundation models are near-redundant; in-house, adding FMs tied (N4). |
| extreme_quality, including its failures | Not a method claim | Reported apart, and only from serial cells (R1-6). |

**"Large margin"** (median ≥ +5% and ≥ 80% wins on completed tasks) is **not expected** against either preset at
300 s on this machine. v2 does not promise it.

## 2. Levers, in order

Each lever is a delta to the frozen code. The order is expected gain × evidence ÷ serial cost.

| Order | ID | Lever | Delta to frozen code | Evidence | Fires on |
|---|---|---|---|---|---|
| 1 | P1 | Budget-filling repeated bagging and a time model | The core already has CV, a repeat loop (≤ 2 repeats above 5k rows) and Caruana. Add repeats until the deadline, best member first, with v1's cross-fitted keep-rule, plus a per-family fit-time model fitted on serial receipts | Unused budget: V5.7.1 used 25 s of 300 s in calibration, while AutoGluon fills its budget (prereg:401-402). AutoGluon and TabRepo bagging plus ensembling | Every table with leftover budget; mostly small and medium tables |
| 2 | P3a | Fold-level early stopping of candidates | New | Forgiving early stopping (+167% configurations); T11 displacement case (log:89) | Large tables |
| 3 | P2 | GPU lane as a second worker (GPU XGBoost and CatBoost folds above 10k rows; bagged TabM-style network) | New | The GPU idles after Kumo (next_cycle:13-15) | G line |
| 4 | A1 | Kumo-Medium on the 4 GB card | Change the memory-tier rule (`research_gpu_lane.py:273-277`) under the lane guard. The code and checkpoints exist | Smoke on the GTX 1650: Medium fits 10k rows (58 s, 2.5 GB). TabAbax: Medium 1898 vs Small 1797 (vendor-adjacent) | G line |
| 5 | P4 | Cross-fitted selector below 1,000 rows | New | T6 selection overfit (log:46) | Small tables |
| 6 | queued | Network fix redone at the root; lane TabICLv2 below 1,000 rows | As v1 | v1 lines 67-70 | Small and medium tables |
| 7 | A2 | Prep feature members, a clean reimplementation, added beside the existing members | New mechanism vs T9: arithmetic, OOF target encoding of categoricals and their crosses, and relative GroupBy features, fitted inside each fold, as extra members that GES can weight to zero | TabPrep: +161 Elo on tuned and ensembled LightGBM. T9 (a different, narrower generator, model-alone) failed 14/15 | ≥ a pre-registered row floor, numeric or categorical tables |
| 8 | A3 | Full CV above 30k rows (arm b only) with the self-choosing time projection | T12 arm (b) plus pre_xl's projection rule | (b) 2/7 on gen_xl, with 3 tables run in power-saver | > 30k training rows |
| 9 | A6 | Foundation-model settings: train-only selection to 256 features on wide tables, class-balanced support (binary), ≤ 10-class decomposition | Partly new. The lane already uses ECOC for Kumo above 10 classes | Mitra-v2 report (one source; FM measured against itself) | Wide or many-class tables |
| 10 | A4 | Mitra-v2 zero-shot as a GPU member | New member | Only fine-tuned and bagged numbers are published. Below Kumo-Small on TabAbax. Research only | G line |
| 11 | A5 | Re-learn the existing portfolio (`v5_2_portfolio.json`) for the new members and the serial regime | Re-learn, not build | The V5.2 portfolio gained +0.0 to +0.2% | Every table |
| — | research only | T10 numbers-in-text on a larger unit/list set; regression target transform as a per-dataset option chosen by OOF; PSEO stacker; FM→XGBoost distillation (product inference, not accuracy) | — | Weak or single-source evidence | — |
| — | dropped | LLM feature engineering (owner gate; −0.32% to +0.12% with AutoGluon downstream); symbolic regression and KAN features; synthetic rows; resampling; pseudo-labels; label cleaning; reshuffled holdout (N3); subsample CV arms (c)/(d) (R1-1) | — | — | — |

## 3. Common protocol

**Regime (every counted cell: screens, system checks, combined check, confirmation):**
- Cells run serially, one at a time.
- CPU pinning as in `final_eval`: GPU systems on CPUs 0-1, CPU systems on CPUs 2-3, siblings 4-7 idle.
- 2 CPUs per run; thread variables include `NUMBA_NUM_THREADS`.
- Gates at every cell start:
  - MemAvailable ≥ 9 GiB;
  - disk ≥ 15 GB (≥ 25 GB before an XL-size cell);
  - GPU free, defined as total − used ≥ 95%;
  - tuned "balanced", no_turbo = 0, AC online;
  - spawner RSS < 300 MB.
- A cell is invalid, and re-run once, if:
  - it swapped out more than 65,536 pages;
  - peak RSS was not below its starting MemAvailable;
  - the power state changed between start and end.
  After a second invalid attempt it is machine-limited and reported apart.
- Each cell runs in a named systemd scope, which is stopped after the cell.
- Attempts are counted as in item 19.
- This is the runner `final_eval` already uses. sys_check and dev_suite adopt the same code (prereg:381).

**Data:**
1. Count the eligible pool per bucket first.
2. Draw `vs_autogluon_v2`: S1 rules, hashed after the copy audit's removals, never loaded until the freeze.
3. Draw `gen_v3`: size buckets < 1k, 1k-10k and 10k-100k, with type quotas. Split it into seeded halves A/B (S2), with
   ≥ 10 firing tables per half. A bucket that cannot reach 20 tables uses the pooled set plus a one-sided sign test,
   p ≤ 0.10.
4. A3 needs > 30k-row tables. gen_xl is seen data and becomes dev data. A fresh large draw is made only if the pool
   count allows.
5. Spares, Amendment 5's missing-target rule and the two-tier copy audit apply, and the reviewer clears each manifest
   before any run.

**Contamination:**
- Final-evaluation tasks never enter a check.
- Their loss reviews only re-rank candidates (S3). Their case studies are tagged "contaminated source".

**Pass rules (v1, unchanged):**
- **Screen:** per table, wins > losses and median > 0.
- **System check:** new version vs prior version, same seeds, 300 s. Pass needs:
  - wins ≥ ⌈0.6n⌉;
  - median > 0;
  - no table worse than −2% (−3% for log loss on small tables);
  - failures and over-budget runs count as losses;
  - per-table absolute differences and a near-zero-loss flag are reported.
- S2: the candidate passes on both halves.
- S4: P1 and P2 are also checked at 1,800 s on the large bucket. A fix is adopted only if it passes where it is meant
  to fire and does not fail at the other level.
- Time rule (§0) for every candidate.
- Lost-task re-checks never decide adoption.

**Other rules:**
- **Baseline reuse.** Prior-version cells are reused across candidates only if the frozen version, seeds and regime
  are identical. Each adoption creates a new prior version, so its baseline is re-run.
- **Re-tests.** A rejected mechanism comes back only as a declared new mechanism. Closed so far: T12 (c)/(d), T9's
  generator, CPU TabICL OOF for log loss, bagged selection, T11 at system level.
- **Stop rule.** A lever that fails two pre-registered mechanisms is parked with a case study.
- **Engine.** A candidate is implemented in `backend/vixana_engine/` only after consolidation P3 passes. Before that,
  it is a flag in the research wrapper (`run_vixana_core_v5_8` pattern), and frozen sources stay untouched.

## 4. Phases

**Unit costs.** These are estimates in the serial regime; each phase re-measures them:
- a 300 s cell takes about 6 min wall;
- a 1,800 s cell takes about 32 min;
- a 60-table gen_v3 pass at 300 s takes about 6 h per system;
- a 20-table large-bucket pass at 1,800 s takes about 11 h per system.

### Phase 0: writing only (now, while `vixana-final` runs)

| Field | Content |
|---|---|
| Goal | Make every later test pre-registered, without touching the running evaluation. |
| Work | Register this plan. Write specs: P1's time model and keep-rule, P3a's margin, the A2 feature spec (declarative), the A3 projection. Engine consolidation code under `engine_P1_contract.md`, written only in the separate copy `/home/shady/vixana-engine-work/repo` (read-only except `backend/vixana_engine/`), by an in-process helper agent. R0 manifest schema (code only). Read Mitra-v2's LICENSE page (no weight download). Loss case-study template. |
| Test | **Owner decision (2026-11-05 ~21:10): no Codex and no test runs while the evaluation runs.** Only `py_compile` / `ast` checks. The hash manifest (`manifest.py snap` + `diff p1_before`, 797 files) must show no change in the evaluation's worktree. Consolidation P1's closed test list (12/12), the R0 synthetic round trip and Codex review all move to Phase 1. |
| Adopt / stop | Per the P1 contract (§7). Any frozen-file hash change stops the work, and the owner and reviewer are told. |
| Compute | Light tests only. Log their start and end times, so any counted cell that overlaps can be identified. |
| Not allowed | Draws, downloads, copy audits, timing receipts, real tables, GPU, edits to `final_eval.py`, reading final-evaluation scores for design. |

### Phase 1: after the final evaluation ends

| Field | Content |
|---|---|
| Goal | Re-base, prove the engine, draw the sets. |
| Work | (1) Final-evaluation analysis and loss review, which re-ranks candidates (S3). (2) Consolidation P0 live-code trace and **P3 equivalence gate** on dev tables, serial. (3) R0: bitwise save → load → predict identity on dev tables. (4) Pool count, then the `vs_autogluon_v2` draw and audit, then the `gen_v3` draw, audit and halves. (5) Timing receipts for the time model: dev and gen_v3 tables, frozen arms, scores unused. |
| Test | P3: exact prediction equality, with 1e-12 tolerance only where float order differs, stated per table. |
| Adopt / stop | If P3 fails, stop and derive the cause. Candidates stay in the research wrapper until it passes. |
| Compute | P0 and P3 about 4-6 h; draws and audits about 2-4 h (network and disk); timing receipts about 6 h. **About 1-1.5 days.** |
| Dependencies | The final evaluation has ended and its analysis has been sent to the reviewer. Disk is above 25 GB after the XL cleanup. |

### Phase 2: P1 budget filling, then P3a

| Field | Content |
|---|---|
| Goal | Use the budget on small and medium tables. Never exceed the time rule on large ones. |
| Work | P1 as in v1, with the time model from Phase 1. P3a after at least 2 folds, with its margin registered before the screen. |
| Pre-registered test | P1: screen on dev, then the system check on gen_v3 halves A and B at 300 s, plus 1,800 s on the large bucket (S4). P3a: large bucket at 300 s. |
| Adopt / stop | v1 rules plus the time rule. If small and medium pass but large fails, adopt P1 with a row cap registered beforehand; that cap is not tuned afterwards. |
| Compute | P1: baseline 6 h + candidate 6 h + 1,800 s on the large bucket 22 h + dev 3 h ≈ **37 h**. P3a ≈ 3 h (baseline reused). Re-baseline after an adoption ≈ 6 h. |
| Dependencies | Phase 1. |

### Phase 3: GPU line, P2 then A1

| Field | Content |
|---|---|
| Goal | Put the idle GPU to work, and use a stronger Kumo. |
| Work | P2 as in v1: memory, determinism and lane-on vs lane-off CPU time. A1: Kumo-Medium at the 4 GB tier under the lane guard, with the context halved on OOM, fp32 vs fp16 checked on dev, and Small kept as the fallback. |
| Pre-registered test | P2: v1 gate (never worse than the CPU core; GPU OOM counts as a loss) on gen_v3 halves at 300 s and 1,800 s. A1: VRAM and wall smoke on 6 dev tables, including one wide and one many-class table (scores unused); then a system check against the G line on gen_v3 halves. |
| Adopt / stop | v1 rules. Zero GPU OOM failures and no lane-guard timeouts. A1 stops if Medium needs a context below 4k rows to finish within the lane share. |
| Compute | P2 ≈ 37 h. A1 ≈ 7 h. Re-baseline ≈ 6 h. |
| Dependencies | Phase 2's adopted version is the prior version. |

### Phase 4: small tables, P4 and the queued items

| Field | Content |
|---|---|
| Goal | Fix selection overfit and network variance below 1,000 to 5,000 rows. |
| Work | P4: the cross-fitted selector (< 1k rows; the 1k-5k bucket is reported apart). The network fix at the root, with variants registered and AutoGluon's FastAI-style network as a reference arm. Lane TabICLv2 below 1,000 rows. |
| Pre-registered test | System checks on the gen_v3 small bucket, both halves. The network fix also runs on the ≤ 5k-row tables. |
| Adopt / stop | v1 rules (−3% floor for log loss on small tables). |
| Compute | ≈ 12-16 h for all three. |
| Dependencies | P1, because P4 needs the averaged OOF predictions. |

### Phase 5: A2 Prep members, then A3 large-table CV

| Field | Content |
|---|---|
| Goal | Close the generated-feature gap, and test whether full CV pays off above 30k rows in the serial regime. |
| Work | A2: a clean, declarative reimplementation (no AutoGluon runtime import). Generators are fitted inside each fold, and Prep LightGBM and XGBoost are added as extra members (arithmetic and GroupBy only for CatBoost). A row floor is registered first. The T9 receipts are read first, and the A2 spec states how A2 differs. A research **reference arm** with AutoGluon 1.6.3's own generators measures the ceiling and is never adopted. A3: arm (b) plus the self-choosing projection. |
| Pre-registered test | A2: model-alone screen on dev + gen_v3, then a system check where it fires, both halves, reported per trait. A3: the forced arm vs the holdout on gen_xl (now dev data) plus a fresh large set, at 1,800 s, with pre_xl's T12 rule (≥ 5/7, median > 0, none below −2%) and its memory rules. |
| Adopt / stop | v1 rules. A2 stops if GES gives Prep members zero weight on more than 80% of firing tables (the T11 pattern). A3 stops after this mechanism; it is the second large-table mechanism. |
| Compute | A2 ≈ 10 h. A3 ≈ 7-10 tables × 2 arms × 32 min ≈ 8-11 h. |
| Dependencies | P1 and P3a (time model, budget). |

### Phase 6: research-only arms, with optional A5

| Field | Content |
|---|---|
| Goal | Test the weaker levers without risking the core. |
| Work | A4 Mitra-v2 zero-shot (after the licence read; weights are downloaded only after the final evaluation). A6 foundation-model settings. T10 on a larger unit/list set. Target transform. PSEO. A5 portfolio re-learning, if the owner approves the compute or a rental. |
| Pre-registered test | Each arm alone, as a system check on gen_v3 halves. A5: leave-one-dataset-out on dev, then a system check. |
| Adopt / stop | v1 rules. An arm that improves validation but not the fresh halves is closed. A5 stops if its leave-one-dataset-out gain is below +0.3% median. |
| Compute | About 7 h per arm. A5 is about 5-7 days serial on this machine (it cannot overlap the gate), so it is optional (Q6). |
| Dependencies | Phases 2-5. |

### Phase 7: combined check, freeze and sealed confirmation

| Field | Content |
|---|---|
| Goal | The claim. |
| Work | (1) Combined check of every adopted fix against the frozen final-evaluation versions, using pre_xl's drop order on failure. (2) Freeze, with source sha256 and freeze files built by `write_options`. (3) Register the claim wording, then run `vs_autogluon_v2` once: G line, CPU line, AutoGluon best_quality (raw strings) and extreme_quality (raw strings), optionally best_quality_v150 (Q2). The rules of vs_autogluon_v1 apply, including Amendments 4-7 and items 8-19. |
| Test | Every stage gate and the overall Wilcoxon (non-limited pairs, n reported). `extreme` claims need ≥ 8 completed tasks. Paired bootstrap for both wins and losses. Per-system counts of machine-limited cells. |
| Adopt / stop | One shot. Every loss gets a case study for the next cycle, never for this claim. |
| Compute | Combined check ≈ 12-24 h. Confirmation at vs_autogluon_v1's strata (70 tasks): ≈ 760 cells ≈ **90-95 h**; best_quality_v150 adds ≈ 25%. A 30-task set takes about 1.5 days (Q1). |
| Dependencies | Phases 2-6 adopted or parked. |

**Cycle total (serial, estimate):** about 13-15 days of machine time with the 70-task confirmation, excluding
implementation time and A5. The final evaluation itself still has roughly 1.5-2 days to run: 69 of 312 cells were
done by 20:49, and the 60 XL cells take about 30+ h.

## 5. What waits for the final evaluation

- Every draw, download (OpenML tables, Mitra-v2 weights), copy audit and timing receipt.
- Every benchmark, screen or system-check cell.
- Consolidation P0 (trace) and P3 (equivalence on real dev tables).
- R0's dev-table identity proof.
- Every Rust build or test (R1+).
- Any change to `sys_check` or `dev_suite` that `final_eval` imports.

**Allowed now:** this plan, specs, consolidation code written in the separate copy with `py_compile` / `ast` checks
only (no pytest, no Codex), the R0 schema as code, reading licence pages, and loss-review templates. Any engine unit
that does run uses CPUQuota=50%, MemoryMax=1500M, MemorySwapMax=0, Nice=19, CPUAffinity=7 and
CUDA_VISIBLE_DEVICES="", and its CPU is logged by `vixana-activity-sampler` for the registered overlap sensitivity
analysis (`engine_work_overlap_sensitivity.md`, sha f4c59351…).

## 6. Rust migration

The Rust migration adds no accuracy. It shares the one serial machine, so its builds and equivalence runs go in
windows with no counted cell, or on another machine (N13).

| Phase | Scope | Equivalence gate | When |
|---|---|---|---|
| R0 | A `VixanaPredictor` manifest: preprocessing spec, native model files (LightGBM text, XGBoost JSON/UBJ, CatBoost `.cbm`), ensemble weights, temperature, thresholds, plus a **declarative generated-feature spec** (A2) so Rust can apply it. Golden prediction files per dev task | Python save → load → predict is bitwise identical (sha256 of the prediction arrays) | Schema and synthetic test now (consolidation P2); dev-table proof in Phase 1 |
| R1 | Tauri 2 shell replacing Electron; React UI kept; the engine as a sidecar (python-build-standalone + uv, onedir) | Byte-identical golden predictions. Killing the app mid-training leaves zero orphans and frees the GPU (process-group or scope kill). UI checked on Fedora WebKitGTK | After consolidation P3 |
| R2 | Rust Polars ingestion and profiling, handing Arrow to the engine | Engine input bundle sha256 identical to the pandas path on every dev and gen table, or each differing column documented and canonicalized (null vs NaN, categoricals, datetimes, numeric text) | After this cycle's freeze |
| R3 | Rust inference for GBMs from native formats; ensemble and calibration in Rust from the manifest; ONNX only for networks that export | GBMs: bitwise target, at most 1e-7 absolute probability, 100% label agreement, metric identical to 6 significant figures; never through ONNX. ONNX networks: fp32, at most 1e-5 | After R2 |
| R4 (optional) | Rust training for LightGBM and XGBoost only | Same library version, seed and threads. Identical model dumps or ≤ 1e-6 per row. A full dev system run changes no win or loss | Owner decision (Q7) |
| R5 | Pure Rust | — | Not plannable. There is no CatBoost training in Rust, and the foundation models ship no exportable graphs |

**Constraints:**
- Pin exact versions of Polars, `ort` (still release-candidate), `xgb` and the GBM bindings.
- Vendor the single-maintainer crates.
- No Rust work may add an AutoGluon runtime dependency to the engine.

## 7. Open questions for the owner

| # | Question | Default if unanswered |
|---|---|---|
| Q1 | Size of the sealed set `vs_autogluon_v2`. Same strata as v1 (70 tasks, about 4 days serial) or smaller (about 30 tasks, about 1.5 days, less power)? | Same strata as v1, if the pool count allows. |
| Q2 | Add AutoGluon best_quality_v150 (with GBM_PREP) as a reported opponent? It costs about 25% more confirmation time | Report it as a secondary opponent. |
| Q3 | May screens (never system checks or confirmation) run two lanes on disjoint physical cores (CPUs 0-1 and 2-3) with per-lane memory caps, after a timing calibration against serial? | No. Everything stays serial. |
| Q4 | Prep features: clean reimplementation (portable, novel) or AutoGluon's generators as a runtime dependency? | Clean reimplementation; AutoGluon only as a research reference arm. |
| Q5 | Rent a GPU for Mitra-v2 fine-tuning, Kumo-Large or portfolio building? | No rental; zero-shot only. |
| Q6 | Spend 5-7 serial days on A5 (portfolio re-learning)? | No. Revisit after Phase 5. |
| Q7 | Rust scope: up to R1, R3 or R4? The owner has said the app should be built on Rust | R1-R3: the app (shell, data layer, prediction) in Rust, with training in a Python sidecar. R1 after consolidation P3; R2-R3 after this cycle's freeze. R4 (LightGBM/XGBoost training in Rust) only if the owner asks. |
| Q8 | Wording for "large margin" | Median ≥ +5% and ≥ 80% wins on completed tasks (not expected; §1). |
| Q9 | How to report AutoGluon `extreme` failures | Apart from method claims; only serial-regime cells count for any hardware-fit claim. |
| Q10 | LLM feature engineering | Not studied (owner's LLM gate). |
| Q11 | Should the app always spend the full budget? | Full budget in benchmarks; a "quick" preset in the app. |
| Q12 | Resolved at 21:1x: separate copy, hash manifest, activity sampler, engine-unit limits, and the owner's "no Codex, no tests during the evaluation" are in place. Record them in `engine_P1_contract.md` | Done once recorded. |
| Q13 | The owner asked for a "very large" margin. The evidence does not support one at 300 s, 2 CPUs and 4 GB (§1). The levers that could widen it need owner decisions: rent a ≥ 24 GB GPU for Kumo-Large and Mitra-v2 fine-tuning (AutoGluon `extreme` must then get the same hardware), or longer budgets. Which, if any? | Neither. The paper's claim stays "better than AutoGluon on consumer hardware", stated with measured margins. |

## 8. Reviewer round 3 (coordinating reviewer, 2026-11-05 evening)

1. Round-2 findings N2, N4 and N5 were spot-checked against the repository and the installed AutoGluon 1.6.3; they hold. `stack`, `deep_bag`, `repeat_cv`, `small_data_cv_repeats`, Caruana and member temperature exist in `research_core_v5_7.py` (whether each is on in the frozen V5.7.1 and G-final configs must be stated per lever in each spec, from the freeze files). Kumo Medium/Large smoke receipts are in `GPU_SMOKE_V1.md`. Mitra (v1) is in `zeroshot_portfolio_gpu_2025_12_18.py` and `zeroshot_portfolio_2025.py`.
2. Phase 0 and §5 are corrected for the owner's later decision: no test runs and no Codex during the evaluation.
3. Q7's default follows the owner's stated wish to build the app on Rust.
4. Q13 is added: the owner's "very large margin" goal is answered plainly. It is not expected on this hardware and budget, and only owner decisions (rental, budgets) could change that.
5. Contamination: the owner has seen interim final-evaluation results. They may inform S3's re-ranking only after the evaluation ends and is analysed, and never decide adoption.
