---
name: active-task
description: Current objective — kernel package landed at 2597566; next is T-018 planning turn
metadata: 
  node_type: memory
  type: project
  originSessionId: 526b711b-3d17-49af-9d1e-238b12316268
---

# Active — 2026-08-11

## Direction: Vixana is agent-first
WP0–WP17 is **superseded**. See `docs/architecture/ADR-001-agent-first-architecture.md` and
[[r0-realignment]]. **Agents propose; deterministic services commit.** WP0–WP3 is **kept as the
safety skeleton**. The agent-free path survives as control arm, fallback and infrastructure test.

## State (verified from bytes 2026-08-11, rule 0f)
- `main` @ **`2597566`**. Gate on `tests/`: **14 failed / 841 passed / 2 skipped / 2 deselected**
  in **20m16s**, failing set **byte-identical** to [[gate-baseline-14.txt]] (`5d439c07`), 0 new,
  0 fixed. Passed **839 → 841** = the two new gate-resident controls.
- ✅ **The gate is `pytest tests/`** — the documented invocation, since **T-031 / `f9b3487`**.
  (Before that it was `pytest tests/backend`; a bare `pytest tests/` aborted at collection.)
- ⚠ **TWO FIGURES, TWO PROVENANCES — do not add them.** They reconcile, but they are not
  commensurable and anyone who sums them gets a number nothing produced:
  | figure | provenance | `tests/` | `tests/backend` |
  |---|---|---|---|
  | **collected** | `--collect-only` | 854 / 856 (2 deselected) | 854 / 856 (2 deselected) |
  | **run outcomes** | a gate run (14F + 839P + skips) | **855** | **854** |
  `importorskip` raises *at collection*, so the desktop module contributes **0 collected items** but
  **1 run outcome**. Delta between the scopes is exactly that one **module-skip item** — which
  stands for **3 test functions**. ⛔ **Never write "3 skipped"**: pytest says `1 skipped`.
- ⚠ **Interpreter is `backend/.venv312/bin/python` (3.12.13, rfc8785 0.1.4).** System `python3` is
  3.14 and lacks `rfc8785`; using it produces import errors that are an **environment mistake, not
  a repo defect**. Do not report them as findings.
- Pack archive on disk: **`9bca4682`**, 14-file pre-amendment set. **`30ac9bb7` was never built**
  → **T-028**. Do not cite it.
- Gate scope: [[gate-baseline-14.txt]] is **failing lines only, 14 of them**, all `tests/backend`
  paths. Its content did not change at T-031 and **must not gain a header** — it is sorted and
  diffed, so a header would corrupt the comparison. Its *scope statement* did change: it is now the
  failing set under `pytest tests/`.
- WP0 validator exit 0, runtime conformance **[OK]**. wp3 state attack **13 checks · 10P / 0F / 3NI**.

## ✅ T-013 CLOSED — `86cb16f`
**Every non-V5 architecture mode is refused unless `VIXANA_ALLOW_UNGOVERNED` is set.**
Non-destructive; deletion is a later package.

- **Scope was derived by AST, not from the ruling.** The ruling named three pipelines; the class is
  **four modes** (`HYBRID_V3`, `LEGACY_LINEAR`, `BRAIN_V2_EXECUTOR`, `V4_PIPELINE`) and — the part
  nobody had noticed — **14 alias strings**, because `_normalize_mode` accepts 17 spellings for 5
  members. An attack driving only the 4 canonical values would have left `v1`, `v2`, `v3`, `v4`,
  `legacy`, `linear`, `hybrid`, `executor`, `brain_v2`, `pipeline_v4` ungated. Those are what an
  operator actually types.
- **The gate is inside the four entry functions**, not at the dispatch branches — `main.py` hands
  `legacy_runner` and `brain_v2_executor_runner` **into** `run_hybrid_v3_pipeline`, so a
  dispatcher-only gate is satisfiable while ungoverned code runs.
- **The fall-through is now typed.** `run_pipeline`'s unconditional
  `return run_hybrid_v3_pipeline(...)` sits behind an explicit `is_hybrid_v3` guard; the residual
  branch raises `UnsupportedArchitectureModeRefused`.
- Attack `docs/t013_independent_ungoverned_gate_attack.py`: **12 checks, 12 passed, exit 0**
  (was 1 FAILED / 8 NOT_IMPLEMENTED when committed at `1526e5f`, before implementation).

> ⚠ **The attack's own T-D was a false pass, and I wrote it.** It drove the residual branch with an
> unmapped *string* — which `_normalize_mode` rejects, so resolution fell back to **V5** and the
> branch never executed. Narrowed to inject a resolution matching no predicate, then proved to
> discriminate by reverting the guard to `if True:` and restoring `main.py` byte-identical.
> → rule **0ao**. Two other silent-skip sites were found the same way: four checks (and later
> `CONTROL`, the most load-bearing one) **vanished without reporting** when a precondition failed.

## ✅ WP3 step 5 CLOSED — `faa767a`
**The entire HITL pause/resume path is unreachable**, so T-020's stated fix ("read back the recorded
entry state") had nothing to read back. Evidence: [[wp3-step5-recon]].
`VixanaPauseEscalationException` is defined and **never raised**, so the only transition into
`S_PAUSED_FOR_REVIEW` sits in a dead `except`; `_pause_and_exit` has **no callers** and never touches
the machine; `resume_run` cannot pass its own preconditions; `run_state.json` has **two readers and
zero writers**. `can_resume_to_search` is correct, enforced, and **unreachable**.

Deliverable was **T-L**, a two-part condition (WP0 deferral-gate shape): no pause trigger ⇒ pass and
the guard must survive; a trigger ⇒ machine transition **and** resume read-back both required.
**`main.py:5041` deliberately NOT fixed** — it is unreachable, so closing it would turn T-C/T-F green
while changing nothing. Attack now **13 · 10P · 0F · 3NI**; the NI count did **not** drop, as
pre-committed.

## Next, in order
1. ✅ **T-031 CLOSED** at `f9b3487` — see above.
2a. ✅ **T-033 CLOSED** at `400e549` — the vault survived a full gate run **untouched**
   (mtime byte-identical). The quiet-tree precondition is no longer self-corrupted.
> ⛔ **READ [[process-tiers]] BEFORE SCOPING ANY PACKAGE (rule 0ar).** Tier A = full loop;
> Tier B = **batched**, one gate for the whole batch; Tier C = not worked until something blocks.
> **T-037 is PARKED by ruling** — revisit when the kernel lands. Tier C **does not self-promote**.

2b. ✅ **T-039 CLOSED** (`b2b29cf` + `1f07b1c`), ✅ **T-038 / T-041 CLOSED**, ✅ **T-034 CLOSED
   recon-only** — its sweep warranted **zero** fixes. **Tier B batch 1 landed at `bfb40c8`: three
   items, ONE gate.** Nine instruments now green.
   > **T-034's finding, worth keeping:** *an alias table is not itself a defect* — the exposure is
   > **conditional on a check existing**. 157 enums, **0 `_missing_` hooks**, detector precision
   > **5/7** stated not buried, and **no governed vocabulary affected** (`RunState` 16→4,
   > `RunStage` 31→3 — the ratio runs the *other* way, so §8.4 is not triggered).
   > Detector ships as `docs/t034_normalise_into_enum_detector.py`; **run at package close, not in
   > the gate.** Its value is the **delta** when the kernel adds typed-proposal enums. Six substring predicates in
   shipped attacks. **`wp3` T-L first**: it is the sole executable record that clause 27's machinery
   survives its own unreachability — the conjunct accepted as the *load-bearing half* of the T-035
   gated deferral. Scope held closed to **exactly the six enumerated predicates**; if the audit that
   found six was itself substring-shaped and undercounts, that is **a finding to bring back, not a
   licence to widen**.
2. ✅ **T-032 CLOSED / T-035 GATED** at `1dd75b0` — two controls now assert inside the gate.
   ⛔ **Ceiling unchanged:** `VIXANA_ALLOW_UNGOVERNED` is an env var any in-process caller can set.
   It inherits **A2/C2b exactly — it is a DEFAULT, NOT A BOUNDARY.** The default is now *asserted
   inside the gate*; that does **not** make it enforceable.
   ⛔ **The class is NOT closed** — 9 attack/audit files, ~218 assertions, none invoked by the gate
   → **T-037**, its own package, needs a ruling on how red-by-design suites encode known-failure
   state under 0k.
3. **T-034** before the kernel: sweep for other normalise-into-enum paths.
   > ✅ **0f reconciled 2026-08-11:** the "normalise-into-enum sweep" and **T-034 are the SAME
   > ticket** — T-034's filed text *is* the sweep. Any separate deferrals line referring to it is a
   > **duplicate reference, not a distinct item**; do not re-derive this question or assign it a
   > second number. **Ruled recon-and-detector ONLY** (authorised under 0aq): the product is an
   > enumeration and a detector. **Any fix is a separate package with a dispatch.** A large detector
   > output is a finding to bring back, not a licence to fix inside the package.
3. ✅ **SPEC AMENDMENT `c8deebd` + CONFORMANCE REGISTRY `c749c7d`.**
   `context_packet.AgentDecision` is **authoritative** (owner ruling). §8.1 governs: the critic
   reports to the **supervisor**, so `verifier_results` → **`verifier_result_ids`** — an agent
   carrying its own verification could filter it, making *"verification passed"* satisfiable
   without verification having been adversarial. **The routing ruling drove the count to seven**;
   deciding 5-vs-7 first would have fixed the wrong variable.
   §5.1 now defines **7 contracts**; `Observation` (12) and `VerifierResult` (13) gained schemas;
   §8.2's envelope fields were added retroactively; `AgentProfile` is exempt via a
   **machine-readable `envelope_exempt` key**, never prose.
   **Registry: 87 entries, all `required-and-absent` and OPEN, 7 tickets T-042…T-048.** Field sets
   **derived** from §5.1 at check time; per-contract **counts** are maintained commitments (0k).
   ⛔ **AUTHORITATIVE IS NOT CONFORMANT** — `context_packet.AgentDecision` is missing **10 of 13**
   specified fields while carrying 21 implemented ones. It is **differently built, not under-built**,
   and so is `VerifierResult` (4 implemented, **0** of the 13 specified).
   ⛔ **The registry records a GAP. It is executable evidence of absence, not of conformance.**
4. ✅ **KERNEL PACKAGE LANDED `2597566`.** `TaskEnvelope` 13/13 and `Proposal` 15/15 built to
   §5.1; deterministic mock brain (**24 lines, one class, `typing.Any` only**) at the **existing**
   injection seam; `agent_loop` threads §8.1. `hardcore_controller` and `agent_kernel` untouched;
   importer guard holds at 2 modules.
   **DISCHARGED, derived: T-042 `Proposal` (15) and T-044 `TaskEnvelope` (13). Registry 87 → 59.**
   ⛔ **THIS BUILT OBJECTS, NOT CONSTRAINTS.** Nothing validates a proposal against an
   `AgentProfile`'s `authority_scope`, because nothing does. The loop threads the §8.1 **shape**
   while `Observation` and `VerifierResult` remain **untyped dicts** (T-046, T-045 open).
   ⛔ **Finding: a FALSE PASS in my own conformance attack** — a hardcoded absence certified what it
   could not see. → rule **0-BLIND**. Caught because **Codex reported a BLOCKER rather than working
   around it**.
5. **NEXT: T-018 — planning turn**, fixture ladder in view.
6. ~~old item~~ — mock adapters first, on the authoritative contract; rebase
   `hardcore_controller` (H0–H4, `AspectVerifier` — **unbuilt work the plan points at**, milestone D)
   onto that shape. **Nothing is deleted.**
5. **T-018** — planning turn, with the fixture ladder in view.
6. ⏸ Old item — superseded by 3 above. See
   [[agent-layer-divergence-diff]]. **Three vocabularies for one contract and the spec is
   implemented by neither.** `UniversalAgentKernel` has **zero production importers**; production
   runs on `context_packet.AgentDecision`, which is **newer** (Aug 9) than the unwired kernel
   (Aug 3, both dates from **commits**, not mtime). `TaskEnvelope` and `Proposal` are **absent**;
   `AgentProfile` overlaps its spec on **3 of 14** fields and `EvidenceBundle` on **1 of 10** —
   and the missing halves are exactly the authority-bearing and epistemic-honesty fields.
   ⚠ **The controlling document contradicts itself:** §5.1 defines **5** contracts with schemas;
   roadmap line 1056 names **7** to implement. `Observation` and `VerifierResult` have **no schema
   anywhere**.
   **Everything else follows from that ruling** — the mock seam, `hardcore_controller`'s
   disposition, whether `TaskEnvelope`/`Proposal` get built or skipped.
4. **T-018 — a PLANNING TURN, deferred until the fixture ladder is in view (owner ruling).** It does
   **not** gate the kernel: mock adapters do not care what confirmation compares against, and
   confirmation is one of the four places §8.3 forbids agents entirely. Preregistration custody is a
   *where-does-the-guarantee-live* question; answering it inside a wiring order answers it by
   accident. Confirmation compares against `target_metric` instead of a preregistered
   `absolute_floor`, plus the four hardcoded entry-point values.
   > ⛔ **THE GENERALITY PREREQUISITE IS ONE TICKET.** R0's sweep found **zero** row-count constants
   > and **zero** real dataset couplings in `backend/`. **T-018 is the gating item for agentic
   > Stage 0**, not one entry on a list.
5. **Agent kernel + prompt registry — MOCK adapters first**, so orchestration is testable without
   model variability. Then the local model via a capability adapter.
6. Evidence retrieval / memory separation → supervisor + bounded reasoning controller →
   agentic Stage 0.

## Ceilings bounding every claim from here
- The **~71%** and **80.80%** figures are permanently **UNATTRIBUTABLE**. The **82.87–85.20%** range
  is **INVALID** — computed over 696 rows whose target column contains row indices, not labels.
- **Three of four pipelines complete with NO confirmation path.** Every guarantee holds of V5 and
  nothing else. T-024 made this *nameable*; T-013 makes it *unselectable by default*. **Neither
  fixed it** — the pipelines still have no confirmation path, they are merely gated.
- The typed-proposal boundary is **ADVISORY BY CONVENTION, NOT ENFORCED**, until process isolation
  lands. **A2 and C2b are open**: anything in-process can mint authorizations and sign payloads.
  **`VIXANA_ALLOW_UNGOVERNED` inherits this exactly** — it is an env var any in-process caller can
  set, so it is a default, not a boundary.
- Custody is still **test-only**; **T-018** still open.
- A committed partition never evaluated is indistinguishable, in the evidence package, from one
  that was.

## Working rules
Rules **0 through 0ao** in force ([[decisions]]). **Depth limit is BINDING (0ak)**: one critique
round; a second requires a *new observation* — invoked twice this package, both times on a new
observation (T-D vacuous; T-D red for the wrong reason).
Attacks before implementation · CONTROL first · `NOT_EXERCISED`/`NOT_IMPLEMENTED` are failures ·
closed lists pre-committed · **verify from bytes** · Codex reports are corroboration only ·
orphan pre-flight before **every** measurement · **push remains deferred**.
