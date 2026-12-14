# fresh_source_v1: a non-OpenML fresh table set (registration DRAFT, revision 2)

**DRAFT, not registered.** Revision 2, written 2026-11-17 after the reviewer's ten objections; §11 lists them and
where each is fixed. No catalogue has been built, no table downloaded, and no cell has run.

Before anything below happens it needs:

1. the owner's answers to §10;
2. the reviewer's sign-off on this revision;
3. the owner's approval.

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED.

## 0. Why

**Owner, 2026-11-17:** *"spend the weeks on E1 and the fresh source first and aim at a Q2-level journal"* (confirmed
in this session). The paper needs fresh tables that no Vixana decision has seen, including medium and large
regression tables.

The OpenML pool for fresh tables is spent:
- above 1,000 rows it is exhausted;
- v2's regression fill already drew the M and L regression pools.

**Agreed order of work** (reviewer, 2026-11-17):

1. budget_fill_v1 (registered, waiting for memory);
2. this source;
3. E2 log mining;
4. the E1 sweep.

## 1. What a quick survey found (2026-11-17, metadata only, no downloads)

**UCI Machine Learning Repository** (`archive.ics.uci.edu/api`). 210 datasets can be imported by script. Single-target
counts:

| Task | S (<1k rows) | M (1k–10k) | L (10k–100k) | above 100k |
|---|---|---|---|---|
| classification | 75 | 34 | 24 | 10 |
| regression | 9 | 5 | 6 | — |

The 11 M and L regression tables are almost all on OpenML. **UCI cannot supply the regression part.**

**Hugging Face Hub.**
- Licence tags are mostly `other`.
- With an allow-listed licence and 1k–100k rows: about 66 regression and 130 classification sets in the first page
  of 1,000. That is only a sample of the listing: the catalogue (§2) enumerates all of it.
- There is no structured target field.

**Kaggle datasets.** This is the largest CC0 and CC BY pool. It needs the owner's API token and is reached through
the Kaggle CLI. Many Kaggle tables were re-uploaded to OpenML, so expect heavy copy-audit losses.

## 2. Protocol: catalogue first, then a mechanical draw

### 2.1 The catalogue

**A full, ordered enumeration**, not a search sample. For each source, one fixed query, run over every page:

| Source | Query | Sort |
|---|---|---|
| Hugging Face | `task_categories:tabular-classification` and `task_categories:tabular-regression` | dataset id, ascending |
| Kaggle | `kaggle datasets list` with `--file-type csv` and each allow-listed `--license` | dataset ref, ascending |
| UCI | every id in `api/datasets/list` | UCI id |

- The run records its start and end timestamps and the page count per query.
- **Sorting.** The Kaggle CLI cannot sort by ref. Every source's pages are stored in the order they arrived; then the
  enumeration is re-sorted locally by id or ref before eligibility and the draw. Both orders are kept with the
  frozen catalogue.
- **Metadata only.** No table file is downloaded while the catalogue is built.

**Each entry is pinned** (reviewer objection 1):
- source and id;
- the Hugging Face **commit revision** (sha), the Kaggle **dataset version number**, or the UCI `last_updated`;
- the licence as read **at that pinned revision**;
- the stated row and column counts;
- the declared target, with the text or field it came from;
- the task type;
- whether the dataset is gated or needs terms acceptance. **Gated, or terms required beyond the licence: ineligible.**

### 2.1a Kaggle amendment (2026-11-18; reviewer rulings on three API premises, written before any counted Kaggle enumeration)

Measured with the owner's token (plain HTTP to the documented API, `tools/research/fresh_kaggle.py`; the token is
read only inside the request code and never printed, logged, stored or put in a URL):
- `datasets/list` returns 20 entries per page and nothing after page 500, so one query reaches at most 10,000 entries;
- no API response gives a row count;
- file column schemas and descriptions are often empty.

**K1. Size bisection replaces the single query (reviewer ruling 1).**
- One snapshot: the enumeration records its start and end time and runs as one pass.
- For each licence group (`cc`, `odb`, `other`), the size axis is split into **contiguous** ranges that cover every
  size, with an explicit range for zero or unknown size; no entry is dropped.
- A range is bisected only when its page 500 is non-empty. Every range boundary and its listed count are recorded.
- Inclusive boundaries can list an entry twice; entries are deduplicated by ref and the number of duplicates is recorded.
- **Control:** the unsplit newest-first query (pages 1–500) is run in the same pass. Every ref it returns must appear
  in the union of the ranges. **Any missing ref voids the enumeration.**
- Then the union is re-sorted by ref, as §2.1 registers. Earlier counts made while measuring are estimates only.

**K2. Kaggle strata are formed at draw time (reviewer ruling 2, option a).**
- **File-size cap, registered now:** a Kaggle entry whose listed `totalBytes` is above **250,000,000 bytes** is
  ineligible from metadata. Reason: §3 allows at most 20M cells; a CSV cell rarely needs more than about 12 bytes, so
  a larger file cannot hold an eligible table. Entries with zero or unknown size stay in. No other use of size
  metadata may reorder or filter Kaggle entries.
- **One merged seeded order** for all sources (Hugging Face, UCI, Kaggle) is committed before any Kaggle download.
- The draw downloads in that order. At download, rows, columns and stratum are computed and §3's data rules applied.
  A table that fails, or whose stratum quota (6/15/15 with the §5 type split) is already full, is **skipped and
  recorded** (ref and reason); the next entry in order is taken, never a chosen one.
- The draw stops when every quota is met or the list is exhausted. The shortfall is reported as is; §6 is never relaxed.
- No model, score or target-versus-feature look before a table is accepted; acceptance uses only §3's data rules.
- At download, a duplicate or overlap check runs against OpenML (§4) and against the other sources by name, shape and
  file content hash; matches are skipped and recorded.

**K3. Empty schema or description stays ineligible (reviewer ruling 3).** The extractor must name a column of the
stated file schema; an entry without one is mechanically ineligible. No loosening.

**Extractor version for Kaggle:** entries enter only through the version test 2 confirms (v2 if it passes, the frozen
v1 otherwise). A metadata-only yield probe (seeded, about 900 listed datasets) is an estimate, may use v2, and is
never used to tune it.

**Limitations added to §7:**
- The extractor (v2) did not meet its recall floor (5 of 20 readable cards in test 2); it is kept as a safe extractor.
  Tables enter only when their card states the target in a form v2 reads, so the set favours a narrow documentation
  style, and precision rests on a per-entry human check rather than on the test.
- Kaggle strata are formed at draw time from the downloaded file; Hugging Face and UCI strata come from metadata.
- Documentation bias is stronger on Kaggle: only datasets with a file schema in the API and a description naming the
  target enter.

### 2.2 The target extractor (objection 4)

The extractor tries these in order and takes the first that gives exactly one column:

1. **A structured field:**
   - UCI `target_col` with exactly one entry;
   - Hugging Face card YAML `train-eval-index[].col_mapping` mapping one column to `target`/`label`, or a
     `dataset_info.features` field explicitly named `target`;
   - Kaggle: none; Kaggle has no structured target, so step 2 only.
2. **One frozen regex** over the description. It must name a column that exists in the stated schema:
   ```
   (?i)\b(?:the\s+)?(?:target(?:\s+(?:variable|column))?|response(?:\s+variable)?|dependent\s+variable|column\s+to\s+predict|we\s+(?:want|aim)\s+to\s+predict)\s*(?:is|:|=)\s*[`'"]?(?P<col>[A-Za-z0-9_ .\-]{1,64})[`'"]?
   ```
   "label" and "predict" alone are **not** cues.
3. **Otherwise:** ineligible. Ineligible also covers several matches that name different columns, and a match whose
   column is not in the schema.

**Matching a capture to a column** (frozen with the regex):
1. Trim the captured text and strip trailing punctuation (`.,;:!?)` and quotes).
2. Accept it if it equals a schema column exactly (case-insensitive, after trimming).
3. Otherwise, accept the **longest** schema column that is a prefix of the capture and ends at a word boundary. So
   "Price. The data…" gives `Price`.
4. Otherwise: ineligible.

**The extractor is tested before the freeze** on 20 datasets that look like the ones it will run on. Most catalogue
entries go through the regex, so the test set is:
- Kaggle and Hugging Face datasets **outside** the catalogue (NC, "other" or unknown licence);
- each one's target readable by a human from its description;
- not mainly UCI, which has `target_col`.

The human-read targets are recorded first. Then the extractor runs, and the confusion table is recorded here
**before the catalogue freeze**. If more than 2 of the 20 come out wrong, the regex or matching is revised once and
the test is re-run on 20 new datasets. After that the extractor is frozen.

### 2.2a Extractor test result (2026-11-18, recorded before any freeze)

**Test set.**
- Hugging Face tabular datasets outside the allow-list (licence "other", NC, unknown or missing), not gated, exactly
  one csv/tsv/parquet file, one config with one split, README body of at least 300 characters.
- Seeded order (20261119), at most one per author first, then a second pass. Byte-identical cards count once.
- 125 cards read; 20 readable. The human-read targets and the readability criterion were committed (07b5818) before
  the extractor ran: `docs/research/fresh_source_v1_extractor_human.json`.
- Code: `tools/research/fresh_extractor_test.py`. Kaggle is not in the test (no token yet).

**Confusion table (frozen extractor, §2.2):**

| Outcome | Count |
|---|---|
| correct | 3 (2 structured `target` column, 1 regex) |
| wrong | **0** |
| abstained (ineligible) | **17** |

**Reading.** The registered rule (more than 2 wrong triggers one revision) is **not** triggered: 0 wrong. But the
extractor finds 3 of 20 human-readable targets. Its misses are Markdown forms the frozen regex does not cover:
- emphasis around the cue: `**Target:** \`Output\``;
- table rows: `| Target | \`SalePrice\` (USD) |`, `| \`risk_channel\` | string | **target**: ... |`;
- column-first wording: `` `diagnosis`: The target variable ``, `` `label` — binary target ``;
- a schema table marking the column's role: `| log(Rc) | target |`.

**Consequence.** Hugging Face entries reach eligibility mainly through this extractor, so the frozen version will make
most of them ineligible. That threatens §6's stop rule (≥24 tables, ≥12 regression, ≥8 each in M and L), before any
copy audit. UCI is unaffected (`target_col`).

**Open for the reviewer's ruling.** Whether the extractor may be revised for **recall** (not covered by the registered
trigger), and if so how it is tested. This test set is now spent for that purpose. A revision would be tested on 20
new datasets (the rest of the second pass, or Kaggle out-of-catalogue datasets once the token exists), with the same
"more than 2 wrong" rule plus a pre-stated minimum recall.

**Reviewer ruling (2026-11-18).** The extractor may be revised once, for recall. A wrong target is the harmful
failure; a miss only costs supply.
- **Development set:** the 125 cards already read. The regex is fixed on them only, and the revised regex and its
  code hash are committed before the test set is drawn or read. No edits after the test set is seen.
- **Test set:** 20 new cards that a human found readable, disjoint from the 125 and drawn by a seeded rule from
  authors not yet used. The human targets and criterion are committed before the extractor runs. Recall is measured
  among readable cards only.
- **Pass rule:** wrong ≤ 1 of 20 **and** found ≥ 10 of 20. Ambiguity still abstains.
- **If found < 10 but wrong = 0:** the revision is kept as a safe extractor; there is no second revision.
- **If wrong > 1:** revert to the frozen regex, with no further revision on Hugging Face cards. The owner is told
  that Hugging Face supplies only what the frozen regex reads. The catalogue then leans on UCI and Kaggle, and §6 is
  judged on that count. **The stop rule is not lowered to fit the supply.**
- The full confusion table (per card, with the matched cue) is committed before any freeze.
- The mechanical rules in `tools/research/fresh_catalogue.py` stay frozen and are not loosened for supply:
  - the time-series rule on the listing;
  - a single exact licence string;
  - `extra_gated*` counts as terms required;
  - any non-document file counts as a data file;
  - the exclusions;
  - every cue occurrence counts.

**Extractor v2 (frozen 2026-11-18, before any test card is drawn).** `regex_target_v2` in
`tools/research/fresh_catalogue.py`, file sha256 `a3df0382781bcc1fdf18381ae12e0fbf86bf4205c859ef4f8c43988328164e8d`.
- Markdown normalisation: drop `*` and backticks.
- Then the v1 cue regex unchanged.
- Plus two row patterns:
  - a table row whose first cell is a target key (`target`, `target variable`, `target column`, `response`,
    `response variable`, `dependent variable`, `column to predict`), with the column read from the next cell by the
    frozen capture matching;
  - a table row whose first cell is exactly a column name and another cell starts with `target` (`target`,
    `target:`, `target variable`, `target column`).
- Plus a column-first line: `col: [the/a/binary/...] target [variable/column]`, where col is exactly a column name.
- All hits are pooled; exactly one distinct column is accepted, otherwise the extractor abstains.
- "label" is still not a cue.

**On the development set** (the 125 cards; fit, not evidence):
- readable 20: 10 correct, 0 wrong, 10 abstained;
- the 100 unreadable cards: 0 columns named.

**Premise note (sent to the reviewer):** the out-of-catalogue Hugging Face pool has no unused author with a
structurally valid dataset. All 121 such authors are in the 125 cards. The test pool is open for the reviewer's
ruling.

**Second test pool (reviewer ruling 2026-11-18, option A).** Committed before any card from it is drawn or read.
- **Listing:** the Hugging Face listing `filter=modality:tabular`, 261,694 datasets (262 pages, metadata only).
- **Pool rule:**
  - in neither catalogue task category;
  - not by any of the 125 dev-card authors;
  - not gated;
  - no image, audio, video, 3d or document modality;
  - no task category other than time-series-forecasting.
- **Pool:** 104,918 datasets. Skipped (a dataset counts under the first rule it fails):
  - 39,955 in a catalogue category;
  - 295 by a dev-card author;
  - 12,347 gated;
  - 85,859 with a non-tabular modality;
  - 18,320 with a non-tabular task.
- **Seeded order:** ids sorted ascending, shuffled with seed 20261119. Saved in
  `docs/research/fresh_source_v1_extractor_pool2.json` (sha256
  `c9e3f1b1fa5a5239359cf58da3d75f8058354bced07658da26eacf2a16fc8b62`).
- **Draw** (`pool2_sample`):
  - one dataset per author, in order;
  - the structural checks of the first test;
  - byte-identical cards, including copies of dev cards, count once.
- **Human reading:** cards a reader judges non-tabular are recorded as `non_tabular`, counted and not used.
  Readability uses the first test's criterion. Reading continues until 20 cards are readable.
- **Limitation of the test:** this pool is not the catalogue pool. Its cards may phrase targets differently, so the
  test measures the extractor on a different card style. The pass rule stays (wrong ≤ 1 of 20, found ≥ 10 of 20).
- **Second check, on the catalogue itself** (reviewer): after the build and before the freeze, a seeded sample of
  10 extractor-accepted Hugging Face catalogue cards is read by a human against the extracted target.
  - Any wrong one removes the rule that produced it, or drops the affected cards.
  - The result is recorded here.

**Supply estimate (reviewer item 4; preliminary, 2026-11-18 02:30, before any copy audit or the one-per-author
rule).** From the draft build (`catalogue_DRAFT.json`, extractor v2):
- **Hugging Face:** 15,871 entries pass the listing checks; details were fetched for 5,017 (ids sorted, up to
  `electricsheepafrica/africa-g…`). That covers most of the about 3,000 entries not from the bulk repackager.
  - 4,692 of those 5,017 fail "one data file", 15 have no schema, and 303 have no readable target.
  - **4 are eligible:** S/regression 1, M/regression 1, M/classification 1, L/classification 1. One of them is a
    100k-row synthetic table not tagged synthetic; one is a well-known Kaggle table, likely an OpenML copy.
  - Expected Hugging Face total after the fetch: under 10 before the audit.
- **UCI:** 137 eligible before the audit (S 73, M 36, L 28; regression or ambiguous: S 14, M 9, L 8). Most UCI tables
  are on OpenML, so the copy audit is expected to remove most of them (§1).
- **Readable rate of out-of-catalogue Hugging Face cards:**
  - test 1 (tabular task categories): 20 readable of 125 read (16%);
  - test 2 (tabular modality, other categories): 4 of 140 (3%).
- **Plainly:** the stop rule (≥24 tables, ≥12 regression, ≥8 each in M and L) is **out of reach from Hugging Face
  alone**, and very likely from Hugging Face plus UCI after the audit, above all for M and L regression. Kaggle (owner
  Q5) is the only remaining source that can plausibly supply it. If Kaggle is not added, §6 is expected to stop the
  set. The rule is not lowered.

**Supply estimate, full Hugging Face fetch (2026-11-18 11:10; an estimate, not the §4 audit).** Details were fetched for
all 15,871 Hugging Face entries; the draft build (`catalogue_DRAFT.json`, sha256 5653a9a0…, extractor v2) gives:
- **Hugging Face: 14 eligible** (S 3, M 5, L 6), up from 4 at the preliminary count.
- **UCI: 137 eligible**, unchanged.

To see whether the stop rule is reachable before asking for Kaggle, the OpenML listing (`/api/v1/json/data/list`,
25,253 datasets, status all; downloaded 2026-11-18, not the frozen copy §4 names) was matched against these 151 entries
with §4's name and shape tests only (no feature-list fetch, no siblings, no one-per-author):

| Reading | Clear | S / M / L | Regression (incl. classification-or-regression) |
|---|---|---|---|
| Name containment (close to §4) | 18 (HF 6, UCI 12) | 5 / 5 / 8 | 3 (7) |
| Exact normalised name only (generous upper bound) | 31 | 11 / 9 / 11 | 5 (10) |

The name test flags 112 of 137 UCI tables (most are on OpenML). Under either reading the stop rule fails on
regression (≥12 needed) and, under the close reading, on total (≥24) and M (≥8). **Without Kaggle §6 stops the set.**
The rule is not lowered. The script is in the session scratchpad; the §4 audit itself runs only at draw time, on the
frozen listing.

**Kaggle stopped, and the two reviewer counts (2026-11-18 14:00; estimates, metadata only, no downloads).**
- Kaggle: the counted enumeration was stopped with the owner's OK ("Yes, do both") after the reviewer ruling. The
  yield probe accepted 0 of 321 datasets checked by then (no_schema 135, licence 123, not_one_data_file 48,
  many_files 15). K3 is kept. Record: `artifacts/research_runs/fresh_source_v1/kaggle/enumeration_stopped.json`.
- kumo_ft pool, tables never used in any Vixana study (by did or normalised name in `gpu_unseen.used()`, every
  `docs/research/*.json` except kumo_ft_v1/fresh_source_v1, and `dev_<did>` folders): **13 of 308**. All 20 gate-A
  tables and 45 of 46 validation tables were already used. The 13 are 12 kumo training tables plus autoMpg (S). By
  type and stratum: regression M 2 (bank8FM, SAT11-HAND-runtime-regression), L 1 (house_8L); classification S 2,
  M 6, L 2. bank8FM and house_8L are Delve family members and are likely dropped by the sibling rule. All carry the
  OpenML "Public" licence, which is not on this registration's allow-list. Pool tables that appear only in
  rejected_draws were not counted as free: each was rejected there by a copy audit.
- UCI, 137 eligible: on OpenML and used 85; on OpenML but never used 38; not on OpenML by name 14. The 52 not used:
  S 35 / M 10 / L 7; regression S 5, M 1 (Combined Cycle Power Plant), L 1 (Steel Industry Energy Consumption);
  classification-or-regression a further M 2, L 1.
- Combined with Hugging Face (close reading: regression L 1, classification-or-regression M 1, L 1):
  M and L regression is **4 to 6** for certain tables and **at most 11** if every ambiguous table is regression and
  no sibling is dropped. With the S regression quota of 2, the total is at most 13 against the ≥12 needed, and
  only at that most generous reading. Totals and the M/L counts are not the binding constraint; regression is.
  The rule is not lowered.

**Status (reviewer ruling, 2026-11-18): stop rule not met — fresh_source_v1 is not a decision set.** The counts rest
on the completeness of the used list. Its sources: `gpu_unseen.used()` (DEV_DATASETS, G1_DEV_IDS, corpus_v1
datasets, excluded ids and aliases, corpus_fe_v1, beyondarena_v1, amlb_unseen_v1 tasks and exclusions); every `did`
(also `data_id`/`dataset_id`) and its `name` in every `docs/research/*.json` except `kumo_ft_v1*` and
`fresh_source_v1*`; bare id lists under `dids`/`ids`/`data_ids`/`datasets`; and every
`artifacts/research_runs/*/dev_<did>` folder. Entries found only in `rejected_draws` were not counted as free. Any
later descriptive set is built mechanically from the free tables only, runs once, has no keep/ship rule, and is
reported as "descriptive confirmation, not a decision set". The 13 pool tables (licence "Public") stay out or are
labelled research-only; the allow-list is not extended. Nothing counted starts without a reviewed registration.

### 2.3 Eligibility, then ruling, then freeze

**Eligibility** (§3) is applied mechanically, from metadata.

**Reviewer ruling on the catalogue** (objection 4). The reviewer session rules:
- from metadata only;
- by removal only, never addition;
- with a recorded reason for every removal, in `fresh_source_v1_catalogue_rulings.json`.

No Vixana or competitor cell runs on any catalogue table before the seal.

**Freeze** the catalogue, the rulings file and the OpenML listing (§4). Their sha256 values are recorded in §9. None of
them is edited after this point.

### 2.4 Draw and seal

**The draw** works like v2 §2:
- a seeded permutation of each stratum/type pool, taken in a fixed order (S, M, L; binary, multiclass, regression);
- candidates are taken in that order until the quota is filled;
- each candidate is downloaded at its pinned revision, and the **file's sha256** is recorded;
- the file is then checked against §3's data rules and copy-audited (§4);
- any failure drops the candidate, and the next one in order replaces it;
- there is no manual ruling between the draw and the seal.

**The seal:** the manifest (pins plus file sha256 values) is committed and its sha256 recorded. It is never rewritten;
a defect found later becomes an amendment that names the table.

**What the paper ships:** the manifest and the download script, not the data.


### 2.2b Extractor test 2 result (2026-11-18; scored once, after the human verdicts were committed in 5232201)

- Reading: 482 pool-2 cards read in committed order; 20 readable, 252 unreadable, 210 non-tabular. Reading stopped at
  the 20th readable card (order 481). The sampler's final list (700 kept of 20,157 tried) matches the read order.
- Scored by `pool2_score` once: `docs/research/fresh_source_v1_extractor_score2.json`.

| Outcome | Count |
|---|---|
| correct | **5** (2 structured `target` column, 2 cue lines, 1 table-role row) |
| wrong | **0** |
| abstained | **15** |

**Rule applied (§2.2a ruling):** pass needs wrong ≤ 1 and found ≥ 10. Found is 5, so v2 **does not pass**. Wrong is 0,
so the registered branch is: "the revision is kept as a safe extractor; there is no second revision." Across both
tests the extractors named 0 wrong columns among 40 human-readable cards.

**Reviewer ruling (2026-11-18, after scoring).** v2 is the extractor for Hugging Face and Kaggle under the §2.2a
safe-extractor clause. Recorded as: **v2 did NOT meet the recall floor (5 of 20); kept under the registered
safe-extractor clause.** It is not a pass. (An earlier paraphrase, "v2 if it passes, frozen v1 otherwise", was withdrawn
by the reviewer.)
- **Precision evidence is weak:** 0 wrong among only 5 found in test 2; the development set does not count (v2 was
  fitted on it). The 95% upper bound on the error rate among accepted cards is large (about 45% for 0 of 5).
- **New rule before freeze, replacing the 10-card check:** a human checks **every** accepted catalogue entry's
  extracted target against its card or metadata. Any mismatch drops that table, with the reason recorded. The check
  can only remove tables, never add one or change a target. Its verdicts are committed before any download or score.
- **Recall among readable cards is about 25%** (v2 5 of 20 in test 2; v1 3 of 20 in test 1). Supply is smaller than
  listing counts suggest. The yield probe and the §6 re-estimate use this recall for Hugging Face and report Kaggle
  yield measured the same way. If §6 is out of reach, that is reported plainly; neither the rule nor the extractor is
  adjusted.

**Why it abstains (reading of the 15 misses, not a revision):** the cards state the target in prose that names the
quantity rather than the column (e.g. "predicting insurance charges", "churn prediction dataset … the column is called
Churn"), or with `label`, which is not a cue. Supply from documented cards is therefore a fraction of the readable ones.

| # | Card | Human | v2 | Verdict | Matched by |
|---|---|---|---|---|---|
| 1 | `lihicarmeli/lihi_caremeli.life_expectancy_who_eda` | `Life expectancy` | `Life expectancy` | correct | cue: The target variable is Life expectancy |
| 2 | `josh23415612/cfb-boiler-synthetic-fault-dataset` | `fault_label` | — | abstain | v2_none |
| 3 | `zaai-ai/time_series_datasets` | `visits` | — | abstain | v2_none |
| 4 | `neuralsorcerer/geographic-product-demand` | `Sales Revenue` | — | abstain | v2_none |
| 5 | `ivanovaml/CHOP_inhibitors_SMILES_13C_NMR_spectrosopy_extensive` | `target` | `target` | correct | structured |
| 6 | `ZycckZ/HandGesture_LandmarkCoordinates_Skeleton` | `label` | — | abstain | v2_none |
| 7 | `kridu/credit-scoring-training-dataset` | `target` | `target` | correct | structured |
| 8 | `psabino/precios_de_viviendas_madrid` | `precio` | — | abstain | v2_none |
| 9 | `kokul/bank-marketing-propensity` | `y` | — | abstain | v2_none |
| 10 | `0tizm0/video-games` | `Global_Sales` | — | abstain | v2_none |
| 11 | `bisectgroup/Leak-CURBER-kcat` | `log10_value` | `log10_value` | correct | table role: / log10_value / double / Target: log10 of value. / |
| 12 | `oowens/TMDB-box-office` | `revenue` | — | abstain | v2_none |
| 13 | `adegoke655/Insurance` | `charges` | — | abstain | v2_none |
| 14 | `momentarek1/hotel_booking_data` | `is_canceled` | — | abstain | v2_none |
| 15 | `AGRARIAN/vineyards-yield-dataset` | `TCH` | — | abstain | v2_none |
| 16 | `Yuvalos/stroke-prediction-eda-yuval-malka` | `stroke` | — | abstain | v2_none |
| 17 | `zect7/Russian_apartment_price` | `real_price` | `real_price` | correct | cue: Target variable: real_price  |
| 18 | `We-Bears/Individual-Carbon-Footprint-Calculation` | `CarbonEmission` | — | abstain | v2_none |
| 19 | `tanviv27/churn-prediction` | `Churn` | — | abstain | v2_none |
| 20 | `Samarth-27/Crop-Recommendation-Parameters` | `label` | — | abstain | v2_none |

## 3. Eligibility

**Licence allow-list** (§10 Q1):
- CC0-1.0, PDDL;
- CC-BY-2.0/3.0/4.0, ODC-BY;
- MIT, Apache-2.0, BSD-3-Clause;
- CC-BY-SA-3.0/4.0, ODbL.

These are excluded:
- non-commercial licences (NC), "other", "unknown" and missing licences;
- gated datasets;
- Kaggle competition data.

**One data file.** After README, licence and metadata files are removed, the dataset must hold **exactly one** data
file (csv, tsv or parquet). Otherwise it is ineligible. Kaggle datasets often hold several files.

**Task and data rules** (as vs_autogluon_v1/v2):
- a single table, 2–500 features, at most 20M cells, 100–100,000 rows;
- classification: 2–30 classes, at least 20 rows in the smallest class;
- regression: a numeric target with more than 20 distinct values;
- one table per name family, and one per rows × features shape.

**One table per author** (reviewer, 2026-11-18). At most one table per Hugging Face author, Kaggle owner or UCI
donor (or per repackager family) in the whole catalogue: the first in draw order. One repackager cannot supply a quota
(12,860 of about 15,900 Hugging Face entries that pass the listing checks come from one account).

**No derived siblings** (objection 3). If two catalogue entries come from the same publisher family (the same owner
and a name stem after normalisation), or one is a subset of the other (rows or columns), only the earliest by the
draw order can enter. The later one is dropped when drawn.

**Time-series exclusion, mechanical** (objection 5). A candidate is ineligible if either holds:

- **(a)** its tags or description match
  `(?i)\b(time[\s-]?series|forecast(?:ing)?|panel\s+data|per\s+(?:day|hour|minute)|daily\s+(?:prices|values)|tick\s+data)\b`;
- **(b)** after download, the file has a date or time column that is **strictly increasing over the row order** and
  is the only key (unique per row).

**A date column alone is not a reason.** Bike Sharing-style tables have dates and stay eligible; the date
preparation handles them.

**Also excluded:**
- molecules, images or audio given as raw strings or arrays;
- simulations tagged as synthetic;
- benchmark subsamples;
- anything named `test`.

## 4. Unseen and copy audit (objection 3)

A candidate is excluded if any of these matches.

**v2 §2's four sources:**
- `gpu_unseen.used()`;
- every `did` in `docs/research/*.json`;
- every `artifacts/research_runs/*/dev_<did>`;
- the local OpenML cache.

**The whole OpenML catalogue.** The listing `/api/v1/json/data/list` (every dataset, about 5 MB) is downloaded once
and frozen with the catalogue. It includes NumberOfInstances and NumberOfFeatures. Two tests run against all of it:

- **Name.** Normalised-name containment, or the same name family, is a COPY.
- **Shape.**
  - The same rows (±0) and columns (±1, for a dropped ID or target) as **any** OpenML dataset means that dataset's
    feature list is fetched (metadata only).
  - At least 60% shared named columns is a COPY.
  - A shape match with fewer shared names is a REVIEW: renamed copies are the main risk for re-uploaded Kaggle
    tables.

**Siblings.** The §3 derived-sibling rule applies inside the catalogue.

As in v2, **any COPY or REVIEW flag drops the candidate.** The audit extends the registered two-tier check
(`gen_suite.audit`); the extension is code, committed with the registration.

## 5. Strata, quotas, folds

| Stratum | Rows | Tasks (binary / multiclass / regression) | Outer folds |
|---|---|---|---|
| S | 100–999 | 6 (2 / 2 / 2) | seeded 5-fold, folds 0–2 |
| M | 1,000–9,999 | 15 (5 / 4 / 6) | seeded 10-fold, folds 0–2 |
| L | 10,000–100,000 | 15 (5 / 4 / 6) | seeded 10-fold, folds 0–2 |

That is 36 tables. The seed is new, one not used before, recorded at registration.

**Folds** (objection 6). This is the v2 scheme unchanged: v2 §2 also used seeded 5-fold for S and 10-fold for M and L,
folds 0–2. Training sets are 80% (S) and 90% (M, L) of the rows, as in v2, so results compare across the two sets.

**Shortfall:** reported. No redraw, no fill from other strata, no relaxed rules.

## 6. Stop rule (objection 7)

After the audit, the sealed set must hold **at least 24 tables in total**, including:
- **at least 12 regression tables**;
- **at least 8 tables in each of M and L**.

Otherwise the work stops and is reported. Nothing is filled by relaxing the rules, and the owner decides what
happens next.

Any later claim registration states its own statistics (Wilcoxon over tasks, Holm correction, a per-stratum rule).
**This registration fixes now that a stratum with fewer than 8 tables is reported descriptively only.**

**The set is void if:**
- any cell (Vixana or competitor) runs on a catalogue table before the seal;
- the catalogue, the rulings or the manifest change after their sha is recorded.

## 7. Known limits, stated in any paper that uses the set (objections 2 and 10)

**Popularity bias.** The catalogue is an enumeration of public Hugging Face, Kaggle and UCI tabular sets. Popular
sets are more likely to have appeared in someone's model portfolio or pretraining data.

**Foundation-model overlap.**
- Kumo-Tabular and TabICL are pretrained on synthetic data.
- Overlap with models pretrained on real tables (TabDPT- and Mitra-type) cannot be excluded for Hugging Face and
  Kaggle tables. The OpenML copy audit does not cover it.
- AutoGluon's portfolio was meta-learned on OpenML; the audit lowers that risk but does not remove it.

**No large-table claim.** No table has more than 100,000 rows.

**Documentation bias** (reviewer, 2026-11-18). A Hugging Face or Kaggle table enters only if its card states the
target in a form the extractor reads. This favours documented, cleaner tables.

## 8. What the set is for, and the cost

**First use:** E1's registered fresh check, the learned budget policy against frozen V5.7.1.

E1 is changed per the reviewer:
- consistency is measured only on budget-bound tables (C0 wall at least 0.8 × the budget);
- its baseline is fixed after budget_fill_v1 decides;
- it pre-registers a minimum share of non-default picks;
- it says honestly that a pass is about a coin flip.

**Then the paper benchmark:**
- frozen V5.7.1 and G-final;
- AutoGluon 1.6.3, FLAML 2.7.0, H2O 3.46, LightAutoML 0.4.2 and MLJAR 1.3.2;
- at 60 s and 300 s, with 1 h on a pre-registered subset.

Each use has its own registration.

**Cost:**

| Work | Size | Time |
|---|---|---|
| Building the set | catalogue, extractor test, audit code | about 2–3 days of agent work; the draw and downloads about 1–3 h with nothing else running; no cells |
| 60 s and 300 s, all CPU systems | 1,296 cells | about 90 lane-hours, about 30 h on 3 lanes |
| G-final on the single GPU lane | 216 cells | about 12 h |
| 1 h subset (about 10 tables, fold 0, 4–5 systems, one memory cap for every system) | — | about 50–75 lane-hours |
| E1 sweep on the design tables | 1,160 cells | about 61 lane-hours, about 20 h on 3 lanes |

Three lanes need 10.5 GiB free. A cap of at least 6 GiB per cell for the 1 h subset (reviewer's suggestion) means 2
lanes and the owner freeing memory.

## 9. Seal record

(empty until the freeze and the draw)

## 10. Questions for the owner

The reviewer's recommendation is in brackets.

- **Q1. Licence list.** Accept the §3 allow-list, including share-alike, and exclude NC, other and unknown?
  [accept]
- **Q2. Size.** 36 tables (6 / 15 / 15)? [yes]
- **Q3. Row cap.** Keep 100k, with no large-table claim? [keep]
- **Q4. The 1 h subset.** About 10 tables, fold 0, 4–5 systems, the same memory cap of at least 6 GiB for every
  system? This needs you to free memory. [yes]
- **Q5. Kaggle.** Will you create a Kaggle API token and save it as `~/.kaggle/kaggle.json`?
  - Without it the catalogue may fail §6.
  - The downloader reads the token as the Kaggle CLI does; the agent never reads, prints or stores its content.
  - Accepting any terms is yours.

  [yes]

**Owner answers (2026-11-17, given directly):**
- **Q1:** accept the §3 allow-list, share-alike included.
- **Q2 and Q3:** 36 tables (6 / 15 / 15), 100k-row cap, no large-table claim.
- **Q4:** yes to the 1 h subset (about 10 tables, fold 0, 4–5 systems, one memory cap of at least 6 GiB). The owner
  frees memory before it runs.
- **Q5:** "later". The Kaggle token is not there yet. The catalogue and extractor work can start on Hugging Face and
  UCI. **The catalogue is not frozen until the owner has either added the token or chosen to go without Kaggle**,
  because which sources are enumerated changes the draw.

## 11. Reviewer objections (2026-11-17) and where each is fixed

| # | Objection | Where |
|---|---|---|
| 1 | Pin every entry and every downloaded file; licence at the pinned revision; exclude gated datasets | §2.1, §2.4, §3 |
| 2 | A full, ordered enumeration, not the first 1,000 results; state the popularity bias | §2.1, §7 |
| 3 | Shape audit against the whole OpenML listing; feature lists for every shape match; drop derived siblings | §3, §4 |
| 4 | A frozen target regex with a structured-field preference; test on 20 datasets; ambiguous = ineligible; removal-only rulings with reasons | §2.2, §2.3 |
| 5 | A mechanical time-series rule; a date column alone is not a reason | §3 |
| 6 | Fold scheme. **Premise check:** the draft already used v2's scheme (S 5-fold, M/L 10-fold, folds 0–2); now stated explicitly | §5 |
| 7 | Stronger stop rule (≥24 tables, ≥12 regression, ≥8 in each of M and L); strata under 8 tables descriptive only | §6 |
| 8 | Quotas 6 / 15 / 15, no redraw: kept | §5 |
| 9 | The Kaggle token is owner-side, never read by the agent; competition data excluded | §3, §10 Q5 |
| 10 | Foundation-model pretraining overlap stated | §7 |

**Second review (2026-11-17).** The reviewer accepted revision 2 (objection 6 withdrawn) and asked for four small
fixes, all made:

| # | Fix | Where |
|---|---|---|
| a | A procedure for matching a capture to a column (strip punctuation, exact match, else the longest prefix column) | §2.2 |
| b | The extractor test set drawn from Kaggle and Hugging Face datasets outside the catalogue, with the confusion table recorded before the freeze | §2.2 |
| c | Exactly one data file per dataset | §3 |
| d | Pages stored in arrival order, then re-sorted locally by ref (the Kaggle CLI cannot sort) | §2.1 |

**What comes next:**
1. The owner answers §10.
2. The extractor test result is recorded.
3. Registration.
4. The reviewer checks the registration text and the code identity before any table file is downloaded.
