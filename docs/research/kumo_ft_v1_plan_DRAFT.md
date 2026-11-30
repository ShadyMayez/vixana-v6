# kumo_ft_v1: fine-tune Kumo-Tabular small on real tables (plan DRAFT, revision 2)

**DRAFT, not registered.** Revision 2, written 2026-11-17 after the reviewer's ten objections; §11 maps each one to
where it is fixed. RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED.

**Nothing has trained, and v2's tables are untouched.**

## 0. Why, and the role of each table set

**Owner, 2026-11-17:** *"Kumo fine-tune first"*, before E1. Earlier tables may be used for training.

**The table rule:** a table may not be both in the training and in the test of the same model.

**The roles of the table sets** (reviewer ruling, objection 1):

| Set | Role |
|---|---|
| Training pool | Cached OpenML tables, after the licence filter (§2) and the copy guard (§3). |
| Validation tables | Held out from the pool. Used for early stopping and for **gate A** (§5). |
| v2's 30 tables | **Gate B only**: a second use of a spent set. One candidate, a rule registered before training, read once. **A failed gate B means any retry must go to the fresh set; v2 is never used to choose a second variant.** |
| The fresh non-OpenML set (`fresh_source_v1`) | **The claim set.** The fine-tuned model's claim in the paper rests on it. It is required for the claim, not an optional confirmation. |

**What the paper says:**
- The headline "G-final beats AutoGluon" stays v2's registered result for the frozen G-final.
- The fine-tuned version is reported on v2 as *"second use of a spent set, pre-specified rule, no training decision
  used it"*.
- Its claim is made on the fresh set.

## 0.1 Owner answers (2026-11-17)

- **Q1: (b).** Research pool first. The weights are research-only under the §2 conditions. The shippable retrain
  (Q1b undecided) is tested on the fresh set only.
- **Q2: yes.** The fine-tuned model's claim rests on fresh_source_v1; v2 is gate B only.
- **Q3: leave OpenML benchmark sets out** of the fine-tuned model's tests. The full pool stays. The frozen engines
  may still be reported on TabArena and AMLB.

## 0.2 The pool as built (draft manifest, not frozen)

Built by `tools/research/kumo_ft_pool.py build` into `docs/research/kumo_ft_v1_pool.json`; draft sha256 `ec20b16a…`.

**Candidates:** 485 cached datasets with a parquet file, after removing v2's 30. Of these, 156 were dropped:

| Reason | Tables |
|---|---|
| Licence not on the allow-list (NC, ND, missing, unlisted) | 92 |
| Duplicate family or shape | 25 |
| Smallest class under 20 rows | 16 |
| Synthetic generator | 6 |
| Over 500 features, or over 20M cells | 16 |
| **Copy guard** (43079 Code_Smells_Data_Class shares 74 named columns with v2 test 43078) | **1** |

**Pool: 329 tables.**

| By part | train 260 | validation-select 49 (**17 with 8k rows or more**; at least 8 needed) | gate-A holdout 20 (8 binary / 6 multiclass / 6 regression) |
|---|---|---|---|

| By licence | public_default 237 | cc_by 47 | cc0_pd 38 | cc_by_sa 4 | dbcl 2 | odbl_sa 1 |
|---|---|---|---|---|---|---|

- **By task:** 216 classification, 113 regression.
- **Shippable without share-alike:** 87 of the pooled tables. Rules and dedup removed some of the 98.

**Row-hash guard check.** A renamed, shuffled 40% subsample of v2 test 203 is flagged (76 sampled rows); an unrelated
pool table is not.

**Limit:** the guard compares 2,000-row samples. A copy of a very large table that keeps less than a few percent of
its rows can pass. The name, column and shape checks cover those cases.

## 1. Feasibility (measured 2026-11-17, random data, no benchmark)

**Probe:** `tools/research/kumo_probe.py`. Kumo small has 27.5M float32 parameters. It ran on the GTX 1650 with full
fine-tuning, AdamW and fp16 autocast (the 1650 has no bf16).

| Rows (75% context, 25% query) × columns | Time per step | Peak GPU memory |
|---|---|---|
| 256 × 10 | 0.41 s | 0.63 GiB |
| 512 × 10 | 0.52 s | 0.83 GiB |
| 1,024 × 10 | 1.04 s | 1.26 GiB |
| 1,024 × 30 | 1.63 s | 2.30 GiB |
| 2,048 × 20 | 2.79 s | 3.07 GiB |

**Gradients** flow through the whole network, including the Triton RMSNorm kernel and SDPA attention.

**Licences:**
- the weights are OpenMDW-1.1 (modification and redistribution allowed, keeping the agreement and NVIDIA's notices);
- the `sdm` code is Apache-2.0;
- the training data has its own licences (§2).

**Where it plugs in:** on 4 GB, G-final's lane uses `kumo:small` with 8,000 context rows, and the new weights replace
that checkpoint.

## 2. Training pool and its licences (objection 2)

The cached OpenML datasets with data files, excluding v2's 30 test tables, number **528**. Their licence field (from
`description.xml`, counted 2026-11-17):

| Licence field | Tables |
|---|---|
| CC BY (4.0, unversioned, "CC-BY"), CC0 in any spelling, Public Domain, DbCL | 103 by the exact allow-list below (2 CC BY-ND excluded) |
| "Public" / "public" / "Publicly available" (OpenML's default; it does not name a licence) | 290 |
| Missing, or no description | 78 |
| CC BY-NC, Kaggle-only, "See source", "Unknown", "NA", company names | about 25 |

**Two options** (owner question Q1, §10):
- **(a) Shippable weights:** train only on the allow-listed tables, **103** (exact list below). The pool shrinks by 80%.
- **(b) Research-only weights:** add the "Public" tables, about 380. The fine-tuned weights are then **research-only**
  and never ship in the app; a later shippable version would retrain on (a).

Either way, NC, unknown and missing licences are excluded. The 78 missing or blank are excluded from both pools.

**Conditions, if option (b) is chosen** (reviewer, 2026-11-17):

1. **Labelling.** The research weights are labelled **research-only** in the freeze record, the paper and the README.
   The paper may report their result but never describes them as a shipped Vixana component.
2. **The shippable retrain is a second candidate,** so v2's gate B is **not** used for it. **The shippable model is
   tested only on the fresh set.** This is decided now, so nobody reopens v2.
3. **Upgrading "Public" tables, one by one, before the pool is frozen.** Where a table's OpenML description cites a
   source with a stated licence (for example UCI's CC BY 4.0), that licence is read from the source's page and
   recorded with the URL and date. Only what can be verified moves to the shippable pool; the rest stays
   research-only. This may make the shippable pool larger than 103.
4. **If gate A fails with the research pool, stop.** The smaller shippable pool will not do better.

**Then:**
- the v1/v2 size, target and task rules;
- deduplication of OpenML versions and name families, keeping one per family;
- removal of synthetic BNG/friedman-style variants.

**Split, by name family, seeded, into three parts** (reviewer point 1). Near-duplicates never straddle two parts.

| Part | Share | Used for |
|---|---|---|
| Train | about 70% | gradient steps |
| Validation-select | about 15% | early stopping and choosing the checkpoint; never trained on |
| Gate-A holdout | about 20 tables | gate A only; never trained on, never used to select |

**Table sizes** (counted 2026-11-17, before the size rules and dedup):

| Pool | Below 4k rows | 4k–8k rows | 8k rows or more | Unknown |
|---|---|---|---|---|
| Research pool (b), clear licences plus "Public" | 208 | 54 | **143** | 16 |
| Clear licences only (a), before the ND correction | 47 | 14 | **44** | 2 |

**Licence classes: an exact allow-list, not a pattern** (reviewer, fourth review). A loose pattern matched
"CC BY-ND", so the pool now uses a full-string match of each raw licence string against this table. Raw strings
measured 2026-11-17 in the pool (tables with a parquet file, v2 excluded):

| Class | Raw strings (tables) |
|---|---|
| CC0 / public domain | 'CC0' (14), 'CC0: Public Domain' (12), 'Public Domain' (6), 'CC 0: Public Domain' (2), 'Kaggle, CC0: Public Domain' (2), 'Public Domain (CC0)' (1), 'Kaggle CC0: Public Domain' (1), 'CC0 1.0' (1); **39 in all** |
| CC BY | 'CC BY 4.0' (44), 'CC-BY' (7), 'CC BY' (3), 'Attribution (CC BY)' (1), 'Kaggle Attribution 4.0 International (CC BY 4.0)' (1), 'Kaggle, Attribution 4.0 International (CC BY 4.0)' (1); **57** |
| CC BY-SA (share-alike, allowed as in fresh_source_v1 §3) | 'CC BY-SA' (1), 'CC-BY-SA-4.0' (1), 'CC-BY-SA' (1), 'CC BY-SA 4.0' (1); **4** |
| DbCL / ODbL | 'Database Contents License (DbCL) v1.0' (2), 'Open Database License (ODbL) + Database Content License(DbCL)' (1); **3** |
| **Excluded: no-derivatives** | 'Attribution-NoDerivatives 4.0 International (CC BY-ND 4.0)' (1), 'Attribution NoDerivatives 4.0 International (CC BY-ND 4.0)' (1) |

- **Shippable pool (a): 103 tables.** The earlier figures were wrong: the hand count of 92 missed spellings, and the
  regex count of 107 let in ND tables.
- **NC and ND are excluded.**
- **Share-alike: an open legal question, decided by the owner (Q1b).** In fresh_source_v1 only manifests and scripts
  ship, so share-alike is harmless there. **Here the trained weights ship.** Whether model weights are an "adaptation"
  of CC BY-SA or ODbL data is legally unsettled, and those licences could require the weights to carry the same
  terms. The 5 share-alike tables (4 CC BY-SA, plus the 1 'ODbL + DbCL' table) are therefore:
  - **(i) excluded from the shippable pool and kept research-only: 98 tables remain** (the reviewer's
    recommendation); or
  - **(ii) kept in the shippable pool: 103 tables,** accepting that risk.
  - DbCL alone has no share-alike term, so its 2 tables stay shippable either way.
- **Any raw string not in this table** is unclassified and excluded until it is added by an amendment before the
  freeze.
- **The pool manifest stores, for every table,** the raw licence string next to its class.

The split draws validation-select **stratified so that at least 8 of its tables have 8k rows or more** (reviewer
point 3).
- With (b), about 20 such tables are expected.
- With (a), it is tight: 44 tables in all.
- If fewer than 8 are available, the 8k stop rule is under-powered. The claim then narrows to contexts of 4k or fewer,
  and the plan says so.

The pool manifest (ids, versions, licences, file sha256 values) is frozen and its sha recorded before training
(objection 10).

## 3. Copy guard (objection 6)

These run between every pool table and every test table: v2's 30 tables, and the fresh_source tables once drawn.

- **Name family, shape and named columns:** `gen_suite.audit`.
- **Row hashes** (reviewer point 5).
  - Each numeric row is rounded to 6 significant digits and hashed, over a seeded sample of 2,000 rows per table (all
    rows if fewer).
  - A pair is flagged only when **both tables have at least 3 numeric columns** (tables with fewer collide by
    chance) **and** the overlap is **at least 20 sampled rows or at least 0.5%**.
  - Per-pair counts are recorded.
- **What a flag does:** a flagged pool table is removed from training. If the flag is found after training, that
  test table's result is reported separately and the guard is fixed.

The fresh set's own audit already excludes OpenML copies by name and shape. The row-hash check adds content-level
cover.

## 4. Training method (objections 7 and 9)

**Episodes.** Each step:
1. picks a training table;
2. samples a **random context length from 256 to 2,048 rows** (log-uniform) plus a query of 25% of that, stratified
   for classification;
3. feeds it through Kumo's own `sdm` recipe on Vixana's prepared table, exactly as at inference.

**Wide tables** (reviewer point 4):
- columns are capped at 300, as at inference;
- context plus query rows are then reduced so that **rows × columns ≤ 40,960** (the measured 2,048 × 20 point, 3.07
  GiB);
- the drawn context length is the lower of the random draw and that cap.

So a 300-column table trains with about 136 rows per step instead of running out of memory. These are exactly the
wide tables where the lane hurt in B1b. Their validation results are reported separately.

**If memory blocks longer contexts:**
- gradient checkpointing;
- fp16 autocast;
- freezing the lower row-embedding layers.

**Losses:**
- **Classification:** cross-entropy on the query rows, with ECOC above 10 classes as at inference.
- **Regression:** pinball loss over the 999 quantiles, plus **extra weight on q500**. v2's regression metric is MAE,
  and inference uses the median.
- Targets are normalised per table.

**Keeping the original's knowledge:**
- learning rate 1e-5, with warm-up and cosine decay;
- L2-SP weight decay toward the original weights;
- gradient clipping.

**Heads:** the classifier and regressor checkpoints are trained separately.

**Step budget:** about 15–25k steps per head, about one night each.

**Validation**, every 1,000 steps, on the validation tables. Inference only, at **1k, 4k and 8k context rows**, per task
type:
- log loss (classification);
- MAE at the median (regression).

The kept checkpoint is the best by the **8k-context** validation score, with no task type worse than the original by
more than the floor.

**Output shift.** After training, a check on validation tables confirms that G-final's stacking and temperature still
behave with the changed member outputs: calibration (ECE) and ensemble weights are compared with the original's.

**Timing (objection 8).** Training never runs beside counted benchmark cells: not beside budget_fill_v1, not beside
gate runs. It runs in a `systemd-run --user` unit when no counted cell runs, and is stopped while one runs.

**Freeze record (objection 10)**, written before any gate:
- the pool manifest sha;
- seeds and step counts;
- the validation curves;
- the checkpoint sha256 values;
- the training script.

## 5. Gates

### First: the noise floor (reviewer point 2)

The keep rule's floors must exist before gate A:
- the original G-final is rerun on 5 validation-select tables, twice each, at 300 s;
- that takes about 2 hours;
- the per-metric floors are registered before gate A runs.

### Gate A: end to end on the gate-A holdout (objection 3), before v2 is touched

| Item | Setting |
|---|---|
| Arms | G-final (original small) against G-final (fine-tuned small) |
| Tables | the about 20 **gate-A holdout** tables (never used for training or selection), fold 0, 300 s, paired and interleaved |
| Cost | about 40 cells, a few hours on the GPU lane |
| Rule | §6, on validation tables |

If gate A fails: stop. v2 stays untouched, and the result is reported as negative.

### Gate B: v2 second use (objections 1 and 4), registered before training

| Item | Setting |
|---|---|
| Arms | the original and the fine-tuned G-final, **both rerun**, paired and interleaved on each table |
| Tables | v2's 30 tables, folds as in v2, 300 s |
| Comparison | stored v2 results are not the comparison, because machine state and week differ |
| Cost | about 2 × 90 runs, about 2 × 9 h on the GPU lane |
| Reading | once |

**Noise floor:** the floors measured before gate A (above) apply.

**Scored tables:** gate B scores **29 of the 30 tables**. Table 46026 is machine-limited for G-final, as in v2.

**Stored results** are reported side by side, descriptively only.

### Claim: the fresh set

The same two arms, on fresh_source_v1, with its own registration.

## 6. Keep rule (objection 5): the same for gate A, gate B and the claim

Gain is per task, relative, fine-tuned against original; positive means better. Gains inside the noise floor count
as ties.

**Keep:**
- **non-tied median ≥ +0.5%** (a minimum effect, so noise is not approved);
- wins ≥ 2 × losses (non-tied);
- no task below −1% beyond the floor (−3% under 1k rows);
- 0 failures;
- the time rule (max ≤ 1.2 × budget, median ≤ 1.05 × budget).

A one-sided Wilcoxon test is reported descriptively.

**Honest expectation.** The whole GPU lane moved G-final over the CPU engine by **+0.49% median** overall. A better
Kumo can add only part of that, mostly on the tables where the lane carries weight. **Passing a +0.5% minimum effect is
uncertain.** It is better odds than E1, not a likely pass.

## 7. Stop rules

- **Validation:** the 8k-context validation score is not better than the original's by the end of the step budget,
  or the gain exists only at contexts of 2k or fewer. Stop and report.
- **Gate A fails.** Stop; v2 stays untouched.
- **Contact with the test sets.** Any contact with v2 or fresh test tables before their gate voids that gate.
- **One candidate only.** No second variant is selected using v2.

## 8. Cost and order

| Step | Time |
|---|---|
| Pool, licence filter, copy guard, manifest | about half a day of agent work |
| Training code and smoke run | about 1 day |
| Training | 1–2 nights per head, GPU, no counted cells running |
| Gate A | a few hours |
| Noise floor | about 2 hours |
| Gate B | about 18 hours |
| Claim run on the fresh set | after fresh_source_v1 is sealed |

**Order:**
1. budget_fill_v1 (CPU lanes, waiting for memory);
2. kumo_ft_v1: pool, code, registration (including gate B's rule), review, owner approval, training, gate A, gate B;
3. fresh_source_v1 (build alongside, no runs), then the claim run;
4. E1, later.

## 9. Risks

- **The context shift** (training on short contexts, inference at 8k) is checked by validation at 8k, as a stop rule.
- **Forgetting** on rare table types: validation is per task type, and the floors apply.
- **Licence choice:** option (a) may be too small to help; option (b) gives research-only weights.
- **Odds:** the minimum effect may not be reached (§6).

## 10. Questions for the owner

- **Q1. Training data licence.**
  - (a) Allow-listed tables, shippable weights. **Q1b:** without the share-alike tables (98, recommended) or with
    them (103, legal risk).
  - (b) About 380 including OpenML's "Public" label, research-only weights.
  - [The reviewer has no objection to (b) under the §2 conditions and recommends (b) for gates A and B, then the
    shippable retrain tested on the fresh set only. My suggestion is the same. **The owner decides.**]
- **Q2.** Accept that the fine-tuned model's paper claim waits for the fresh set, with v2 used only as gate B?
- **Q3. Future OpenML test sets** (reviewer point 6).
  - The pool is every cached OpenML table. After training, the only valid test sets for the fine-tuned model are v2
    (gate B only) and non-OpenML sets (fresh_source_v1).
  - If the Q2 paper also wants OpenML benchmark tasks (TabArena or AMLB), **those tables must be removed from the pool
    before training**. That is decided now, not later.
  - [My suggestion: no OpenML benchmark tasks for the fine-tuned model's claim; the fresh set carries it. The frozen
    engines can still be reported on TabArena/AMLB, since they never trained on the pool.]

**Model-file audit (minor point).** Once frozen, the fine-tuned checkpoints' sha256 values are added to the model-file
audit next to the original Kumo checkpoints.

## 11. Reviewer objections (2026-11-17) and where each is fixed

| # | Objection | Where |
|---|---|---|
| 1 | v2 is a second-use gate only; one candidate, rule registered before training; fresh set = claim set | §0, §5, §7 |
| 2 | Licences of the training data | §2, §10 Q1 |
| 3 | End-to-end gate A on validation tables before v2 | §5 |
| 4 | No reliance on stored results; noise floor; paired, interleaved rerun of the original | §5, §6 |
| 5 | Non-tied median ≥ +0.5% minimum effect; honest expectation (+0.49% lane effect) | §6 |
| 6 | Row-hash copy guard; dedup by family; family-level split | §2, §3 |
| 7 | Random context lengths 256–2,048; validation at 4k and 8k; 8k gain as a stop rule | §4, §7 |
| 8 | No training beside counted cells | §4 |
| 9 | Extra weight on the median for MAE; check that the ensemble and calibration still behave | §4 |
| 10 | Pool manifest, seeds, curves, checkpoint hash, script, freeze record before any gate | §2, §4 |

**Third review (2026-11-17).** The reviewer accepted points 1–10 and raised six more, all now in the plan:

| # | Point | Where |
|---|---|---|
| 1 | Gate A on a holdout separate from the tables that select the checkpoint | §2, §5 |
| 2 | Noise floor measured and registered before gate A | §5 |
| 3 | At least 8 validation-select tables with 8k rows or more, or the 8k rule is under-powered (counts given) | §2 |
| 4 | Wide-table training view (300 columns, rows × columns ≤ 40,960) | §4 |
| 5 | Row-hash flag only with at least 3 numeric columns and at least 20 rows or 0.5%; per-pair counts | §3 |
| 6 | Later OpenML test sets overlap the pool, so decide now (Q3); gate B scores 29 of 30 tables | §5, §10 |
| minor | Fine-tuned checkpoint sha added to the model-file audit | §10 |

**Next:** the owner answers Q1–Q3. Then the registration, with the pool manifest sha and the code identity, goes to
the reviewer. No training before the reviewer's review and the owner's approval.

## 12. Raising the odds (owner, 2026-11-17)

**Owner** (relayed by the reviewer session): *"start kumo_ft_v1 now, and add whatever raises the chance that the
fine-tuned Kumo beats G-final."* It is a bet, not a guarantee. The reviewer's research proposals, as adopted:

| # | Proposal | Adopted as |
|---|---|---|
| 1 | Real-TabPFN (arXiv 2507.03971): a curated set of larger real tables beat broad noisy corpora | **A quality filter before the freeze.** Drop tables a quick 3-fold LightGBM solves almost perfectly (balanced accuracy or R² ≥ 0.995: trivial or leaky), and tables whose target is nearly constant. **Size weighting:** episodes draw tables with probability ∝ √rows. Every drop is logged with its reason. |
| 2 | Kumo-Tabular is pretrained on synthetic tables only, so real-data adaptation can help, and forgetting is the risk | **Weight interpolation (WiSE-FT).** Blends α·fine-tuned + (1−α)·original for α ∈ {0.25, 0.5, 0.75, 1.0} are scored on validation-select at 8k context, and the best α is kept. L2-SP stays. |
| 3 | NVIDIA's official fine-tuning example (`examples/tabular/finetune.py`, sdm 0.2.1, which is installed) | **Reused** (see below). |
| 4 | TabPFN-family augmentations | Random context/query splits and sizes; random feature order; column dropout (each feature dropped with probability p ~ U(0, 0.3), at least one kept); class-label permutation (NVIDIA's `ShuffleCategories`). |
| 5 | Long-context transfer | 8k validation stays a stop rule. **Optional last phase:** contexts up to 4k on narrow tables, with gradient checkpointing, only if it fits in 4 GB (measured in the smoke run). |
| 6 | Regression is the risk | Separate heads with separate selection. Extra weight on the q500 term. Per-type validation is reported. |
| 7 | Per-table fine-tuning at test time | **Not planned.** It is not feasible inside 300 s on the 1650. |
| 8 | A model gain can vanish inside the ensemble | Model-level validation loss (per task type and context) is reported **separately** from gate A's end-to-end result. |

**What is reused from NVIDIA's example, and how we differ:**

| Item | NVIDIA's example | kumo_ft_v1 |
|---|---|---|
| Training mode | `model.train()`, then the normal call is differentiable (`requires_grad = self.training`) | same |
| Training recipe | `default_recipe()` with target = `AlignCategories` + `ShuffleCategories(shift)` / `Standardize`, output = `Identity` | same |
| Classification loss | cross-entropy via `to_class_indices` | same |
| Regression loss | pinball over 999 levels on the standardised target | same, plus extra weight on q500 |
| Optimiser | AdamW, lr 1e-5 | AdamW, lr 1e-5, with warm-up, cosine decay, clipping and L2-SP |
| Data | one table, fixed 256 context / 128 query | many tables, random sizes, augmentations, size-weighted sampling, mixed-precision fp16 |
| Checkpoint choice | by validation metric | by 8k-context validation, then the WiSE-FT α |

**Input format (deviation, stated).** Training feeds Kumo the same table form as the G-final lane's `_kumo`:
- numeric columns as numbers;
- categorical columns flagged categorical;
- object columns with more than 200 distinct values dropped as text or ID.

It does not run Vixana's full date and text preparation per episode. Gate A measures the result end to end with the
real preparation.

**Scheduling (owner to choose).** Training must not overlap counted cells.
- **Now:** budget_fill_v1's launcher is waiting at its 10.5 GiB gate (9 GiB is free; no cell has run).
- **Option A:** budget_fill_v1 first. The owner frees memory (Docker/Coolify and AnyDesk need sudo), then training
  runs after it, about 3 h later.
- **Option B:** pause the budget_fill_v1 launcher, train first (one to two nights), then resume budget_fill_v1.
- The smoke run (minutes, not a counted cell) runs before either.

## 13. Expectations and limits (reviewer, 2026-11-17; for the owner)

- **"Our Kumo" may stay research-only.** The research weights train on 329 tables, 237 of them under OpenML's "Public"
  default, so they cannot ship. A shippable retrain would use only the about 87 clear-licence, non-share-alike
  tables. **That retrain is likely to be weaker than the research model and may not pass its own test on the fresh
  set.** If it fails, the research result cannot become a shipped Vixana model.
- **No OpenML benchmark tests (Q3).** The pool contains the cached AMLB/TabArena tables, so they cannot test the
  fine-tuned model. The paper tests it on v2 (gate B, second use) and fresh_source_v1 only. This goes in the
  limitations of the registration and the paper.
- **The gate-A holdout is size-stratified** (reviewer point 1). At least 5 of its 20 tables have 4,000 rows or more
  and at least 12 have 1,000 or more. They are drawn mechanically in the seeded order in three passes; the rule is
  recorded in the manifest (`gate_rule`). The reason: the GPU lane, and so any Kumo change, matters mainly on tables
  of 1k rows or more.
- The manifest carries per-part counts by type and by size band (`counts.by_part`) for the freeze record.
