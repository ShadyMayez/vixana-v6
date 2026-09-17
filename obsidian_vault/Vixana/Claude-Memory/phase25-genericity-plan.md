---
name: phase25-genericity-plan
description: "Phase 2.5 study-manifest generalization — approved plan, package order, and the ruling that the GitHub backup publishes the sealed rows."
metadata:
  node_type: memory
  type: project
---

# Phase 2.5 — study-manifest generalization (approved 2026-08-21)

Opened because the audit found the accuracy program hardcoded to exactly two studies.
**Runs BEFORE Phase 3**, so metric/threshold/calibration work does not add more `Drafted`-specific
surface. Phase 3 is STOPPED until 2.5 closes.

## The blockers it repairs (audit findings, file:symbol)
- `backend/brain/v5/v6_arms.py:177-186` `_committed_source_frame` — `if study == "v6_cls"` branch;
  `"Drafted"` + its admissible values are literals; **unknown study silently becomes REGRESSION**
- `v6_arms.py:37,86` `_STUDIES` closed tuple · `_CUSTODY_PATHS` 2-key dict
- `backend/runtime_paths.py:20-35` — `OperationalPaths` has exactly two dataset fields and a
  two-branch `study_source()`; **a third study is unrepresentable even via manifest** (first blocker)
- `backend/accuracy/validation_policy.py:222` — hard `Year`/`School` gate; `:42` `EXPECTED_TIME_ORDER`
  exact-equality; `:49-56` `SEEN_SCHOOL_EVIDENCE`; `:314` `search_rows: 1820`

## Package order
**0** backup → **A** study spec (two layers) → **B** `runtime_paths` → **C** `v6_arms` de-branching
(byte-identical frames for both existing studies) → **D** `validation_policy` → **E1+E2** proof.
C before D: D's column gate is meaningless while `v6_arms` still forces `Drafted`.

## Owner corrections that improved the design
1. **E needs TWO controls.** E1 (`group_key/time_key: null`) proves null semantics. **E2 —
   synthetic temporal/grouped study with `event_period`/`site_code` and a different ordering — is
   load-bearing**: a null-only fixture never exercises the temporal path, so a surviving `Year`/
   `School` dependency would sit UNTESTED and pass.
2. `target_normalization` = **closed typed vocabulary**, never executable code from JSON.
   Members: `null`, `binary_int_isin_0_1`. Literal dict → module function; no eval/exec/getattr.
3. **Two-layer source validation.** `load_study_spec()` = structure and paths ONLY, must not read
   the dataset. `validate_study_source()` = the explicit open.
   **Why: otherwise a future study-discovery loop enumerating `docs/studies/` would open every
   declared source as a side effect — including a sealed one.**

⇒ This caught a contradiction in MY OWN plan: my SS-8 ("target absent from source fails at load")
forced layer 1 to read the file. Relocated to SS-14, and paired with **SS-8a** (load succeeds when
the source is ABSENT) + **SS-8b** (capability probe: zero reads of `source_path` during load,
via a recording wrapper — NOT module replacement, the stdlib-aliasing trap that halted Codex).

## ⛔ RULING 2026-08-21 — the GitHub backup PUBLISHES the sealed rows
`test/nada test/train.csv` is **tracked** (3477 data rows) and holds all three partitions
including the **534 confirmation + 427 terminal rows WITH labels**, reachable from `b45d2b6`.

**It cannot be excluded:** removing it rewrites history → commit hashes change → the backup no
longer contains `b45d2b6` → the owner's own tree-equality acceptance condition fails by
construction. The choice is genuinely binary.

**Owner ruled: push everything to a private GitHub repo.** Surfaced before the fact and accepted
knowingly. This does NOT breach the protected-data rule — that rule governs **INFLUENCE** on
features/HPO/thresholds/calibration/ensembling/ranking, and a backup influences none. The consumed
V-6 entitlement stays consumed; copying bytes does not reset it.

> Private ≠ unpublished. GitHub stores and replicates; later deletion is not reliably retractable.

Related: [[phase2-precommitment]] · [[accuracy-runner-foundation]] · [[decisions]]

---

## Package 0 PASSED 2026-08-21 — backup verified by reconstruction

`ShadyMayez/Vixana` (private) **already existed** as this project's remote, already holding
`claude/quirky-wiles-0f77d6` at `08a9d63`. Pushed a single branch refspec: fast-forward
`08a9d63..b45d2b6`, 6 commits added, nothing deleted.

> ⛔ **`push --mirror` would have been DESTRUCTIVE.** The mirror had 4 refs and NO `main`, so
> mirroring would have DELETED remote `main`, `fresh_vixana_v6_clean`, and
> `claude/elegant-chandrasekhar-3ddf46`. Inspecting the target before pushing is what caught it.
> **Never `--mirror` to a repo you have not enumerated.**

Verified from a **fresh clone off GitHub**, against a tree hash frozen BEFORE the push:
`b45d2b6^{tree}` = `509536a5fd0048a454782d4bfe89c617cc64d924` ✓ · 261 commits ✓ · all 6 accuracy
commits ✓ · `/srv/vixana` clean with 0 remotes ✓.

**The sealed rows were already on GitHub** — `train.csv` predates `08a9d63`, held remotely since
2026-08-19. The authorized publication had already happened; this push added no new exposure.

**Correction to my own reporting:** I said `main` would stay at 31 dirty files; it is 32, because
the Obsidian vault lives INSIDE the main checkout, so my own memory writes appear there. No code,
no index, no commit.

## Package A ACCEPTED — study spec, two layers (additive, 5 new files, 0 tracked files modified)

| verified from bytes | result |
|---|---|
| figures re-derived independently | `v6_cls` 3477/1820 · `v6_reg` 14400/5916 — all four MATCH |
| **layer 1 never reads the source** | **my own recording-wrapper probe: 0 dataset reads during `load_study_spec()`** |
| equivalence vs `v6_arms` | `Drafted` / `yield_grams`, source + custody paths resolve identically |
| **normalization behavioral equality** | `_binary_int_isin_0_1` vs the `v6_arms` inline code → **2781 rows, identical dtype, values AND index** |
| non-executable vocabulary | 7 payloads refused incl. a live `Path.touch()`; **sentinel never created** |

`_NORMALIZATIONS` is a literal dict → module-level function. No eval/exec/getattr/import-by-name.

### New finding — the digest discrepancy is NOT v6_cls-only
Raw-source SHA-256 ≠ custody `dataset_sha256` for **BOTH** studies:
`v6_cls` `73b6f9de…` vs `b84799fd…` · `v6_reg` `06815015…` vs `c83fb84d…`.
The existing ticket recorded it for v6_cls only. Both values are now retained verbatim and
source-labelled; the raw-source value binds validation because `validate_study_source()` hashes the
declared `source_path`. **Still UNRESOLVED_OUT_OF_SCOPE — not to be "fixed" inside Phase 2.5.**

**Codex caught its own wrong figure** (`yield_grams` distinct = 14,263, not the 1,320 it had
asserted in its blueprint) because I required derivation from bytes rather than transcription.

## Package A gate CLEAN `c20f02c` — 14 failed / **1038 passed** (988 + exactly 50 new) / 0 new / 0 fixed

## ⛔ Package B — THE DEFECT MY PROBE FOUND AND THE TEST SUITE DID NOT

`recorded_evidence` was a **REQUIRED** manifest field. It exists ONLY because v6_cls and v6_reg each
carry TWO disagreeing whole-dataset digests — a v6-specific historical accident. A genuinely new
dataset has ONE digest and nothing to reconcile, so the schema **forced every future study to invent
a second digest it does not have**. That is exactly the hardcoding Phase 2.5 exists to remove.

**Why RP-3 passed anyway — the lesson.** Codex's "third study" fixture *included* `recorded_evidence`
(test line 69). The fixture was shaped to satisfy the schema rather than to represent a real new
dataset, so RP-3 proved only that the schema accepts a **v6-shaped** manifest. Both existing studies
carry the discrepancy, so **no existing test could expose this**.

> **Rule 0-SHAPE: a genericity fixture built to satisfy the schema tests the schema against itself.
> The new-dataset fixture must be written from what a NEW dataset would plausibly have — then
> whatever the schema demands beyond that IS the finding.**

Found by running an independent probe with a genuinely foreign study
(`outcome` / `site_code` / `event_period`, one digest), **not** by reading the diff.

### Also caught in the same review — circular pinning
Codex proposed pinning RP-1/RP-2/RP-8's expected paths **by reading the manifests under test**.
A test that reads its expectation from the artifact under test cannot detect that artifact being
wrong. Corrected to literal strings verified externally before the package existed.

### Fix
`recorded_evidence` optional (absent or null); `binding_expectation` stays required; both v6
manifests keep their recorded second digest and `UNRESOLVED_OUT_OF_SCOPE`. RP-3 rebuilt without
`recorded_evidence`; RP-9 (binding-only validates) and RP-10 (missing binding fails closed) added.

**Verified by re-running the probe that found it:** third study resolves, loads and
`validate_study_source` returns 20 rows; `v6_cls`/`v6_reg` unchanged.

### Minor robustness observation (ticket, not a blocker)
Any non-manifest `.json` dropped in `docs/studies/` breaks ALL study resolution — the duplicate-ID
scan treats every file there as a manifest. It fails **closed**, so the direction is safe, but a
stray custody file or editor backup halts the registry.

## ⛔ Package B `733ad08` — GATE NOT CLEAN. 11 NEW errors. My ACCEPT was premature.

`14 failed / 1038 passed / 3 skipped / 2 deselected / **11 errors**`, job `591140c2…`,
`exit_code`=1, HEAD match ✓, source digest stable ✓. By `failure_ids.txt`: **25 = 14 baseline + 11
NEW**, 0 fixed.

**I accepted Package B on focused tests (10 + 51 passing) and my own probes. The FULL GATE is what
caught it.** Package A's gate at `c20f02c` had **0** errors, so B introduced these.

### Root cause — a binding I had already audited and did not connect
`backend/runtime_paths.py` is listed in **`_HARNESS_SOURCES`** (`phase0_harness.py:34-43`, alongside
`v6_arms.py`, `operational_paths.json`, `active_path_policy.py`, `split_policy.py`, `v4_gateway.py`).
Package B modified it ⇒ the Phase 0 harness receipt no longer matches the bound source tree ⇒
`HarnessBindingError: stored harness receipt does not match the current bound harness` ⇒ all 11
`test_phase0_harness_receipt.py` tests ERROR at fixture setup.

**Precedent already in the log:** `a323fdb` re-minted this same receipt, "only `code_revision`
changed." The receipt must be re-minted whenever a `_HARNESS_SOURCES` file changes. Package A did
not trip it because it only ADDED files that are not bound.

### The arithmetic reconciles EXACTLY — nothing else moved
`1038 (A) + 10 registry + 1 study_spec net − 11 now-erroring = 1038`. The flat pass count was the
tell: it should have risen, and it didn't.

### ⛔ PREDICTION FOR PACKAGE C
`backend/brain/v5/v6_arms.py` **is also in `_HARNESS_SOURCES`**. Package C rewrites it, so it WILL
trip the same failure. **Card C with the receipt re-mint included in the package**, not discovered
by its gate.

### SEPARATE DEFECT found while diagnosing — false signal, ticket it
`_require_accepted_base()` runs `git merge-base --is-ancestor 454c231 HEAD` and treats a **non-zero
exit as "not an ancestor."** Run outside a `safe.directory` context git exits **128** on dubious
ownership, and the harness reports *"accepted base revision … is not an ancestor of this tree"* —
which is FALSE. `454c231` demonstrably IS an ancestor.

> **A check that cannot distinguish "the tool failed" from "the answer is no" will one day report a
> confident falsehood.** Same family as 0-BLIND. Must fail with a DISTINCT named reason on
> non-zero git exit.

Related: [[decisions]] · [[tickets]]

## Package B CLOSED — `733ad08` + re-mint `f76bf21`, gate CLEAN
`14 failed / **1049 passed** / 0 errors / 0 new / 0 fixed`, digest stable. 1038 + 11 receipt tests
restored = 1049, exactly as predicted before the run.

**Re-mint discipline (I was both implementer and reviewer here — Codex unavailable):** dry-run diff
BEFORE writing predicted exactly 3 changed fields; `git diff` then showed exactly 3 lines. Claim
mechanical, not eyeballed.

**The false-signal defect confirmed itself in my face:** my first re-mint failed with
*"accepted base revision 454c231 is not an ancestor"* — a falsehood. `GIT_CONFIG_COUNT` env
injection of `safe.directory` (transient, no config file touched) made it pass instantly.
⇒ `_require_accepted_base()` cannot distinguish *git failed* from *the answer is no*.
**Left UNFIXED deliberately** — changing a governance check while acting as both implementer and
reviewer is exactly what needs a second pair of eyes. Ticketed for Codex.

> **When Claude implements AND reviews, the split's protection is gone. Compensate: predict the diff
> before writing it, gate before asserting, and refuse the adjacent "small fix".**

## Package C PRE-COMMITMENT — frozen 2026-08-21 BEFORE any edit to `v6_arms.py`
Byte-level acceptance. C de-branches `_committed_source_frame`; these MUST NOT move.

| study | target | frame rows/cols | frame digest | search rows | search digest |
|---|---|---|---|---|---|
| `v6_cls` | `Drafted` | 2781 / 17 | `563def873e75bdeb…` | 1820 | `72f8b6bfb841fc4d…` |
| `v6_reg` | `yield_grams` | 14400 / 10 | `5f65ceb375f9cc04…` | 5916 | `0effde6124160683…` |

Full digests:
- v6_cls frame  `563def873e75bdeb2b71f7a85d85938d3f8116a92053f9c5b6415da2dc761051`
- v6_cls search `72f8b6bfb841fc4dd77018d1666309c6cf618d8722bf911f16ff78cedc207454`
- v6_reg frame  `5f65ceb375f9cc04fddd2dfde07148f8478b7a447cba99c791dfa375bd8c1b36`
- v6_reg search `0effde612416068dadb37a553d5e413a2d6880ecfce869e03a8cca91e00faf17`

(`sha256` over `pd.util.hash_pandas_object(frame, index=True)`.)
⚠ `v6_arms.py` is in `_HARNESS_SOURCES` ⇒ **C must include the receipt re-mint**, discovered in B.

## Package C CLOSED `3705652` — gate CLEAN, `14 failed / 1063 passed / 0 errors / 0 new / 0 fixed`

The silent-regression fallback is GONE. `_committed_source_frame`'s `if study == "v6_cls" / else`
is spec-driven; `_CUSTODY_PATHS`, `_CLASSIFICATION_SOURCE`, `_REGRESSION_SOURCE` and the closed
`_STUDIES` tuple are removed. **Byte-level equivalence held for both studies** (frozen pre-edit,
asserted as literals).

### ⛔ The V-6 cohort is NOT dynamised — deliberate
`_STUDIES = ("v6_cls","v6_reg")` is ALSO in `isolated_scorer`, `v6_confirmation`,
`v7b_deliberation`, `v7_ablation`, `v6_arms_frozen`. Those record the cohort **as frozen** and the
entitlement **as consumed**. Manifest-driving them would let a new manifest **retroactively change
what V-6 was**. They stay literal; test C-9 asserts it.

### ⛔ I COMMITTED THE SAME DEFECT I HAD JUST CAUGHT IN CODEX
My C-7 compared `_STUDIES` to `available_studies(REPO)` — both `("v6_cls","v6_reg")` whether derived
or hardcoded — so it **passed before any implementation existed**. Identical to Codex's RP-3, one
package later, by me. ⇒ **0-SHAPE is not a Codex failure mode, it is a reviewer failure mode.**
Any test asserting genericity MUST use an entity the current system does not already contain.

### Circularity again — SS-1/SS-2
They used `v6_arms._CLASSIFICATION_SOURCE` as the external reference. Once `v6_arms` became
manifest-driven, that compares the manifest to itself. Repointed to path literals.
**When a module becomes config-driven, every test that used its constants as ground truth silently
becomes circular.** Re-anchor them at the same commit.

### Custody-fixture trap (cost ~4 debug cycles)
`indexed.loc[label]` and `iterrows()` render mixed-dtype values differently, and
`row_content_binding` digests the **string rendering** — so the two access paths give different
digests for the SAME row. Building custody fixtures requires mirroring the verifier's access
pattern exactly (`.loc[list(ids)]` then `.iterrows()`).

## Package D PRE-COMMITMENT — frozen 2026-08-21 before editing `validation_policy.py`
The policy/receipt BYTE digests WILL change (the manifest gains fields, evidence moves out of
engine code). What must NOT change is the **fold assignment itself**:

| artifact | folds | role-tuples | **role-assignment digest (must hold)** |
|---|---|---|---|
| temporal primary | 6 | 10920 | `73401e67a56c8c05cefa782904025a53e35f3b66f041377ce127f66d01b2f65c` |
| school robustness | 6 | 10920 | `ae74845cc2dba63b6aa680077a5a51fd20ffe0bfb0a641b0e28fc9fa7a87dee4` |

(sha256 over sorted `(fold_index, row_id, role)` tuples — independent of serialization.)

Pre-edit artifact bytes: policy `d404585c…` · primary `cb8428f0…` · robustness `b57b2160…` ·
mutation `1ae84d8a…`. Expected to change; the role digests are the invariant.

## Packages D, D2, E — gates CLEAN. Phase 2.5 is **NOT** complete.
`7a6ec36` D (1063 passed) · `a8f7267` D2+E (**1066 passed**), 0 errors / 0 new / 0 fixed throughout.

**D2 was a hole in the plan.** A–D never covered `backend/accuracy/measurement.py`: Phase 1's
loader had `"v6_cls"` in five call sites plus a literal custody path, and `phase0_harness` chose its
splitter by `study == "v6_cls"` — making the splitter a property of one study's NAME, not its TASK.
So E could never have passed as specified. Found by checking BEFORE building E, not by A–D.

**E1/E2 pass.** E2 (`event_period`/`site_code`, domain 2101–2104) is load-bearing; E1 alone can
never detect a `Year`/`School` dependency because with null keys those paths never execute.

### ⛔ REMAINING BLOCKING_HARDCODE — the silent-regression fallback SURVIVES in the MODELLING path
`v6_arms.py` still branches on `study == "v6_cls"` with an implicit `else` → regression in:
`_estimator:410` · `_fold_assignment:432` · `_metric_score:440` · `_baseline_out_of_fold:494` ·
`_fit_search_candidate:639-640`.

And `phase0_run.py:120` iterates `v6_arms._STUDIES` — **now dynamic** — calling
`run_development_arm`. A third manifest therefore gets classified as a regression study, silently.

> **Package C removed the fallback from data LOADING. It survives in MODELLING. My E1/E2 proof
> exercised the loader, so it was NARROWER than the claim it appeared to support — a genericity
> proof only covers the code path it actually calls.**

Fix = branch on `task_type` from the manifest. Deferred as **Package F** because those functions are
the V-6 arm execution path (frozen-evidence adjacent) — an owner call, not mine.

### Still open, deliberately unfixed while acting as my own reviewer
- `_require_accepted_base()` false signal: non-zero `git` exit read as "not an ancestor"
- three `build_study_validation_policy("v6_cls")` back-compat defaults + `study_id="v6_cls"` default

## Package F PRE-COMMITMENT — frozen 2026-08-21 before editing the modelling path
`run_development_arm(arm="A_deterministic", study=…)` must be byte-identical after de-branching:

| study | candidate_digest | finalist_digest | fit_evidence_digest | n |
|---|---|---|---|---|
| `v6_cls` | `7fc5ee4cf3a43092…` | `82ed8ee5ca798eb5…` | `ee5b7684e122f2f2…` | 1820 |
| `v6_reg` | `56b8bdd885ee853c…` | `c4a6f0f121b14bc9…` | `c13664db750ea1b9…` | 5916 |

identity: v6_cls `4e7aa955e1646da6…` · v6_reg `427effbe8d463757…` · protected_rows 0 for both.

## Package F CLOSED `b76403a` — gate CLEAN `14 failed / 1071 passed / 0 errors / 0 new / 0 fixed`

**PHASE 2.5 COMPLETE.** The silent-regression fallback is gone from BOTH loading and modelling.
`_estimator` · `_fold_assignment` · `_metric_score` · `_baseline_out_of_fold` ·
`_fit_search_candidate` now resolve through `_task_type()`/`_is_classification()` off the manifest.

**Byte-equivalence held** — 12/12 digests, frozen by running `run_development_arm` BEFORE the edit:
v6_cls `7fc5ee4c/82ed8ee5/ee5b7684` n=1820 · v6_reg `56b8bdd8/c4a6f0f1/c13664db` n=5916.

### ⛔ THE RECEIPT CAUGHT WHAT I WOULD HAVE ASSERTED WRONGLY
Re-mint changed **FOUR** fields, not the three every prior package changed. The extra:
`components.split_and_fold_identities.fold_metric_ast_digest` — an **AST digest bound over the fold
and metric functions specifically**, independent of the source-tree digest. It fired because those
two bodies changed; F is the only package where modelling logic actually moved.

> **Had I asserted "three fields, as always" from four packages of precedent, I would have been
> wrong. A pattern observed N times is not an invariant. Re-derive the prediction each time — the
> dry-run diff is what made this visible BEFORE writing.**

### Final audit answer
`grep 'study == "'` over the runtime → **zero** behaviour-branching study literals.
11 remaining `"v6_cls"` occurrences are back-compat defaults, dict keys and docstrings —
PORTABILITY_DEBT, not BLOCKING_HARDCODE.

### Still open for Codex (I declined both while acting as my own reviewer)
1. `_require_accepted_base()` reads a non-zero `git` exit as "not an ancestor" → confident falsehood
2. four `"v6_cls"` back-compat defaults in `validation_policy` / `measurement`
