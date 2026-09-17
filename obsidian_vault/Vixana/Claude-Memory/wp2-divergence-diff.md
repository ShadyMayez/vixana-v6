---
name: wp2-divergence-diff
description: WP2 custody spec-vs-runtime divergence diff — the custody layer is test-only scaffolding the pipeline bypasses
metadata: 
  node_type: memory
  type: project
  originSessionId: cf4529d8-43be-470f-a965-57c51b53855c
---

# WP2 custody divergence diff — 2026-08-09 (read-only, verified from bytes)

## STATUS: steps 1–3 landed ✅ · steps 4–5 open
`807eec0` seam · `5aba74c` content commitments · **`cc82aef` transaction key**

**Step 3 — `(study_digest, event_type)`.** Both fields added to `TerminalEvalRequest` and both
participate in `compute_request_key()`; `event_type` constrained to exactly
`{CONFIRMATION_EVAL, TERMINAL_EVAL}`, anything else fails closed with
`UnsupportedTerminalEvalEventTypeError`. Proven by varying each alone:
`event_type` `67c39f75`→`d31c359c`, `study_digest` `67c39f75`→`56daaaac` — a declared-but-inert
field would have been caught, not credited.
`has_been_evaluated()` deliberately untouched (verified: no diff hunk reaches it).
Attack suite **5 repelled / 2 BREACH → 6 repelled / 1 BREACH**; C6 flipped **and exercised**.
C10's fixture did **not** expire, so the remaining breach is real rather than stale.
Gate `14 failed / 780 passed / 1 skipped / 2 deselected`, 11m35s; passed 772→780 = the 8 new tests.

⛔ **Step 3 closes the transaction key. It does NOT close T-006's second half** — a denial still
consumes the one-shot entitlement; `has_been_evaluated()` still ignores `outcome`. Open, owned by
WP9. **THE ATTRIBUTION CEILING DOES NOT MOVE.**

Remaining: **C10** (WP9) is the only BREACH. Six NOT_IMPLEMENTED — CONTROL, C1, C2, C5 (step 4:
custodian-issued `StudyAuthorization`), C7, C8 (step 5: `BIND_*`).

## (superseded) STATUS: step 1 wired ✅ · step 2 landed ✅ (`5aba74c`)
**Step 2 — content-bound commitments.** All four content-blind defects replaced with row-content
SHA-256 commitments excluding the row-ID column; `PartitionOverlapViolation` now exists
(`split_policy.py:52`) and is raised fail-closed (`:325`).
Attack suite **2 repelled / 5 BREACH → 5 repelled / 2 BREACH**; C3, C4, C4b all flipped.
Remaining breaches are known and out of scope: **C6** transaction key (step 3), **C10** T-006 (WP9).
Gate `14 failed / 772 passed / 1 skipped / 2 deselected`, 11m38s, failing set identical.
Scaffolding removed in the safe order (route → remove exclusion → confirm on merit).

**C9b interrogated, not accepted:** it passes *because the exclusion was removed*, verified — and
`split_policy` **still has no production importer**, so the three-way split remains unwired.

⛔ **STEP 2 GAVE THE SEAM SOMETHING REAL TO CARRY. IT DID NOT MAKE THE DEFAULT BRANCH PRODUCE
1,780 / 445 / 556.** `disable_internal_holdout` still defaults to `True`.
**THE ATTRIBUTION CEILING DOES NOT MOVE.**

### Two attack-suite errors worth remembering (both mine, not the implementation's)
1. **C4b's fixture was only valid against the broken implementation.** It used repeating feature
   values, so rows were content-identical; once the overlap check was correct it fired *before*
   `split_hash` was reached and the attack reported NOT_EXERCISED. **A correct fix can invalidate
   an attack's fixture** — without NOT_EXERCISED-as-failure this would have read as a pass.
2. **C9b's premise expired** when the exclusion was removed outright: asserting "no production
   importer of the excluded files" checks a condition that no longer exists. Attacks need
   maintaining as the thing they attack changes.

## STATUS 2026-08-09: WP0-AMEND-BIND-001 GATED ✅ · WP2 step 1 VERIFIED WIRED ✅
**A — WP0 amendment (own gate, own decision).** Clause **BL21-CLAUSE-26** added, including the
load-bearing paragraph verbatim (`FAIL` / `INCONCLUSIVE` / absent / unrecognised all fail closed;
only `PASS` satisfies). Verified independently from a fresh extract with `node` unavailable:
validator **exit 0, 293 `[OK]`** (was 284), **13/13** digests non-recursive, 14 files + 1 root dir,
no traversal/symlink/duplicates. Schemas untouched.
- **Archive `64c1969f3cb8e504de3f986085d9a061c2014a1dddc4625e204e2c57dde8d675`, 51,207 bytes.**
- Superseded `33fc95f6…` preserved at `wp0_v13_superseded_33fc95f6/`.
- **Digest lineage is now three deep: `ff6a22ad` (43,171) → `33fc95f6` (46,349) → `64c1969f` (51,207).**
- WP2 step 5 unblocked.

**B — WP2 step 1, the seam.** `backend/governance/custody.py`; all **four** production routes wired
(`v5_pipeline.py:250-274` both branches, `main.py:1370`, `stage1_preparation.py:459`,
`branch_executor.py:1356`). Diff is **routing-only**, +21/−22: every `test_size`, `random_state`,
`stratify` preserved; `GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=42)` moved into the
boundary unchanged.

**W2 verified independently, not from Codex's W3 self-report:** Claude planted a non-compliant
`train_test_split` in `backend/_claude_w2_probe.py` → the scanner **failed**; removed it → 5 passed.
The scanner excludes only `brain/v4` and `custody.py` itself — **not a hardcoded four-item
allow-list**, so new routes are caught.

**⚠️ Step 1 is the SEAM, not the FIX. The default branch still performs no partitioning at all.**
Do not read "step 1 complete" as "the pipeline now partitions correctly."

**Gate:** `14 failed / 772 passed / 1 skipped / 2 deselected` in **11m36s**. Failing set is
**identical** to the baseline's 16 minus the 2 deselected — zero new, zero missing. Passed
767 → 772 accounts exactly for the 5 seam tests. Caveat: the 2 deselected
(`test_all_dev_rows_used_in_nested_cv`, `test_full_v5_pipeline_fast_run`) were **already failing in
the baseline** and are nondeterministic — see T-010. Excluding them took the suite from
*unrunnable* (timed out at 55 min having done 47 of 784) to **11m36s**, which is itself evidence
for T-010's severity.

## ⛔ HEADLINE — the custody layer is TEST-ONLY SCAFFOLDING
`VERIFIED`. Every custody-adjacent module is imported **only by tests**, never by production code:
- `backend/brain/v5/capabilities.py` → imported by `tests/backend/test_production_loop_orchestrator.py:40`
  and `tests/backend/evidence_package_generator.py:22` only.
- `split_policy.generate_three_way_split` / `ThreeWaySplitResult` → imported by
  `tests/backend/test_v6_governance_core.py` only.
- `TerminalEvalLedger` (`terminal_eval_contracts.py:65`) → **zero production callers.**

### CORRECTION (2026-08-09, same session) — the default path is worse than "two-way split"
`disable_internal_holdout` **defaults to `True`** (`v5_pipeline.py:254`). On the default branch
(`:255-258`) `df_holdout = None` and **all** development rows go into nested CV: the pipeline
performs **no partitioning at all** — no holdout, no confirmation partition, no sealed terminal set.
The plain two-way `train_test_split` at `:265-271` is the **non-default** branch.

So the earlier phrasing "the pipeline carves its own two-way split" was too generous. Default
behaviour is not a weaker partition — it is **no partition**. The 1,780 / 445 / 556 three-way split
this architecture is built around is not what the pipeline does under any branch.
T-006's bug is in code the pipeline never reaches.

## Seam width (asked explicitly; matters for sizing)
The V5/V6 partition decision point is **one region**: `v5_pipeline.py:250-274` (two branches, the
default doing nothing). But there are **three other production split helpers** that could bypass
custody and must be gated or explicitly excluded:
- `backend/main.py:1370` `split_dataset()` (API layer, `:1393,1398`)
- `backend/brain/stage1_preparation.py:459` `split_stage1_dataset()` (`:492,497`)
- `backend/brain/branch_executor.py:1356` `_split()` (`:1378`)
Plus `backend/brain/v4/v4_pipeline.py:1518,1529` — **legacy V4, out of scope**.
`capabilities.py:130,134` and `split_policy.py:229,239` are inside the custody modules themselves
(destination, not seam).
Separately: **31 CV-splitter construction sites across 10 files** (`StratifiedKFold` etc., incl.
`stage1_data_council`, `stage2_model_council`, `stage3_advanced_lab`, `data_transforms`). Those are
**fold-level (P3 fold locality), a different control** from partition custody — folds operate
inside the search partition. Do not fold them into WP2.

### CORRECTION 2 — "out-of-path" is FALSE. All three secondary helpers have live production callers.
Checked, not assumed:
- `split_dataset()` ← `backend/main.py:2894` (API layer)
- `split_stage1_dataset()` ← `backend/brain/stage1_preparation.py:145`
- `BranchExecutor._split()` ← `backend/brain/branch_executor.py:1190` **and**
  `backend/brain/controller.py:1292`; `BranchExecutor` is imported at `main.py:67` and used at `:968`

**Estimate: 4 live production partition routes, none excludable.** They bypass custody entirely
today. The exclusion I proposed would have been wrong — and a *comment* asserting it would have
decayed exactly the way import discipline decayed into WP1's A2. Each needs a real assertion.

**This makes WP2 "build and WIRE", not "harden".** Same mis-framing as WP1, one degree worse:
WP1's canonicalizer at least existed inside the validator; here the code sits in `backend/` and
nothing invokes it. A test-passing custody layer that production bypasses is *worse* than an
absent one, because the tests read as coverage.

## The four diffs, weakest-first

### 4 (weakest) — BIND_FINALIST / BIND_TERMINAL_ARTIFACT: `VERIFIED-ABSENT FROM THE SPEC ITSELF`
Zero occurrences in **all of `docs/v6_governance_wp0/`** and zero in `backend/`. The handoff brief
describes them as one-time transitions on an existing authorization, but **the frozen spec never
defines them.** This is not a runtime divergence — it is a hole in the frozen contract. WP0 froze
without ever specifying the control. Nothing to diff against; it must be specified first.

### 3 — StudyAuthorization: `VERIFIED-ABSENT` in runtime
Spec `vixana_baseline_2_1_normative_spec.md:12`: signed token "issued atomically by the system
authority"; "The caller CANNOT issue, clone, rename, or substitute an entitlement."
Runtime: `StudyAuthorization` → **0 files**. `authorization_id` appears only as a regex at
`backend/governance/identity.py:24` (WP1 schema validation, not custody). No custodian, no issuer,
no token, no reservation. `PartitionReservation`, `partition_hash` → 0 files.
There is no caller-minted entitlement because **there is no entitlement at all.**

Nearest analogue, and it IS caller-minted: `capabilities.py:20-44`
`TerminalEvaluationCapability(auth_key="terminal_evaluator_key_v5")` — any importer can construct
one, and `verify_capability()` returns `bool(self._capability_hash)`, i.e. **True for any non-empty
string**, so `auth_key` is decorative. Guard is `isinstance` only (`:62`).
Credit where due: the docstring (`:26-30`) states this honestly — "any code that can import this
class can construct an instance… an object-capability guard, NOT an unforgeable cryptographic
credential." Same shape as WP1's A2, and self-documented.

### 2 — Partition-use ledger keyed by row-set CONTENT hash: `VERIFIED` divergence, content-blind
Spec `normative_spec.md:43`: pairwise **row content hash** checks across search/confirmation/holdout;
any subset/superset/partial overlap → `PartitionOverlapViolation`. `invariants.yaml:84` likewise.
Runtime: `PartitionOverlapViolation` → **0 refs**. The analogue
`ThreeWaySplitResult.validate_disjoint` (`split_policy.py:171-180`) compares **row-ID sets**, not
content. `split_hash` (`:169`) is SHA-256 of sorted **row-ID assignments**. `policy_hash` (`:119`)
is `sha256(f"{strategy}_{target_col}_{len(df)}")` — **length-based and content-blind**.

**Answer to the posed question: yes — a relabelled partition reads as unused/disjoint.** Change
row IDs and duplicated content passes `validate_disjoint`; change dataset content while holding
strategy, target column and row count fixed and `policy_hash` is unchanged.

### 1 (most systemic) — `(study_digest, event_type)`: `VERIFIED-ABSENT`; T-006 is SYSTEMIC
Spec `normative_spec.md:25-26` (`UNUSED → RESERVED(study_digest, event_type) → CONSUMED_PROTECTED`),
`:129` composite primary key, `invariants.yaml:309`, and both receipt schemas require `event_type`
(`normative_schema_registry.md:411,496`).
Runtime: `study_digest` → **0 files**. `TerminalEvalRequest.compute_request_key`
(`terminal_eval_contracts.py:39-45`) hashes only
`{candidate_artifact_digest, manifest_digest, benchmark_protocol_digest}` — **neither
`study_digest` nor `event_type`.**

So T-006 understated it. The runtime did not merely drop the `outcome` dimension from
`has_been_evaluated`; **the transaction key itself omits `event_type` entirely.** Confirmation and
terminal would therefore share one key space — P0 risk *"Confirmation and terminal share a
transaction key"* is structurally present, currently latent only because no confirmation event is
wired. Divergence is **systemic, not isolated.**

## Labels
`VERIFIED` throughout (grep/read over repository bytes). No `REPORTED` or `UNKNOWN` items —
absence was checked by exhaustive symbol search across `backend/**/*.py` excluding `.venv312`.

See [[wp1-attack-findings]], [[tickets]], [[decisions]], [[wp0-audit]].
