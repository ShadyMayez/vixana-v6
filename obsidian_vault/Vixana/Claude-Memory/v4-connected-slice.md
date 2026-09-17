---
name: v4-connected-slice
description: "V-4 LANDED (c4b7867) — connected six-role slice on the real local model; gate byte-identical to baseline"
metadata:
  node_type: memory
  type: project
  originSessionId: f34d1f46-13a5-46e5-804f-380a1dfd3e79
---

# V-4 ✅ LANDED `c4b7867` · V-5 ✅ LANDED `b0436e3` · **V-6 OPEN, BLOCKED** (2026-08-13)

## ⛔ V-6 BLOCKED — Codex usage limit exhausted until 2026-08-18 06:31
The implementer channel is unavailable for five days. Under **0ap/0aq Claude does not implement what
it verifies**, and the remaining V-6 work is implementation: `v6_arms.py` binding verification, then
eight development runs. **No protected data has been read. No entitlement consumed.**

### V-6 state at block — every prerequisite so far PASSES
```
custody      V6-CLS 1820/534/427/0 · V6-REG 5916/364/576/7544 — both clear committed minima
isolated scorer  12/12  (I-F catches a second entitlement, I-K catches fitting — mutation-proved)
fairness          9/9   dry-run: eight deliveries set-equal to custody, zero protected rows
vocabulary        8/8   · V-5 split-policy 10/10 · V-4 class 1 12/12
Arm D        FLAML 2.6.0 — probe order AutoGluon/H2O absent; verified both tasks; NOT a stub
budgets      A/D exactly 0 generative · B/C max 60 · per-dimension caps, non-transferable
```

### The one open item — `v6_arms.py` binding verification
Codex built it (uncommitted, 9/9 fairness) and halted on a real gap: **the custody row-ids are
defined over a normalized frame whose id→raw-row mapping I never shipped.** Authorized
normalization: `Drafted in {0,1,0.0,1.0}` → cast int → `_row_id=f"r{i}"` in original order — the
committed exclusion rule, not a new decision.

⛔ **The canonicalization is now recorded in `docs/v6/v6_binding_canonicalization.md` (`3a75f91`),
reproduced 1820/1820.** Codex refused to guess it — *an encoding tuned until it matches is fitted to
the answer.* Remaining: extract ONE shared helper in `split_policy.py`, add fail-closed binding
verification, complete the eight-delivery proof, then the eight development runs.

> ⛔ **F-B proves identity DELIVERY, not authorization.** Set equality over id STRINGS says nothing
> about which rows those ids denote. The bindings supply that half.

### Resume order
1. shared binding helper + fail-closed verification · 2. eight development runs (search only)
3. freeze 8 finalists + **2** study-level criteria (never per-arm) · 4. re-verify every prerequisite
5. single atomic confirmation, terminal sealed, no partial release · 6. land V-6, begin V-7


## ✅ LANDED — evidence by class, never combined
```
Class 1 deterministic contract/control  12/12      Class 2 real-model integration  10/10
Class 3 connected acceptance             7/7       successor (A10-X, C7-X)          2/2
Gate: 14 failed / 844 passed — failing set BYTE-IDENTICAL to gate-baseline-14.txt
```
**Class 2 ran against `qwen3:4b-q4_K_M` on `127.0.0.1:11434`, driven from the HOST.** Codex's
sandbox denies loopback — treated as a **tooling limit, never model unavailability**. No mock-green.

**Invocation and material control proved SEPARATELY.** B-1d: a real call whose output is ignored
passes invocation and **fails** material control.

**Custody**: exact set equality with the committed 1780 search ids; `protected_reads = 0`; the 445
and 556 rows never opened. **`target_metric` 80→65 refs, authoritative 14→0.**
`v5_pipeline.py:1718` → `NOT_EVALUATED`/`None`, never a boolean.

**Bundle**: 15 sections, verifies offline, **all 5 tamper classes detected**, 8/8 seeded rejections
linked by `case_id`. Frozen as A-12's fixture from the FIRST genuine run — not rerun for a better
number.

## Dispositions
- **A-10 INVALIDATED** (schema vocabulary mismatch) → **A10-X PASS**
- **C-7 INVALIDATED** (non-independent oracle — it compared two id sets the gateway minted from one
  loop) → **C7-X PASS** against the independent custody artifact
- **A-12** fixture created post-run, labelled post-run coverage

## ⛔ THE TEN REGRESSIONS — how V-4 actually closed
**Three were mine**: `_terminal_reason_for` referenced an undefined `timeout_seconds`, which alone
took out three tests **including two that T-018 §5 had repaired**. Two were Codex's, fixed.
**Five encoded the pre-V-4 contract** and were migrated under owner ruling — obsolete premise,
retained property, new proposition and predicted mutation recorded per test in
`docs/v4/v4_test_migration_record.md`. Every mutation was run and failed as predicted.

> ⛔ **Codex REFUSED to patch those five**, reporting blocked-on-contract — including
> `test_aggregate_memories`, where making it green would have restored a bare
> `holdout_confirmed=True` as authoritative confirmation, **reintroducing exactly the authority V-4
> removed**. Ninth halt this project.

## SUPERSEDED — the continuation sequence below is COMPLETE, kept for the record
1. Redispatch Codex: delete synthetic `search-{i}`; generic verified custody loading; C7-X pass;
   all **14** prohibited `target_metric` uses; deterministic development completion from OOF
   evidence + committed budgets/patience (**never "any completed trial"**); `v5_pipeline.py:1718`
   receipt-backed or `NOT_EVALUATED`/`None`.
2. Verify from bytes. 3. Perturb A10-X/C7-X: tampered artifact, wrong digest, substituted row,
   duplicate row, wrong study. 4. Class 1 complete.
5. **Claude drives the genuine Ollama run from the host** (loopback works here;
   `qwen3:4b-q4_K_M`, `phi4-mini:latest`). Codex's sandbox denial is a TOOLING limit, **not model
   unavailability** — never mock-green.
6. Invocation and material control proved **separately**. 7. Freeze first genuine bundle as A-12
   fixture (post-run coverage). 8. Classes 2+3 separately. 9. Full gate. 10. Land V-4, begin V-5.


Working tree clean. **Codex made no implementation changes** — it halted on a contradiction in my
work order and has been idle since. V-0…V-3 complete; V-4 is the turning point where the real local
model and six roles connect to the V5 tools.

## Controlling artifacts (all committed)
- **`d593314` — the CONTROLLING frozen attack**, three classes. `c944908` is historical.
- `docs/v4/v4_task_envelope.json` — committed envelope
- `docs/v4/v4_capability_map.md` — exact 15-tool disposition
- `docs/v4/v4_seeded_invalid_cases.json` — 8 pre-committed invalid proposals
- Governing plans now **versioned** (`aabba71`) — they were untracked in main and invisible to every
  worktree: plan `sha256 735a7980…`, brief `sha256 93434e78…`

## Red states — REPORT SEPARATELY, NEVER COMBINED
```
Class 1 deterministic contract/control : 12 checks, 0 PASSED, 5 FAILED,  7 NOT_EXERCISED
Class 2 real-model integration         : 10 checks, 0 PASSED, 1 FAILED,  9 NOT_EXERCISED
Class 3 connected acceptance           :  7 checks, 0 PASSED, 1 FAILED,  6 NOT_EXERCISED
```
29 check ids, derived from the files. Class 1 can be fully green while class 2 is unproven — that
means the contracts are right and **no real model ran**.

## Custody — re-derived, not recalled
`search 1780 (41fb2ef5d487446c)` · `confirmation 445` · `terminal 556` · split_hash `5a6c8292295c86ec`.
**V-4 reads the search partition ONLY.** Sealed identities may be used only for denial and
disjointness checks.
⛔ **Confirmation/terminal pos_rates were LEAKED into the envelope by me and removed (`e51eccb`).**
A class-balance figure IS a protected-label summary. *Deriving a protected summary and PUBLISHING
one are different acts; the boundary is the artifact, not the derivation.*

## Fixture defect (owner-ruled)
`Drafted` holds labels for rows 0–2780 and **its own row index** for 2781–3476 —
`(bad.index == bad.values).all()` is True. This is the ceiling's invalid 82.87–85.20% range, found
again by derivation. Rule is general: **`Drafted not in {0,1}` → invalid**, never row numbers in
engine logic. `data_capability.py:47` already implements it.

## ⛔ THE BLOCKER — the `target_metric` classification
| unit | count | status |
|---|---|---|
| distinct `(file, line)` | **64** | verified |
| distinct `(file, line, col)` **references** | **80** | verified — the classification unit |
| prohibited-use candidates | **15** | ⚠ **PROVISIONAL — not yet authoritative** |

**The 80-row artifact must license that conclusion. Do not hardcode 15 — derive it.**

> ⛔ **AUTHORITY LIVES IN THE CALLEE.** Seven references are authoritative *by consumer* — arguments
> to **`is_target_met_with_confidence`**, which gates. A classifier keyed on `Compare` nodes marks
> them `PASSTHROUGH` and **misses every one.** Any future sweep by comparison operator misses seven
> live gates.

Keep distinct: **normalisation guards** (`target_metric > 1.0 → /100`, 15 refs / 4 lines) decide
nothing about a model; **`METRIC_IDENTIFIER`** references like `schemas.py:85 target_metric: str`
are a metric NAME, not a threshold, and must not be touched.

### `v5_pipeline.py:1718` — T-018 residual, ruled authoritative and forbidden
`holdout_confirmed = bool(holdout_score >= self.target_metric)` in `_export()`, persisted via
`memory_manager.py:92` and read back as `confirmed` at `:294`. It **manufactures a governance-shaped
fact from an aspirational target.** Ruled replacement: confirmation status only from a receipt-backed
`ConfirmationCriterion`; otherwise persist **`NOT_EVALUATED`/`None`, never a boolean**. Legacy
booleans are unattributable. **Do not merely rename it — remove the false authority.**

## ⛔ WHY I STOPPED — the counting lesson
Every count I stated in that stretch was wrong on first attempt: **21 → 64 → 80.** Twice from a
filter I chose, once from a dedup key. Each was corrected by **re-derivation, never by noticing**.

> The 80-row artifact is what licenses Codex to **delete authority from production code**. A dozen
> miscategorised rows authorise exactly the wrong removals. Stopping was cheaper than the artifact.

Related: three times this session a lesson I had *just recorded* failed to reach my own next action —
the 0-NAME family (root detector variable names, C0 docstring trust, B-1 adapter class-name
fingerprint), and the grep-shaped count I warned Codex about in the same work order that contained it.

## Resumption sequence (owner-ruled)
1. Re-run the AST derivation **from bytes**; require **exactly 80** unique reference keys — if the
   count moves, STOP and reconcile before classifying.
2. One row per reference: file/line/col · AST fingerprint · enclosing symbol · semantic kind ·
   effect · direct **and transitive** consumers · disposition · evidence.
3. Same-line references treated independently. Authority traced **through callees**.
4. `AMBIGUOUS` rows authorise **no** edit.
5. Regenerate independently; prove completeness, uniqueness, zero unresolved ambiguity.
6. Derive the prohibited set **from the artifact**; commit it as reviewer-owned evidence.
7. Dispatch only that set plus the approved V-4 implementation. **A-10 stays RED** until I verify.

**Do not reopen V-4 scope.** Ownership split: Claude owns the classification and the frozen attacks;
Codex owns production edits.

## Ceilings — V-4 moves none of them
Typed-proposal boundary **advisory by convention** until process isolation. **A2/C2b open.** No
governance claim about agent authority before **V-8**. The lease is **scheduling evidence**, not
isolation. Protected evaluation stays sealed until **V-6**.

Related: [[v3-deterministic-loop]] · [[t018-confirmation-authority]] · [[decisions]] · [[tickets]]
