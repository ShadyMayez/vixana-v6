# fresh_descriptive_v1: a small descriptive set from the free tables (registration)

**REGISTERED 2026-11-18.**
- Reviewer sign-off: on 1c1143d, with amendments A1–A9 (§10), the ablation ruling (§11) and the pairing ruling
  (§11a).
- Owner approval: "Yes, approve", 2026-11-18. This covers 300 s for all arms, the 60 s pass (A6), and the four
  ablations plus the control (§11, §11a).
- The file name keeps `_DRAFT` so that earlier commits stay linked. The registered text is this file at the commit
  that adds this header.
- No table has been downloaded and no cell has run.
- Downloads and the audit may start. Cells wait for the reviewer's manifest check (A7).
## 0. Why, and what it is not

- fresh_source_v1 did not meet its stop rule (reviewer ruling, 91a4ebc): M and L regression is 4–6 certain and at
  most 11, against at least 12 needed. **fresh_source_v1 is not a decision set.**
- **Owner, 2026-11-18:** "Small set plus paper". That is the reviewer's recommendation: an optional small descriptive
  set, plus the paper on the existing evidence (v2 held-out, read once).
- **This set is descriptive confirmation, not a decision set.**
  - It has no keep or ship rule.
  - It supports no claim that Vixana is better than anything.
  - No engine, default or option changes because of it.
  - The paper reports it next to v2 as "a second, smaller set of tables new to Vixana, reported descriptively".

**Already known before this draft (stated so it cannot look like tuning).** The aggregate counts of free tables were
seen when the stop rule was checked (fresh_source_v1 draft, "Kaggle stopped, and the two reviewer counts"):
- UCI never used: 52 (S 35, M 10, L 7);
- Hugging Face, close reading: about 6;
- kumo_ft pool never used: 13.

No table in this set has been scored by any system. The per-table audit result is not known yet.

## 1. Sources

1. **UCI**: the 137 eligible entries of the fresh_source_v1 catalogue. The target comes from UCI's own metadata.
2. **Hugging Face**: the eligible entries of the fresh_source_v1 catalogue, with the target read by extractor v2.
   Every accepted Hugging Face entry is checked by a human before the freeze: removal only, from the card text only,
   blind to data values and model output. The verdicts are committed before any download (as fresh_source_v1 §2.2b).
3. **Kaggle: dropped.** The yield probe accepted 0 of 321. The counted enumeration was stopped with the owner's OK.
4. **kumo_ft pool, 13 unused tables: excluded by default.**
   - Their OpenML licence is "Public", which is not on the §3 allow-list.
   - The allow-list is not extended.
   - **Q1** asks whether to add them as a separately labelled research-only block.

The catalogue (catalogue_DRAFT.json, after the human check), the reviewer's removal-only rulings and the OpenML
listing are frozen, and their sha256 values recorded in §8 before the draw.

## 2. Eligibility and audit

These are unchanged from the fresh_source_v1 draft, **except that A10 (§12) replaces the drop on OpenML overlap**:
- the §3 licence allow-list, one data file, the task and data rules of v1 and v2, one table per author or donor, no
  derived siblings, and the time-series exclusion;
- the §4 unseen and copy audit: `gpu_unseen.used()`, every `did` in `docs/research/*.json`, every
  `artifacts/research_runs/*/dev_<did>`, the local OpenML cache, and the name and shape tests against the whole
  OpenML listing;
- **any COPY or REVIEW flag drops the candidate.** A drop is never replaced by relaxing a rule.

**Task type is decided by the data, mechanically.** A numeric target with more than 20 distinct values is
regression. Otherwise it is classification if it meets the class rules (2–30 classes, at least 20 rows in the
smallest class), and ineligible if not. A "classification or regression" catalogue entry gets its type this way at
download.

## 3. Draw (no type quotas)

- **Seed 20261120.** It is new: earlier seeds were 20261104, 20261105–07, 20261110, 20261111, 20261118 and 20261119.
- One merged order: candidates sorted by (source, id) and permuted by one seeded generator.
- In that order each candidate is downloaded, checked against §2 and audited. Failures are skipped and recorded; the
  next candidate follows.
- **Caps, fixed now:**
  - **S: at most 10 tables**, so the free S pool (35 from UCI alone) cannot dominate the set;
  - **M and L: every candidate that passes.**
- There are no type quotas. The binary, multiclass and regression counts are whatever the free tables give, and are
  reported as they are.
- **No minimum size.** If a stratum ends with fewer than 8 tables, it is reported per table only, with no stratum
  summary (fresh_source_v1 §6).
- The manifest is written once and never redrawn. A defect found later is an amendment that names the table.

## 4. Folds, metrics, systems, regime

These are those of vs_autogluon_v2, so the two sets read side by side:
- **Folds:** seeded 5-fold for S, 10-fold for M and L, folds 0–2.
- **Metrics:** ROC AUC (binary, minority class positive), log loss (multiclass), MAE (regression).
- **Systems (frozen, unchanged):**
  - G-final (`vixana_g1_2@final`) on the GPU lane;
  - CPU V5.7.1 (`vixana_core_v5_7_1`);
  - AutoGluon 1.6.3 `best_quality` (CPU) and `extreme_quality` (GPU);
  - FLAML 2.8.0, H2O 3.46.0.12, LightAutoML 0.4.2 and MLJAR 1.3.2, with v2's settings.
- **Regime:** v2 §4 and its amendments:
  - 300 s, 2 CPUs, one cell at a time, the final-evaluation gates;
  - memory caps of 6 GiB (S, M) and 8 GiB (L);
  - kill records from cgroup memory.events.
- **Budgets (Q2):** 300 s for every system. A 60 s pass for G-final, V5.7.1 and AutoGluon `best_quality` only is
  optional (Q2).

**Failed cell:** it takes the other system's score worsened by 10% and counts as a failure (v2 §5). **A failed
Vixana cell is IMPUTED this way, not excluded**, in every pair. That is the reviewer's rule for registrations that
reuse the penalty.

## 5. What is reported

For each pair (Vixana line against each comparator), per stratum and overall:
- wins, losses and ties (per task, mean over 3 folds);
- the median relative difference;
- failures and machine-limited tasks, with reasons;
- wall time per system.

**Not reported:** a pass or fail, a keep or ship result, or a "beats" sentence. A Wilcoxon p value may appear only in
a table labelled descriptive, never in a claim.

**Wording, filled in from results only:** "On N further tables new to Vixana (UCI and Hugging Face, 100 to 100,000
rows), reported descriptively, Vixana <line> won W, lost L and tied T against <system> at 300 s (median relative
difference X%)."

## 6. Limitations, stated with the set

- It is small, and its types are uneven: regression is short, and S is capped.
- **Popularity and documentation bias.** UCI and well-documented Hugging Face tables are cleaner and better known.
  Pretrained tabular models (TabDPT or Mitra type) may have seen them.
- **AutoGluon.** Its portfolio was meta-learned on OpenML. The OpenML copy audit lowers that risk but does not remove
  it.
- **Free tables only** (A10). Many tables are also on OpenML (labelled per table); only those never used by Vixana
  enter. They are fresh to Vixana, not fresh to the field.
- **One laptop.** 2 CPUs and a 4 GB GPU; AutoGluon extreme is designed for large GPUs.
- There is no large-table claim.

## 7. Cost

- Draw, downloads and audit: about 1–2 h, with nothing else running.
- About 30 tables × 3 folds × 8 arms at 300 s (v2 took about 3 days serial for 30 tables): **about 3 days**.
- The optional 60 s pass (3 systems) adds about half a day.

## 8. Seal record

(empty until the freeze and the draw)

## 9. Questions

- **Q1.** Leave out the 13 kumo_ft pool tables (licence "Public")? Or add them as a separately labelled
  research-only block? [proposed: leave out]
- **Q2.** Budgets: 300 s only, or also 60 s for G-final, V5.7.1 and AutoGluon `best_quality`?
  [proposed: 300 s; 60 s optional]
- **Q3.** S cap of 10? [proposed: yes]

## 10. Reviewer amendments (2026-11-18, review of 1c1143d; written before any download)

The reviewer signed off on registering this draft and on running the draw and audit, once these nine amendments
are written in and the owner has approved. Cells wait for the reviewer's manifest check (A7). Where an amendment
conflicts with §1–§9, the amendment wins.

**A1. Spent set.**
- Once read, this set is spent.
- No engine, default or option changes after seeing it, and it is never used again as a decision set.
- It is reported in full whatever the outcome, losses included, in the paper's **main text**, not only in an
  appendix.

**A2. Ties, machine-limited cells and failures.** These follow v2 (registration §5, Amendment 3 item 2, Amendment 4
addendum 3 item 1; `docs/research/analysis/v2_analysis.py`):
- **Tie:** a task whose relative difference (mean over the used folds) has |d| ≤ 1e-12 (`EPS`).
- **Machine-limited:** a cell whose cgroup shows `oom_kill > 0`, or whose system log shows an out-of-memory error.
  Any machine-limited or runner-fault fold, after one rerun, limits the whole task for that pair. No fold is dropped
  on its own.
- **One arm fails:** the failed fold takes the other arm's score worsened by 10%, and counts as a failure (§4).
- **Both arms fail on a fold** (reviewer rule): that fold is a tie and counts as a failure for both arms.
  - This differs from v2's code, which skips such a fold.
  - The sensitivity row (next item) also reports the v2 handling.
- **Sensitivity row:** every pair is also reported with every failed cell excluded (fold dropped; a task with no
  fold left is dropped), because imputation moves the numbers.

**A3. UCI targets.**
- "UCI's own metadata" means the dataset API's `target_col`, which lists the variables with role Target.
- A table is eligible only if that list has **exactly one** entry and it is a column of the table.
- A table with more than one target column, or none, is ineligible. No text fallback is used for UCI. All 137
  eligible UCI entries in catalogue_DRAFT have `target_how = structured`.
- The time-series exclusion applies to UCI too, in both parts:
  - (a) the regex `TIME_SERIES` in `fresh_catalogue.py` on UCI's area, abstract and summary text, which the build
    already applies;
  - (b) at download, a strictly increasing unique date or time column (fresh_source_v1 §3).
- At download the data rules of vs_autogluon_v2 §2 apply ("size, class and target rules: those of vs_autogluon_v1"),
  plus fresh_source_v1 §3 (one data file, siblings, the time-series rule):
  - rows with a missing target are dropped, as in v1 and v2;
  - columns UCI marks with role ID are dropped.

**A4. Dedupe across sources.**
- After download, every table gets a shape (rows × columns) and a content hash: sha256 of the CSV after the columns
  are sorted by name and the rows sorted.
- The same table appearing in UCI and Hugging Face, or twice under different names, is detected by an equal shape
  **and** an equal content hash.
- The copy earlier in the seeded order is kept. The later one is dropped and recorded.

**A5. Task type.**
- A numeric target with more than 20 distinct values is regression.
- A target with 3 to 20 distinct values, or a non-numeric target, is classification only if the v2 class rules pass
  (2–30 classes, at least 20 rows in the smallest class). Otherwise it is ineligible.
- No table is turned into a regression to rescue it.
- Each table's type is recorded with its distinct-value count.

**A6. Budgets (Q2), decided now, before any 300 s cell.**
- 300 s for all eight arms.
- Then a 60 s pass for G-final, V5.7.1 and AutoGluon `best_quality`, on the same tables and folds.
- The whole 300 s set runs first, then the 60 s set. Nothing is interleaved between budgets.
- If the owner declines the 60 s pass, that is recorded here before the first cell.

**A7. Manifest gate.**
- After the draw and audit, commit:
  - the manifest;
  - every candidate's audit result (kept, skipped, and why);
  - each kept table's rows, columns, type, distinct-value count and stratum.
- The reviewer checks it before the **first** cell, including the counts against the earlier figures (UCI 52,
  Hugging Face about 6, pool 13 excluded).
- The seal record gives the runner code identity and confirms it is identical to v2's:
  - the v2 harness commit (`tools/research/v2_run.py`);
  - the G-final and V5.7.1 tree shas;
  - the version of every system and its venv.

**A8. No per-table peeking.**
- Nobody reads any table's model scores until every cell of the set (both budgets) has finished.
- Progress checks look only at completed and failed counts, and at wall times.

**A9. Hugging Face human check.**
- The record names who did it, the agent session with the owner's approval, and states that it used card text
  only.
- The verdicts are committed before any Hugging Face download.
- An entry removed there is never re-added.

**Answers to §9:**
- **Q1:** leave out the 13 pool tables (reviewer: agreed).
- **Q2:** include the 60 s pass. This is the reviewer's recommendation; it needs the owner's approval before any
  cell.
- **Q3:** S cap of 10 (reviewer: agreed).

## 11. Ablation arms (reviewer ruling (a), 2026-11-18; fixed before any download or cell)

The ablations run inside this set, so there is one sealed draw and the tables are read once. They are descriptive,
like the rest of the set. A second registration on the same tables (option b) was rejected. Ablations on tuning
tables (option c) may be reported as an extra, labelled "on tuning tables", and are no substitute.

**Line and pairing.** Every arm is the CPU line, V5.7.1 (`vixana_core_v5_7_1`), with **one switch changed**. Each arm
is paired with the main-set V5.7.1 cell of the same task and fold, which has:
- the same folds;
- the same seed (the seed is derived from the base name `vixana_core_v5_7_1`, `final_eval.py`);
- the same 300 s budget and memory caps.

G-final shares every switched component, so its ablation would repeat these. "G-final without the GPU lane" is
V5.7.1 itself. That pair is the main set's G-final against V5.7.1, and v2 already has it on 30 tables (19 / 7 / 3,
median +0.49%), which is cited. The small-data guard is not ablated: it acts only on classification under 400
training rows.

**Arms.** These are option entries only, with no new code path. The option set is V5.7.1's (`core_v5_7` in
`vs_autogluon_v2_options.json`) with exactly these keys changed. Classification runs `research_core_v5_5_1`;
regression runs `research_core_v5_7`.

| Arm | Switch | What it turns off |
|---|---|---|
| `vixana_core_v5_7_1@nostack` | classification: `l2: false`, `stack: false`; regression: `stack: false` | the second level (L2 on features plus level-1 out-of-fold predictions; regression: second-level candidates on the best level-1 out-of-fold predictions). With `l2` off, level 1 runs to `cv_fraction` (0.7) of the budget instead of `l1_fraction` (0.6), because the code ties the phase split to L2. |
| `vixana_core_v5_7_1@noens` | both routes: `ensemble_rounds: 1` | Caruana ensemble selection. One round of `_caruana` picks the single best candidate by out-of-fold score. |
| `vixana_core_v5_7_1@noscreen` | both routes: `screen: false` | the screening phase (every default family fit once on one fold, then CV in screening order with budget shares). CV then runs in the fixed learner order. |
| `vixana_core_v5_7_1@noportfolio` | both routes: `portfolio_file` and `lodo` removed | the meta-learned portfolio (`v5_2_portfolio.json`). Only the default configuration of each learner remains. |

**Rules** (reviewer conditions 1–6):
1. **Fixed list.** The arm list is fixed by this section. No arm is added, swapped or dropped after any data is
   seen.
2. **Frozen code.** The arms are entries in the set's options file, committed with the registration and hashed in
   the seal record with the runner's tree sha. No new code path is added after the first cell.
3. **Reporting.**
   - Each arm is reported against V5.7.1 on the same cells: wins, losses and ties, the median relative difference,
     failures and wall time.
   - Failure imputation, ties and the sensitivity row follow A2.
   - There is no keep rule, and no "important component" claim from a single arm.
4. **Order.** First the main arms at 300 s, then the 60 s pass, then the ablations.
   - Within the ablation phase the four arms run in a seeded order per task and fold, seed 20261120.
   - They pair with the main-phase V5.7.1 cells, which are not rerun. budget_fill_v1's rerun check found V5.7.1
     close to deterministic: 52 tasks, none beyond ±1%, largest 0.46%. That rerun-noise figure is reported next to
     the ablation table.
5. **Cost.** 4 arms × about 0.4 days is about 1.6 days. With the main arms (about 3 days) and the 60 s pass (about
   half a day), the total is about 5 days serial. The ablation results change neither the label nor the spent-set
   rule (A1).
6. **Reported in full.** Every arm is reported whatever it shows, including arms that change nothing. An arm that
   cannot run for a technical reason is reported as not run and never silently replaced.

### 11a. Reviewer ruling on pairing (2026-11-18; replaces §11's pairing and order 4)

**Control arm.** `vixana_core_v5_7_1@control` runs in the ablation phase:
- its options entry is byte-identical to `vixana_core_v5_7_1`'s;
- it has its own run folder, and the same seed, derived from the base name.

**Rules:**
1. **Comparator, fixed now.** The comparator for every ablation is the control cell of the same task, fold, seed,
   budget and caps. The control runs in the same seeded, interleaved order as the four arms: seed 20261120, a
   per-task-and-fold permutation of the five ablation-phase arms.
2. **Noise check, descriptive.**
   - The main-phase V5.7.1 cells are reported next to the control: per cell, control against main-phase V5.7.1,
     giving the median, the maximum and the count beyond ±1%.
   - That noise figure is descriptive.
   - No arm is called different from V5.7.1 unless it is reported with the noise figure beside it.
3. The main-phase V5.7.1 cells are **not** a comparator for any ablation.

**Wording, fixed now for the paper:**
- **(i)** `@nostack` is a **compound ablation**: `stack` off, L2 off for classification, and level 1's deadline moved
  from 0.6 to 0.7 of the budget. It is named that way, and its effect is never called "the effect of stacking".
- **(ii)** `@noens` is "a single Caruana round (best single candidate)", not "no ensemble".
- **(iii)** `@noportfolio` is "each learner's default configuration only (no meta-learned portfolio)".
- **(iv)** The ablations are of the CPU line only. G-final is covered by the main G-final against V5.7.1 pair, and by
  v2's 19 / 7 / 3 (median +0.49%).

**Seal record additions:**
- the options file's sha256;
- a statement that no code path is new: the arms and the control are options entries only, run by the v2 harness
  code.

**Cost.** 5 ablation-phase arms × about 0.4 days is about 2 days. The total is about 5.4 days serial.

## 12. Amendment A10: audit scope "fresh to Vixana" (reviewer ruling 2026-11-18; before any download; needs the owner's approval)

**Why.** The registered text disagreed with itself.
- §2 said the audit was "unchanged from fresh_source_v1 §4", including "drop on any overlap with the whole OpenML
  listing".
- §0, §6 and A7 assume tables "never used by Vixana": "fresh to Vixana, not fresh to the field", counted as UCI 52
  plus about 6 from Hugging Face.

The reviewer resolved it toward the clauses that the counts, the owner's approval and the set's label all assume.
**A10 replaces the drop-on-OpenML-overlap rule of §2.**

**1. The audit**, in order:
- **Name and shape tests against the whole frozen OpenML listing** (sha 27000be4…). A match is a **label**, not a
  drop, unless it falls under one of the two drop cases below.
  - The label reads: "on OpenML (did N), never used by Vixana".
- **Drop case (a): a table Vixana used.** Matched by did or name against `gpu_unseen.used()`, every
  `docs/research/*.json`, the `dev_<did>` folders and the local OpenML cache, or by shape plus content hash.
- **Drop case (b): a derived sibling or version of a used table**, meaning the same source data re-uploaded or
  re-versioned.
- **Alias shape test against every dataset Vixana used.** This is approved by the reviewer and catches renamed
  aliases such as optdigits, pendigits and vertebra-column:
  - the same rows (±0) and columns (±1), then the feature names (≥60% shared named columns = COPY);
  - each hit is dropped and listed with the used table's did and name.
- **A REVIEW flag that cannot be settled** from metadata or content hash is still a drop.
- Otherwise the audit is removal-only, as before.

**2. Manifest.** Every row carries its label (`on_openml` true/false) and the OpenML did, if any.

**3. Results.** A descriptive row splits every comparison by label: on OpenML, not on OpenML. It is reported
whichever way it goes. Wording, fixed now:
- the overlap **can favour AutoGluon** and other systems that meta-learned on OpenML;
- it **cannot favour Vixana through tuning**, because Vixana never used these tables;
- whether the tables appear in other systems' foundation-model pretraining is **unknown**. The GPU lane's Kumo is
  pretrained on synthetic data only, per its card.

It is not claimed as a fact that the bias "runs against Vixana".

**4. Wording.**
- §2's "unchanged from fresh_source_v1 §4" now carries this exception.
- §6's "Free tables only" item now reads: "Many tables are also on OpenML (labelled per table); only those never
  used by Vixana enter. They are fresh to Vixana, not fresh to the field."

**5. Manifest check (A7).** The check still compares against UCI 52 plus about 6 from Hugging Face, and lists:
- the UCI text-check removals (14);
- the Hugging Face check removals (9, heusler included);
- the dedupe, alias, sibling and donor losses;
- the S-cap skips.

No table enters that is not in the frozen catalogue (`fresh_descriptive_v1_freeze.json`, 8c99c86).

**6. The text checks** (Hugging Face c3e6b5c with erratum 42930a1; UCI 41919c8 and c47dc0f) stand. They ran before
the freeze.

**Build defect, recorded** (found by the UCI text check):
- The first catalogue build applied the time-series regex to UCI's `area` field and abstract or summary only, not to
  the `characteristics` field.
- Six UCI entries tagged "Time-Series" passed: Ozone Level Detection, Gas Sensor Array Drift at Different
  Concentrations, Dow Jones Index, Absenteeism at work, Productivity Prediction of Garment Employees, and Room
  Occupancy Estimation.
- The text check removed all six.
- The same kind of defect could have affected Hugging Face entries. Every Hugging Face candidate was read on its full
  card text in the human check (14 of 14), so no listing-prefix rule was relied on alone.
- The build code is not changed after the freeze. The defect is recorded here.

**Supply, stated before any result** (estimate from the frozen catalogue):
- about 18–20 tables, mostly S;
- regression **2–3 tables**;
- M about 5–6, L about 3.

**Results wording template, fixed now:**
- Overall counts are given.
- **L gets per-table rows only, with no stratum summary.**
- **M gets per-table rows only if it has fewer than 8 tables** (the registered <8 rule).
- The set adds little evidence on regression. This is said in the paper next to the regression rows.

**Owner approval:** "Approve, full run", 2026-11-18. This approves A10 and keeps the full registered run: all arms at 300 s, the 60 s pass, and the four ablations plus the control (about 5.4 days serial). Asked after the owner was told that the set is about 18–20 tables, mostly S, with 2–3 regression.

## 13. Draw record and A7 sign-off (2026-11-18)

**The registered draw is draw 3.** Manifest `docs/research/fresh_descriptive_v1.json` (f2fe7c9, sha256 a50f1180…).
The reviewer gave the A7 sign-off, with this record as its condition.

**Void draws** (archived under `artifacts/research_runs/fresh_descriptive_v1/void_draw1` and `void_draw2`):
- **Draw 1** crashed on UCI Diabetic Retinopathy (duplicate column `exudate3`) before it wrote any manifest.
  - Fix 2861a16: duplicate column names make a table ineligible.
- **Draw 2** kept UCI "Optical Recognition of Handwritten Digits", an alias of used OpenML 28 (optdigits). The cell
  formats differed (0 against 0.0).
  - Fix 7d4f815: the content hash and the alias signature compare cells in a format-free form.
- Both fixes were made after a manifest had been seen, but **only in the dropping direction**: they remove tables and
  never add them. No score existed, and the seed and order were unchanged.
- A third change, the reviewer's proposed used-set fix (leaving the kumo_ft pool JSON out), was tried and reverted.
  The pool tables are in the local OpenML cache, a registered source (v2 §4 (d)), so the used set is identical either
  way (1,055 ids, 985 names). There was no draw 4.

**Accounting, replacing the "52" baseline of §0 and A7.**
- The earlier counts (UCI 52 never used, kumo_ft pool 13 unused) were made **without the local-cache source**. With
  it, the pool tables and some UCI names (Auto MPG, Page Blocks) are used.
- The real chain:
  - the frozen catalogue had 43 candidates (UCI 38 after the text check, Hugging Face 5 after its check);
  - 17 were kept and 26 skipped;
  - the skips are S cap 18; A10 audit 6 (Auto MPG and Page Blocks by name; Sonar unsettled REVIEW against used 40;
    Online Shoppers alias of used 43218; optdigits content alias of 28; pendigits content alias of 32); A5 1 (Liver
    Disorders); duplicate columns 1 (Diabetic Retinopathy).
- **Supply statement for the paper:** 17 tables (S 10, M 5, L 2), of which **2 are regression**.

**Dev-folder check.** Every `dev_<did>` id under `artifacts/research_runs` (345 distinct ids below 9,000,000) is in the
used set the draw used. There are none missing (`docs/research/fresh_descriptive_v1_devdir_check.json`). The
manifest's "research_runs dirs: 0" counts only ids not already added by `used()` and the docs JSON.

**Limitations the paper states with this set:**
- **Shared research group (donor rule).** Rice, Dry Bean and Raisin are morphological features from one research
  group's grain images. UCI's creator metadata does not link Rice and Dry Bean, so the registered donor rule kept all
  three. It is not amended after seeing the manifest.
- **landmine-detection:** spatial dependence (latitude and longitude, random folds).
- **stroke-prediction:** a re-upload of a known table, also on OpenML 42460 (never used by Vixana, so labelled).
- **cancer-risk-factors:** possibly synthetic in origin.

## 14. Seal record, written late (2026-11-20, after the first cell started)

**Error, recorded as one.** §8 should have been written before the first cell, but it was still empty when the run
started (unit `vixana-fd1`: start 14:23:51; first cell, H2O on 9000001 fold 0, started 15:08). This section is
written afterwards. Every fact in it comes from records **made before the first cell**, or from checks that do not
depend on any score. No score had been read when it was written.

**Runner code identity**, from `artifacts/research_runs/fresh_descriptive_v1_300/pass_start.jsonl`, written
2026-11-20 14:23:52, before any cell, by `fd_run.run`:
- the head of worktree `.local-worktrees/fd1` is `8169ba820009c768435993236fc1348191fc448d` (commit 2026-11-18 14:41);
- the v2 head is `fb5060400221a88e15a3939792326f7cd85fc0ee`;
- the backend tree is `2d1d719d7bde3256a9e41ea77f9f2e8237c15d0a`, identical to v2's backend tree;
- 5 paths differ from v2, all of them added except `tools/research/final_eval.py`, which is the fd1 data branch; the
  identity check allows only that;
- dirty: false;
- the options file sha256 is `a21757bf4020689e919cc925335f6bcbc267d743a3a6a8052ff8817bcddcfcbb`. It is identical in
  this checkout (`docs/research/fresh_descriptive_v1_options.json`) and at 8169ba8.

**The arms and the control are option entries only**, with no new code path (§11a).

**Venvs**, checked 2026-11-20 against `docs/research/v2_env_record`, comparing normalised package names and versions:
- **identical to v2:** `autogluon163` (168 packages), `autogluon163gpu` (194), `flaml280` (14), `h2o` (19),
  `lightautoml` (71), `mljar` (61);
- **`gpu`** (Vixana G-final): the 256 v2 packages are unchanged, and 25 have been added since v2. They are the app's
  notebook and keyring support: cairocffi, cairosvg, cssselect2, debugpy, defusedxml, google-auth-oauthlib, ipykernel,
  jaraco-classes, jaraco-context, jaraco-functools, jeepney, jupyter-client, keyring, more-itertools, nest-asyncio2,
  oauthlib, pexpect, ptyprocess, pyzmq, requests-oauthlib, secretstorage, skia-pathops, tinycss2, tornado,
  webencodings. None of them is imported by the engines.

**Still to check.** "None is imported by the engines" was checked by name only:
`grep -rE "^(import|from) (debugpy|ipykernel|keyring|zmq|tornado|cairo)" backend/automl` finds nothing. The reviewer
decides whether this needs more.
