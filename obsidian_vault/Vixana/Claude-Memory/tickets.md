---
name: tickets
description: Known real defects deliberately deferred — logged so they are not rediscovered
metadata: 
  node_type: memory
  type: project
  originSessionId: cf4529d8-43be-470f-a965-57c51b53855c
---

# Deferred tickets (logged 2026-08-09, not to be fixed now)

## T-085 — `bank-marketing` standalone V5 run hangs (~3h RSS decline to near-zero, never exits), original OOM did not reproduce
Bounded 6-hour repro of the `Product space too large to allocate arrays!` crash
(`p9_isolated_batch_orchestrator.py` header comment) did not reproduce that failure. Instead:
RSS ramped to ~861MB, held flat ~2.5h, then declined smoothly to ~47MB over ~3h without the
process ever exiting or writing an output artifact — killed at the 6h ceiling (`timeout` exit
124). Peak RSS was nowhere near the 6GB `RLIMIT_AS` or the original ~11GB OOM. Shape is not
consistent with active computation or a runaway allocation; more consistent with the process
blocked on something that never completes (network call, lock, unresponsive dependency), but
this repro captured no stdout/stderr from the child, so the blocked stage is undiagnosed. Not
chased further per the bounded-repro instruction. Next step if picked up: capture child
stdout/stderr directly, take a stack sample (e.g. py-spy) partway through a re-run before
assuming idle. Full writeup: `docs/aip/CAP_CRASH_REPRO_FINDING.md`. Does not touch or
explain the preserved `bank-marketing.p9_v5_fold_0`/`fold_1` custody-confirmed results, which
remain the only complete real cohort evidence.

## T-084 — `KeyError: 'income'`/`'age'` in Stage 4 sandbox output references a foreign dataset's columns
Found in `/tmp/repro_out4.log` during the bank-marketing crash-repro attempts (P2 session,
2026-09-03). The traceback references column names (`income`, `age`) that do not exist in
bank-marketing's schema — they resemble the UC Irvine "Adult" / census-income dataset's
columns, not bank-marketing's. Stage 4 generates candidate feature-engineering code inside an
LLM-driven sandbox; this smells like **agent-authored code carrying context from a different
study** (a prior dataset's column names leaking into the current run's generated code), rather
than an ordinary KeyError from a real bank-marketing column being dropped upstream.

**Not investigated further this pass** — filed per explicit owner instruction to file rather
than chase during the CAP #15/#17 stretch. Needs its own recon: which Stage 4 prompt/context
construction path could carry a stale dataset's column names forward (cached briefing? stale
few-shot example? cross-run agent memory bleed?). Owner: whoever next touches Stage 4's
sandbox code-generation prompt construction.

## T-083 — `DataTransformExecutor.transform_validation()` is dead code, same shape as T-015/T-039
`backend/brain/v5/data_transforms.py`'s `DataTransformExecutor.transform_validation()` (and
`.transform()`) have **zero real callers outside `data_transforms.py` itself** — the same
unconnected-capability pattern flagged repeatedly across this project (a capability built,
declared, and never wired to a production caller). Originally surfaced as an aside in
`STAGE5_AUDIT_WIRING_FIX_PRECOMMITMENT.md`: the architecturally-complete Stage 5 fix would
have used `.fit()` + `.transform_validation()` for genuine per-fold train/val comparison, but
that redesign was out of scope there and stayed out of scope — Stage 2 computes Pass-A
features once, globally, before any fold split, so there is no per-fold-local transformed
frame available at any current call site to feed it. Filed here as its own ticket rather than
re-derived next time this file is touched. Owner: whoever designs genuine per-fold data-leakage
auditing (would also resolve the narrower "check" the Stage5 fix left, per its own Scope
Decision section).

## T-082 — `tabnet` is not a real architecture anywhere in the codebase; it silently duplicates `residual_mlp`
Derived while scoping `ft_transformer`'s fold into Stage 2 (`CAP_B3_ZOO_MERGE_PRECOMMITMENT.md`,
2026-09-03). Stage 3 (`stage3_advanced_lab.py`) advertises training 4 neural architectures —
`tabpfn`, `ft_transformer`, `tabnet`, `residual_mlp` — but `tabnet` has no distinct
implementation at either of the two places that would need one:
- `_train_neural`'s dispatch (`:571-596`) has no `arch_type == "tabnet"` branch; it falls
  through the same `else` as any unrecognized architecture and builds a
  `VixanaTabularNNClassifier` — the residual-MLP wrapper class, not a TabNet implementation
  (no attentive/sparse feature-selection mechanism, which is what actually defines TabNet).
- `compute_neural_architecture_config` (`:253-311`) also has no `"tabnet"` branch; it falls to
  its own generic `else` fallback (base width 64, lr 0.005 — a third, differently-sized config
  from both `ft_transformer`'s and `residual_mlp`'s named branches).

So every Stage 3 run that trains "tabnet" is training a second, differently-hyperparameterized
residual MLP under a misleading label, at the cost of a full extra training pass for zero
architectural diversity. This predates the current session's work and is **not** fixed by
CAP-B3 (folding `ft_transformer` into Stage 2 does not touch this — there is no real `tabnet`
capability to fold anywhere). Owner: whoever either (a) implements a real TabNet wrapper
(sparse attentive feature transformer, not a differently-sized MLP) or (b) removes `"tabnet"`
from Stage 3's candidate list and `try_tabnet`/`chosen_arch` machinery as a mislabeled
duplicate — (b) is the cheaper, more honest fix given no evidence a real TabNet wrapper is
needed yet.

## ✅ T-041 CLOSED at `bfb40c8` (Tier B batch 1)
> ✅ **CLOSED.** Both `:350` and `:247` now require an `ast.Call`. Proved by mutation: replacing the
> invocation with a bare reference fails the control on PART A2. **The asymmetry is gone** — the
> attack and the gate-resident control are now equally strict. **No false green was ever produced.**
Found during T-039's T-L work and **deliberately not fixed there** — scope was held to the six
enumerated predicates, and this is not one of them (it is AST, not substring, so it is not a 0-NAME
instance).

`tests/backend/test_gate_resident_controls.py:350` asserts enforcement with:
```python
any(isinstance(node, ast.Name) and node.id == "can_resume_to_search" for node in ast.walk(transition))
```
That is satisfied by any **mention of the name as an expression** inside `transition` — e.g.
`_ = can_resume_to_search`, or the guard passed somewhere without being called. **A reference is not
an invocation.** `wp3` T-L now requires an `ast.Call` whose `func` is that `Name`, so the **attack is
currently stricter than the gate-resident control it mirrors** — the wrong way round, since the gate
is the thing that runs on every change.

Same shape at `:247` in the Part B branch.

Weaker cousin of 0-NAME: not "a comment satisfies it", but "a mention satisfies it". Fix is the
two-line change already written in `wp3_independent_state_attack.py` — port `ast.Call` matching
across. **Tier B, batches** with the `t032` predicates and T-038 (rule 0ar): test-side, cannot alter
production behaviour, fails closed.

## T-049 / T-050 — `hardcore_controller`, deferred to the milestone-D package
Owner **withdrew** the "rebase `hardcore_controller`" constraint 2026-08-11 after recon showed the
risk it guarded against does not exist yet: it has **zero production importers**, and
`agent_kernel.AgentDecision` has **exactly one consumer — `hardcore_controller` itself.** Nothing is
accreting, so the rebase bought a design decision with no urgency, and both questions below would
then have been answered **inside a kernel wiring order**. Divergence containment is handled instead
by the executable importer guard (T-E in `docs/kernel_package_attack.py`).

**T-049 — `AspectVerifier` verifies the WRONG ARTIFACT.** Its parameter is *named* `proposal`
(`hardcore_controller.py:32`) and *typed* `AgentDecision`. **§8.1 says `A->>C: Proposal + evidence
references`** — the critic verifies a **`Proposal`**. Retyping it to `context_packet.AgentDecision`
would make it verify the wrong artifact *more precisely* — the **2026-08-03 mistake repeated one
package after documenting it**. It should take a `Proposal`. Owner: *"your read is right, and I'm
not ruling on it now."* Also note `proposal.action.lower()` breaks against the authoritative shape,
where `decision` is a `DecisionKind` **enum**, and `claims` / `validation_error` have no equivalent.

**T-050 — the verifier MUTATES the artifact it verified.** `hardcore_controller.py:121-122` does
`decision.uncertainty = "high"` and `decision.validation_error = ...`. That is the **weaker instance
of what drove the routing ruling**: the party doing the verification writing into the record of what
it verified. §8.2 already says observations are immutable and interpretations may be superseded, and
**`VerifierResult` now exists** (13 fields: `verdict`, `findings`, `reason_code`, …) precisely to
carry that verdict separately. It should **emit, not mutate**.

Both → the **milestone-D package** (agent team + hardcore, plan line 988). Reasoning recorded here
so it is not re-derived.

## T-042 … T-048 — agent-contract conformance, ONE TICKET PER CONTRACT (87 fields)
Owner ruling 2026-08-11. Each entry in `docs/agent_contracts/agent_contract_conformance.json` is a
**two-part obligation (0ah)**: *entry OPEN ⇒ the field is absent; ticket CLOSED ⇒ the field is
present.* **Closing a ticket without implementing fails the check.**

| ticket | contract | missing | implementation state | expected to close with |
|---|---|---|---|---|
| **T-042** | `Proposal` | **15** | CLASS ABSENT | kernel package |
| **T-043** | `EvidenceBundle` | **13** | present, 5/14 specified fields | kernel package |
| **T-044** | `TaskEnvelope` | **13** | CLASS ABSENT | kernel package |
| **T-045** | `VerifierResult` | **13** | present, **0 of 13 specified** — 4 fields answering a different question | critic role |
| **T-046** | `Observation` | **12** | CLASS ABSENT | tool-service package |
| **T-047** | `AgentProfile` | **11** | present, 6/14 specified fields | kernel package |
| **T-048** | `AgentDecision` | **10** | present with **21** implemented fields, 10 specified ones absent | kernel package |

**Why seven and not one:** one ticket for all 87 **fails 0ah on its own terms** — *ticket closed ⇒
field present* could only discharge when every field lands, making it undischargeable for the life
of the project and turning the assertion into **scenery**. Seven track seven contracts built at
different times, and **each can actually close**.

⛔ **All 87 entries default to `required-and-absent`. Drops are separate owner rulings against a
registry that already exists.** Do not disposition the interesting fields (`authority_scope`,
`forbidden_tools`, `evidence_ids`) while building it — that is the editorial drift the ruling
exists to prevent. ⛔ **Do not ticket beyond these seven.**

**Registry scope — one question only:** *which fields specified in §5.1 are absent from the
authoritative implementation?* An **implemented field that is not specified is neither required nor
forbidden** and is outside the registry entirely.

## T-040 — 4 PRODUCTION constructions write to a vault with no explicit root
Found by T-033's AST enumeration; **deliberately out of T-033's scope**, which is test hygiene.

| site | class | default root |
|---|---|---|
| `backend/main.py:139` | `ObsidianMemory` | **`/home/shady/Obsidian/Claude-Memory`** — the *global* vault |
| `backend/brain/controller.py:691` | `ObsidianMemory` | same |
| `backend/brain/controller.py:2648` | `ObsidianMemory` | same |
| `backend/runtime/hybrid_v3_pipeline.py:55` | `HybridV3Memory` | relative `obsidian_vault/Vixana`, i.e. **CWD-dependent** |

Verified 2026-08-11: **the global vault has no writes in the last 6 hours**, so production is not
contaminating it in this environment right now. But the default is a *global absolute path* baked
into a constructor, and `CLAUDE.md` places memory authority with Claude alone — so whether the
product writes there at all is a **design question**, not a hygiene fix. The fourth site is worse in
kind though smaller in blast radius: a relative root means the destination depends on **where the
process was started**.

Note `hybrid_v3_pipeline` is a **retired, gated** architecture (T-013), so that site is unreachable
by default. → own package, LOW, needs a ruling on production write policy before any fix.

## ✅ T-039 CLOSED — `wp3` T-L at `b2b29cf`, `t032` at `1f07b1c`
> ✅ **CLOSED, all six predicates.** `wp3` T-L's four became AST-structural at `b2b29cf` (Tier A,
> alone, because it backs the clause-27 ceiling); `t032`'s T-A/T-B plus T-C's pre-filter at
> `1f07b1c` (Tier B). **Discrimination proved twice by injection against a hollow source** carrying
> every marker only in comments/docstrings/`__all__`: old predicates all True, new predicates all
> False, both True on the real files.
Audited at `097ecc2`, after rule **0-NAME** was recorded. Narrowing `t032` T-B from two markers to
three raised the **difficulty** of an accidental match and did **not** change its **kind**.

| site | predicate |
|---|---|
| `wp3_independent_state_attack.py:827` | `"def can_resume_to_search" in _rs_src` |
| `wp3_independent_state_attack.py:828` | `"can_resume_to_search(self._pre_suspension_state)" in _rs_src` |
| `wp3_independent_state_attack.py:830` | `"self._pre_suspension_state = self._state" in _rs_src` |
| `wp3_independent_state_attack.py:863` | `"S_PAUSED_FOR_REVIEW" in _main_src and "transition_run_state(" in _main_src` |
| `t032_..._attack.py:78` | `_refusal in s` over every test module |
| `t032_..._attack.py` T-B | the `_markers` loop, `if v in _s` |

**A comment, a docstring or an `__all__` entry containing the string satisfies any of them.**
`t032:155`'s `"docs/" in _s` is a *pre-filter* before an AST walk rather than an assertion, but it
shares the blind spot: a shell-out that builds its path dynamically is never inspected.

**Bounded exposure, and state it that way.** The *controls* these attacks guard are AST-derived and
were proved behaviourally by mutation (D1–D3). The risk is an **attack going green over a hollow
control**, not a hollow control today. `wp3` T-L is the sharpest case: it is the sole executable
record that clause 27's machinery survives its own unreachability, and three of its four conjuncts
are substrings.

Fix shape: replace each with an AST structural assertion — the same treatment
`test_gate_resident_controls.py` already applies to the identical propositions, so the pattern is
already written and merely needs porting into the attacks. → own package, MEDIUM. Attacks are
Claude-authored, so this needs no Codex dispatch, which per **0aq** means it needs an owner ruling
before it starts.

## ✅ T-038 CLOSED at `bfb40c8` (Tier B batch 1)
> ✅ **CLOSED.** The refusal is now caught specifically and fails; any other exception passes, and
> returning normally passes too. **It never produced a false green — it failed closed.**
`tests/backend/test_gate_resident_controls.py:221` wraps the control case in
`pytest.raises(Exception)` and then asserts `not isinstance(v5_error.value, UngovernedModeRefused)`.

The proposition is *"V5 is not refused"*. The implementation asserts *"V5 raises, and what it raises
is not the refusal"* — a strictly stronger claim than the proposition needs. Today V5 raises
`KeyError` on placeholder arguments, so it holds; if V5 ever returned early on a nonexistent CSV,
the control would go red for a reason unrelated to what it asserts.

**Fails closed, not open** — it would produce a red test naming V5, not a false green — so it is not
urgent and was **not** revised in-package (depth limit; ticket rather than another layer). The
narrower form is to catch `UngovernedModeRefused` and fail, and let any other outcome pass, without
requiring that an exception occur at all. Fold into whichever package next touches that file.

## T-037 — 9 attack/audit files, ~218 assertions, ZERO invoked by the gate
Owner ruling 2026-08-11: **this is its own package.** T-032 and T-035 close two controls; they do
**not** close this class, and the T-032/T-035 work order must not answer it by accident.

Measured, not estimated — no test invokes any `docs/*_attack.py` or `docs/*_audit.py`:

| file | P/F/NI call sites |
|---|---|
| `wp3_independent_state_attack.py` | 58 |
| `t013_independent_ungoverned_gate_attack.py` | 44 |
| `wp2_independent_custody_attack.py` | 29 |
| `wp3_independent_artefacts_attack.py` | 29 |
| `stage0_independent_intake_attack.py` | 24 |
| `wp2_independent_wiring_attack.py` | 17 |
| `t031_independent_gate_coverage_attack.py` | 17 |
| `wp1_independent_runtime_attack.py` | 0 (different reporting shape) |
| `wp0_independent_boundary_audit.py` | 0 (different reporting shape) |

Every guarantee these assert lives **entirely outside `pytest tests/`**. The gate cannot see any of
them, so any control whose only assertion is an attack check can be deleted with the gate staying
green — which is exactly the T-032 finding, generalised.

**Stated shape, NOT its design: a frozen P/F/NI triple per script, asserted by the gate.**
> ⛔ **Why this needs its own ruling and cannot be a wiring order.** Several suites are **red by
> design** — WP1 A2, WP2 C2b/C10, WP3's 3 NOT_IMPLEMENTED. So the triples would **encode
> known-failure state as a maintained commitment under 0k**: every legitimate change to a deferral
> becomes a triple edit, and the triples become a second baseline that can rot independently of the
> first. Whether that is worth having, and who owns updating it, is a **decision**. → own package.

## T-036 — should the desktop feature exist at all? (product question, do not chase)
`tests/desktop/test_openhands_core.py` imports `openhands_engine` from
`vixana-desktop/containers/session-template/`. That directory **has never existed** — only
`containers/gateway` does, and just **3 files** are tracked under `vixana-desktop`. The test and the
`vixana-desktop` directory arrived in the **same commit** (`6230d3d`), so the test was committed
referencing a module that was never committed.

Two readings, and the repo cannot distinguish them: either the engine lives in a sibling repo that
was never merged, or the test is a stub for work that was never built. Either way **3 tests have
never executed for the entire life of the repo**.

T-031 makes the omission countable; it deliberately does **not** answer this. → product question for
the owner, LOW, not a WP3/gate concern.

## ⏸ T-035 — GATED DEFERRAL as of `1dd75b0` (NOT closed) — the 9 HITL tests fabricate an unreachable state
`tests/backend/test_v5_hitl_pause_resume.py` builds its paused run by hand — writing
`{"status": "paused_for_review", "stage": "paused_for_review"}` straight into `RUNS` (`:177`,
`:397`, `:444`) and inserting a DB row with that status (`:163`). It never *causes* a pause.

Per [[wp3-step5-recon]], production **cannot** produce that state: `VixanaPauseEscalationException`
is never raised, `_pause_and_exit` has no callers, and nothing else transitions into
`S_PAUSED_FOR_REVIEW`. So nine green tests assert the behaviour of an unreachable state, and
**would stay green if the entire pause path were deleted.** Rule 0 at suite level: their success
condition is satisfiable without the feature existing.

**The tests are not wrong given the current code — they are untethered**, which is a property of
the dead path, not of the tests. What they *should* assert depends on how the pause path is
resolved (wire it / retire it), so this ticket follows that ruling rather than preceding it.
> ⏸ **GATED, NOT CLOSED, 2026-08-11 at `1dd75b0`.** Clause 27's machinery is **unreachable**, so
> there is no behaviour to remove and no fix to write. `test_gate_resident_controls.py` carries the
> **0ah two-part condition**, both halves runtime-derived with **no ticket-status input**:
> **A1** exactly 1 constant transition target to `S_PAUSED_FOR_REVIEW`, inside the dead handler,
> with both dynamic sites resolved by identity and an unresolvable site failing by name;
> **A2** the guard defined, enforced in `transition()`, provenance recorded.
> **Part B supersedes Part A** once a trigger exists. Proved by mutation: injecting a pause raise
> fails on **Part B, not A1**. The 9 fabricating tests stay — they test the **handler**, which is
> legitimate; this stops them being read as evidence the **path** works.

Owner ruling 2026-08-11: ticket, do not touch during WP3 step 5. → folds into the pause-path
package. Governed meanwhile by **T-L** in `docs/wp3_independent_state_attack.py`.

## ✅ T-034 CLOSED (recon-only) at the sweep — detector shipped, NO fixes were warranted
Owner ruling 2026-08-11, generalised from T-013: **an enum is not a vocabulary if something
normalises into it.** The accepted input set is the enum **plus every alias**, and the alias table
is the authoritative source — so a check derived from the enum members inherits a blind spot the
size of the alias table.

Two confirmed instances, which is why this is a shape and not a one-off:
1. `ArchitectureMode` — 5 members, **17 accepted strings**. T-013's in-scope vocabulary was 14, not
   4. `v1`, `v2`, `v3`, `v4`, `legacy`, `linear`, `hybrid`, `executor`, `brain_v2`, `pipeline_v4`
   would all have been left ungated by an enum-derived check. Those are what an operator types.
2. The WP3 **stage vocabulary** — 31 members with three space-spellings demoted to resolving
   aliases. Same shape, found the same way, a package earlier.

**Do the sweep before the agent kernel**, not after: typed proposals (`Proposal`, `AgentDecision`,
`VerifierResult`) will be normalised somewhere, and if the normaliser accepts aliases then every
boundary check written against the enum is already incomplete on the day it lands.

> ✅ **CLOSED 2026-08-11, recon and detector only by owner ruling. Zero fixes.**
> **`docs/t034_normalise_into_enum_detector.py`** ships; run it at package close, **not** in the gate.
>
> **The finding that saved the package:** *an alias table is not itself a defect.* T-013's finding was
> that **a check derived from enum members misses the aliases** — so the exposure is **conditional on
> a check existing**. No boundary check exists over any of the four unhandled sites, so **nothing is
> incomplete and nothing needed repairing**.
>
> **Sweep results, 157 enum classes:**
> - **0 `_missing_` hooks** — one of the four routes the ticket named, **closed by evidence**.
> - **7 ratio>1 candidates, precision 5/7.** Genuine alias tables: `ArchitectureMode` 5→17 (handled
>   by T-013), `CandidateStatus` 9→14, `ToolDecision` 5→11, `EvidenceStatus` 6→8, `RepoAction` 4→6 —
>   **all agent-tool enums.** Not alias tables: `EvidenceStrength` (`TRUST_LEVEL_STRENGTH` is a
>   *semantic map*), `Stage5GateOutcome` (a return-dict literal).
> - ⛔ **No governed vocabulary is affected, and the ratio runs the OTHER WAY there:** `RunState` 16
>   members accepting **4**, `RunStage` 31 accepting **3**. **§8.4 bidirectional conformance is not
>   triggered.** This was the risk the batch was held open for.
> - **Stated limit (0al):** 11 dynamic `getattr(obj, <var>)` sites are **unresolvable** and are
>   reported as such, never omitted.
>
> **The detector's value is the DELTA** when the kernel introduces `Proposal` / `AgentDecision` /
> `VerifierResult` — that is when boundary checks start being written against enum members.

Method — derive, do not re-spell (0ai): AST-locate every function that maps `str -> SomeEnum`
(alias dicts, `_missing_` hooks, `.lower()/.replace()` normalisers, `getattr(Enum, x)`), and for
each report `len(accepted_inputs)` vs `len(members)`. Any ratio > 1 is a vocabulary the enum does
not describe. → own narrow package, **before the agent kernel**.

## ✅ T-033 CLOSED at `400e549` — the suite no longer writes into the vault
Every gate run dirties `obsidian_vault/Vixana/Runs/run_connectivity-summary.md`, rewriting
`created_at` with the wall-clock time of the run. Observed and reverted at `04fc871` (T-024),
`86cb16f` (T-013), `f9b3487` (T-031) and `1dd75b0` (T-032/T-035) — **four independent runs, so this is a property of the
suite, not an artefact of the abandoned session** it was first blamed on. It recurs on every
gate run without exception.

**Why it matters beyond the noise.** `CLAUDE.md` gives memory authority to Claude alone; a test
writing into the vault violates that directly. Worse, it dirties the tree *during* measurement,
which is precisely the condition rule 0i says invalidates a static/source scan — the tree is not
quiet while the gate runs, and a future scan that assumes quiescence will read a mutation caused by
its own test suite. The diff also carries zero information: only a timestamp changes, so it is pure
noise that trains the reader to `git checkout --` without looking, which is exactly how a real
change gets discarded.

> ✅ **CLOSED 2026-08-11 at `400e549`.** Two test call sites now pass `obsidian_root=tmp_path /
> "vault"`; **no production change was needed** — `HybridV3Memory` already accepted a keyword-only
> root, and the correct pattern already existed two lines below one of the offenders.
> **Decisive evidence:** the file's mtime is **byte-identical across a full gate run**
> (`16:11:19.442407999` before and after) — not restored, **never touched**. First clean gate in
> five. Root cause was `ObsidianMemoryBridge`'s **relative** default `vault_root`, resolving against
> the gate's CWD.
> **The 4 production constructions are NOT fixed** → **T-040**, needs a design ruling.

Fix: the connectivity test must write to `tmp_path`, not to the repository vault. → own narrow
package. MEDIUM — it is one line of test setup, but it is a standing violation of the memory
authority rule and it corrupts the quiet-tree precondition for every measurement.

## ✅ T-032 CLOSED at `1dd75b0` — the refusal is now asserted inside the gate
All 12 call-sites updated by T-013 chose option (a) — `monkeypatch.setenv("VIXANA_ALLOW_UNGOVERNED",
"1")` — and none chose option (b), asserting `UngovernedModeRefused` is raised. That satisfies the
pre-commitment as written, and the guarantee genuinely exists: it is checked by T-A/T-B/T-C in
`docs/t013_independent_ungoverned_gate_attack.py`, with a discrimination proof.

But it means **deleting all four `refuse_if_ungoverned` calls would leave the gate 160/160 green.**
The suite tests that the flag *permits*; only the attack tests that its absence *refuses*. The
attack is not run by `pytest`, so the two live in separate universes and only one of them is in CI.

Not a defect in T-013 — it is the standing shape of every attack in this repo, and worth naming
once rather than rediscovering per package.

> ✅ **CLOSED 2026-08-11 at `1dd75b0`.** `tests/backend/test_gate_resident_controls.py` asserts all
> four non-V5 entry functions raise `UngovernedModeRefused` with the flag unset, on the specific
> type, with `_run_v5_pipeline` as the control. Discrimination proved: dropping one gate call fails
> the test **naming that function**.
> ⛔ **CEILING, UNCHANGED:** `VIXANA_ALLOW_UNGOVERNED` is an env var any in-process caller can set.
> It inherits **A2/C2b exactly — it is a DEFAULT, NOT A BOUNDARY.** This proves the default is
> *asserted inside the gate*. It does **not** make it enforceable, and no claim may read that way.

**Owner ruling 2026-08-11: do this early.** This is the **custody-scaffolding shape** — a control that exists, works, and is **unprotected by the thing that runs on every change**. **One test asserting the refusal fires would close it**; wiring all the attacks into the gate is the larger version and need not block. → before the agent kernel.

## ✅ T-031 CLOSED at `f9b3487` — the gate is now `pytest tests/`, and the boundary is recorded
Found 2026-08-11 while running the T-013 gate. `pytest.ini` sets `testpaths = tests`, so the
natural invocation is `pytest tests/`. That invocation **aborts at collection with exit 2**:

```
ERROR tests/desktop/test_openhands_core.py
  ModuleNotFoundError: No module named 'openhands_engine'
Interrupted: 1 error during collection
2 deselected, 1 error in 4.61s
```

`openhands_engine` is not installed in `backend/.venv312` and the test file dates to `6230d3d`, so
this predates every governance package. All 14 lines of [[gate-baseline-14.txt]] are
`tests/backend/...`, which means **the gate has only ever been run as `pytest tests/backend`** —
the number 839 has never included `tests/desktop`.

**Why this is a rule-0 defect and not a config wart.** Collection abort is a *whole-run* failure,
not a per-file skip: pytest stops before executing anything. So the recorded gate result is
satisfiable while an entire test directory has never executed, and anyone who runs the documented
invocation gets exit 2 and zero test results — a state easily misread as "the tree is broken".
The gate's scope is carried in **memory**, not in `pytest.ini`, which is exactly the kind of
implicit narrowing that 0i and 0al warn about.

> ✅ **CLOSED 2026-08-11 at `f9b3487`.** Module-level `pytest.importorskip` naming the module and
> the path it was expected at. **The gate command is now `pytest tests/`.**
> **The corrected claim, computed:** `tests/` and `tests/backend` both collect **854/856**;
> `tests/desktop` contributes **0**. The omission is **exactly 3 test functions in one file**,
> never executed for the life of the repo. ⚠ **pytest reports this as `1 skipped`, not 3** —
> `importorskip` skips the *module*, so the summary counts an item, not the tests. Do not write
> "3 skipped".
> Gate on `tests/`: **14F / 839P / 2S / 2D**, failing set byte-identical (`5d439c07`).
> **No prior conclusion is invalidated.** Product question deferred → **T-036**.

**Do not fix by adding `--ignore=tests/desktop`.** That converts a visible error into a silent
exclusion and makes the omission permanent and unreadable. Either install `openhands_engine`, or
mark the module with an explicit `pytest.importorskip` naming the missing dependency, so the skip
is **countable** in the summary line. Then re-baseline and record the skip count.
→ **RAISED IN PRIORITY by owner ruling 2026-08-11: fix before the agent kernel.** Not a scoping preference — a **claim-boundary correction**. The baseline is sound *as a comparison* (the failing set has been byte-identical across dozens of runs), so **no prior conclusion is invalidated**; but every statement of the form "the gate is clean" has meant "the *backend* gate is clean", and `tests/desktop` is in an unknown state, possibly for the entire project. An unrunnable test directory is **the same shape as the dead state machine**: code carrying a guarantee that nothing executes.

## ⛔ T-028 (P0-class for the RECORD, not the runtime) — the fifth pack digest was never built
**The archive `30ac9bb7` does not exist. It is a number in memory, not a file.**

Verified from bytes 2026-08-11: `vixana_wp0_contract_pack_v13.tar.gz` is
**`9bca4682…`, 52,879 bytes, mtime Aug 10 06:37** — the *fourth* digest, dated **before**
`WP0-AMEND-UNGOVERNED-001`. Its contents are the **pre-amendment 14-file set**; it does **not**
contain `wp0_deferred_obligations.json`. There is no `wp0_v13_superseded_9bca4682/` directory,
which would exist had 9bca4682 actually been superseded.

So `WP0-AMEND-UNGOVERNED-001` **re-minted the per-file digests in `wp0_artifact_digests.json` and
recorded a new archive digest in prose, without rebuilding the archive.** The pack directory holds
15 files; the pack *archive* holds 14.

**This is rule 0p one level further out.** 0p says an amendment is complete at the runtime, not at
the digest. This one was not even complete at the digest — **the lineage entry is a claim about an
artefact that was never produced.**

**And R0 certified it.** [[r0-realignment]] records `pack digest | 30ac9bb7 | 30ac9bb7 | ✅ MATCH`.
Both sides of that comparison were memory. **Rule 0 exactly: the check's success condition was
satisfiable without the archive existing.** Compare a digest against *bytes on disk*, never against
the number you wrote down.

**Do not fix by quietly rebuilding.** T-024 (`04fc871`) has since changed three pack files
(`state_transition_table.md`, `validate_wp0_pack.py`, `wp0_deferred_obligations.json`), so any
rebuild now yields a **sixth** digest, not 30ac9bb7. The lineage must record what happened —
`9bca4682` → (30ac9bb7 NEVER BUILT) → the new digest — rather than pretending the fifth link
existed. → own narrow package. Owner: whoever next mints a pack.

## T-029 — `S_INTAKE → S_END_UNGOVERNED` is legal for the GOVERNED path too
T-024 gives `S_END_UNGOVERNED` exactly one inbound edge, from `S_INTAKE`. Correct for the three
ungoverned pipelines, which never move the machine off intake. But the edge is not conditioned on
*which pipeline* is running, so **a V5 run sitting at `S_INTAKE` can also be driven straight to an
ungoverned completion the UI renders `completed`.**

The only guard is `reason_code=RUN_COMPLETED_UNGOVERNED`, which **any in-process caller can
supply** — so this is bounded by the existing advisory-boundary ceiling (A2 / C2b → WP7) and is
**not a new class of exposure**. It is a new edge on the governed path's own entry state, which the
T-024 pre-commitment did not consider. Rule 0o: every individual transition is legal.

Real V5 runs leave `S_INTAKE` for `S_SEARCH` immediately, so this is not live today.
**Deferred under the binding depth limit (0ak)**, not because it is unreal.

## T-030 (LOW) — an orphan digest with zero readers, now wrong three ways
`wp0_artifact_digests.json` records `validation_tools.validate_wp0_pack.py = 034b73c5…`, a *second*
digest for a file already covered under `artifact_digests`. **Nothing reads the `validation_tools`
key** — the only grep hit in the repo is its own definition. It already disagreed with the
`artifact_digests` entry before T-024 and now also disagrees with the file's actual bytes.
A recorded digest nobody verifies is not a control; it is a decoy that reads like one.
Delete it or give it a checker. Fold into T-028's package.


## ⛔ T-018 (P1, own package) — confirmation compares against the WRONG QUANTITY
`v5_pipeline.py:1262`: `if score < self.target_metric: return "FAIL", …, "CONFIRMATION_FLOOR_NOT_MET"`

**BL21-CLAUSE-17** (`spec:95-99`) requires a **preregistered absolute-floor contract**:
`normalized(score) + comparison_tolerance >= normalized(absolute_floor) + minimum_meaningful_margin`

Three divergences in one line:
1. **Wrong parameter** — `target_metric` is an *aspirational target*; `absolute_floor` is a
   *preregistered contract*. The brief forbids accuracy-target-driven stopping and guarantees no
   accuracy number, so **binding confirmation to `target_metric` turns a generalisation check into
   an accuracy-target gate.**
2. **Missing terms** — no `comparison_tolerance`, no `minimum_meaningful_margin`, no normalisation.
3. **`absolute_floor` exists in 0 backend files** — it is a required `BenchmarkManifest` field
   (`normative_schema_registry.md:196,199`) that the runtime never reads.

**This is the first RESTRICTIVE divergence found** — `target_metric` (often 0.85) is stricter than a
floor would be, so it fails studies that should pass. Every prior divergence was permissive. The
direction differs; the mechanism does not: a local decision made without the global constraint.

**Same family as T-016** — the *preregistration* infrastructure is absent across the board, so
thresholds are chosen at evaluation time rather than committed in advance. Scope T-018 and T-016
together; both need a place the pipeline cannot write to after seeing results.

**Consequence right now:** `test_stage2_stage3_oof_alignment` and `test_v5_pipeline_mocked_end_to_end`
fail because synthetic data does not clear `target_metric`. Confirmation running is **correct**;
what it compares against is **wrong**.

## T-017 (own package, AFTER step 4) — rebuild protected partitions on resume
A resumed V5 run has no `df_confirmation`: it is created only in the non-resume branch
(`v5_pipeline.py:359`). **Interim fix (step 3): resume fails EXPLICITLY** with a distinct typed
reason, never via `INCONCLUSIVE`.

**Why `INCONCLUSIVE` was unacceptable as the interim:** it is a *legitimate clause-26 outcome*, so
the evidence package would record a valid confirmation outcome **for a confirmation that never
ran**. That is the preparation-vs-execution ceiling one layer down, and worse — the artefact is not
merely ambiguous, it is affirmatively wrong.

**The end state is to rebuild the partitions from the persisted commitment**, and it needs its own
gate because the failure mode is silent: if the rebuild is wrong, a resumed study evaluates
confirmation against **the wrong 445 rows** and nothing catches it — **the digests would be
recomputed by the same code that got them wrong.**
**Required attack:** assert the rebuilt partition digests match the originals **byte for byte from
the persisted commitment**, not recomputed from the rebuilt frames. Touches custody, the
partition-use ledger and the row commitments; scope after step 4.

## T-015 — `fold_variance` mislabelling survives outside `finalist_selection.py`
`spec:83`: *"The standard deviation calculation MUST NOT be labeled or calculated as variance."*
Fixed in `finalist_selection.py` (`3d6de8b`); **still present in**:
- `backend/brain/v5/feature_experiment.py:283,396,418,430,443,477` (6 sites)
- `backend/brain/v5/context_packet.py:337`

**Check both things at each site, not just the name:** whether the value is a std mislabelled as
variance, *and* whether the computation is population (`ddof=0`) where sample is required.
Renaming alone leaves a permissive gate — that was the whole lesson of the `finalist_selection`
fix, where the label and the `ddof` were **two separate defects on the same value.**
Owner: whoever next touches V5 statistics.

## T-016 (WP2 follow-on, NOT WP3) — `PreregisteredStabilityCatalog` needs a custody design
`spec:86` requires production stability checks to consume a **preregistered** threshold from
`PreregisteredStabilityCatalog`. It exists in **0 backend files**, so thresholds are chosen at
evaluation time — threshold selection after seeing results.

**Deliberately NOT scoped with the other three absent artefacts.** Those are implementation
against named mechanisms; this needs a design decision first: **preregistration must live
somewhere the pipeline cannot write to after seeing results.** That is a custody question, not a
state-machine one, and it belongs with `StudyAuthorization` and the partition commitments.

**The std-dev fix (`3d6de8b`) makes the threshold value CORRECT; it does not make it
PREREGISTERED. Those are separate guarantees and only one is now met.**

## T-013 (OPEN QUESTION, needs a decision — not a work item) — a second, entirely ungoverned pipeline
`backend/main.py:2300` `run_legacy_linear_pipeline` is selectable via `architecture_mode` and is
**completely ungoverned**: no state machine, no custody, no confirmation, no terminal event.
It carries ~25 of the 31 stage strings — `sherlock`, `search`, `profile`, `hpo`, `evaluate`,
`report` — versus the governed V5 path's six.

**The exposure is that it looks MORE thorough.** Anyone setting `architecture_mode` to legacy gets
a run with no state enforcement at all, and its 25 stages will read as richer progress in the UI
than the governed path's six. Its `evaluate` step even performs post-finalist validation, so it
*appears* to confirm.

Default is `V5_PIPELINE` (`backend/runtime/architecture_mode.py:54,63` fallback), so this is
opt-in, not the norm.

**Decision required — retire it, gate it behind an explicit "unsupported/ungoverned" flag, or
govern it later. Do NOT answer this inside WP3.**

## T-014 (LOW severity, resolved by measurement) — threshold optimisation on validation labels
`backend/main.py:3977` runs `threshold_optimizer.optimize(y_val, …)`, selecting a decision
threshold using validation labels. **Checked: `y_val` comes from `split_dataset` (`main.py:2898`),
the plain 80/20 validation split inside the LEGACY path — NOT the confirmation partition.**
Therefore ordinary cross-fitting: no one-shot surface consumed, independence claim intact.
Would have been P0 had it been the confirmation partition; the check cost one grep and changed the
severity by an order of magnitude.

## ⚠️ WP7 ENTRY GATE — put this IN the gate, do not rely on the ticket being read
**WP7 does not open until its scope names BOTH A2 and C2-residual, and does not exit until both
are closed.** Recorded as an entry-gate condition rather than a ticket, because a scope that
remembers only the signer will pass its own tests and read as complete while leaving custody open
to any in-process caller. Both share one root cause: **agents run in-process**
(`v5_pipeline.py:131-135`). Fixing one does not fix the other, and closing WP7 with one open
would be a false completion of exactly the kind this project keeps catching.

## ⚠️ WP7 SCOPE WARNING — TWO defects wait on WP7, not one
A WP7 scope that only remembers the signer will close half the problem and **read as complete**.
Both have the same structural cause: **agents run in-process**, so anything in the interpreter can
reach whatever the process can reach.
- **A2** — no caller-identity gate on `sign_payload()`; agent-context code obtains a valid
  signature. → [[wp1-attack-findings]]
- **C2-residual** (below) — the custodian cannot actually be unreachable from the pipeline.
**WP7 must close both. Check this list before scoping WP7.**

## T-012 — the custodian HARDCODES 1780/445/556 partition row counts
`issue_study_authorization` rejects any partitions whose row counts are not exactly
**1780 / 445 / 556** (`registered partition row counts must be 1780/445/556`). Discovered because
the independent attack's fixtures were refused before reaching the code path under test.

**A general engine hardcoding one study's partition sizes is dataset-specific coupling** — the same
class the project's non-goals forbid ("no hardcoded dataset-specific feature names in the general
engine"). It also means the custodian cannot be exercised against any other dataset, so every
future custody test must construct 2,781 rows to get through the door.
Not fixed now: it is arguably a deliberate fail-closed guard for *this* study. Flagged so the
decision is explicit rather than incidental. Owner: whoever generalises the custodian.

## C2-residual — ✅ NOW DEMONSTRATED CONCRETELY by attack C2b (was theoretical)
**Sharpened by measurement.** C1 and C2 are **repelled**: the custodian keeps a registry and
refuses both a payload-mutated authorization and a caller-minted, self-signed one — stronger than
predicted. So the residual is **not** "the caller can forge".

**The residual is that anything in the interpreter can invoke the custodian legitimately.**
Attack **C2b** proves it: a subprocess declaring an agent context called
`issue_study_authorization` directly and received a **genuine** `StudyAuthorization` for partitions
of its choosing. **An agent needs no forgery — it walks in the front door.**
Same root cause as A2 (agents in-process). Owner WP7. Both must close together.

## C2-residual (P0-class, owned by WP7) — "the pipeline cannot invoke the custodian" is weak
Spec `normative_spec.md:12` requires that the caller **cannot** issue, clone, rename or substitute
an entitlement. WP2 step 4 builds a custodian, but while agents run in-process
(`v5_pipeline.py:131-135` constructs `CloudResearchAgent` inside the pipeline) any in-process code
can import the custodian module and call it directly — exactly as A2 demonstrated for the signer.

Step 4 therefore delivers **procedural** separation, not **enforced** separation. Named here with
its own identifier rather than left as a note inside step 4's report, so it cannot be lost when
step 4 is marked complete. **Do not absorb into step 4; do not let step 4 become WP7.**

## T-009 — CV-splitter sites are DELIBERATELY EXCLUDED from WP2 (recorded decision, not an omission)
**31 CV-splitter construction sites across 10 files** (`StratifiedKFold`, `KFold`, `GroupKFold`,
`TimeSeriesSplit`), including `stage1_data_council.py`, `stage2_model_council.py`,
`stage3_advanced_lab.py`, `data_transforms.py`, `hpo_searcher.py`.

**Excluded from WP2 on purpose.** Fold-level splitters operate *inside* the search partition and
enforce **P3 fold locality** — a different control with a different failure mode (a learned
transform fitted outside the training fold) from **partition custody** (which rows a study is
entitled to touch at all). Folding them in would roughly double WP2 and blur two invariants that
must be able to fail independently.

**Owner: a later fold-locality package (P3/P4).** Logged so the exclusion is a recorded decision
with reasoning, not something a future session rediscovers as a gap.
See [[wp2-divergence-diff]].

## ⚠️ T-006 GOES LIVE THE MOMENT THE LEDGER GAINS A CALLER — avoidable, and here is how
Checked 2026-08-10 while scoping WP3 step 3. **The two ledger functions disagree, and only one is
wrong:**
- `record_evaluation` (`:95-114`) refuses only when a prior entry has `outcome == "success"` —
  **correct semantics.**
- `has_been_evaluated` (`:90-93`) matches on `request_key` alone, **ignoring outcome** — the defect.

T-006 has been latent purely because **nothing called the ledger**. Step 3 gives it a caller, so
the gate's implementation choice decides whether a P0 activates:
- gate on **`record_evaluation`'s internal refusal** → correct; T-006 stays latent ✅
- gate on **`has_been_evaluated()`** → a transient denial permanently burns the terminal audit ⛔

**INSTRUCTION FOR ANY WORK ORDER TOUCHING THIS: use `record_evaluation`'s internal one-shot
refusal. Do NOT gate on `has_been_evaluated()`.** Fixing `has_been_evaluated` remains WP9's.

**STATUS 2026-08-10 — the ledger now HAS a caller** (step 3 wired the terminal gate). It used
`record_evaluation` and never called `has_been_evaluated()`, so **T-006 is now latent by
IMPLEMENTATION CHOICE rather than by unreachability.** That is a weaker guarantee than before:
any future caller reaching for the obvious-sounding `has_been_evaluated()` inherits the bug.
**WP9's fix is to align `has_been_evaluated` with `record_evaluation`'s semantics** — filter on
`outcome == "success"` — not the reverse. `record_evaluation` is the correct one.

## T-006 (P0-class) — a DENIED terminal evaluation permanently consumes the one-shot entitlement
`backend/brain/v5/terminal_eval_contracts.py:76-79`:
```python
def has_been_evaluated(self, request_key): 
    return any(e.get("request_key") == request_key for e in entries)
```
It matches on `request_key` alone and **ignores `outcome`**. A denial is recorded as a ledger
entry, so after any denial the key reads as already-evaluated and the study can never be
evaluated — a transient denial burns the single terminal audit permanently.

Semantics are also internally inconsistent: the refusal guard a few lines below *does* filter on
`outcome == success`, but `has_been_evaluated` does not.

Caught by `tests/backend/test_v6_governance_core.py::TestTerminalEvalContracts::test_denial_is_recorded`
(pre-existing untracked test, mtime 2026-08-05). **Proven NOT WP1-caused:** WP1's only edit to
that file was line 106 (timestamp), and `has_been_evaluated` never references a timestamp.
**Owner: WP9 (terminal event) — must close before WP9 exits.**

### ⚠️ RESTATED 2026-08-09 after the WP2 divergence diff — worse than originally filed
Two corrections, both making this **differently serious**, not less:
1. **It is a bug in code the pipeline never reaches.** `TerminalEvalLedger` has **zero production
   callers** ([[wp2-divergence-diff]]). Fixing `has_been_evaluated` alone changes nothing that runs.
2. **The transaction key itself is wrong, not just the lookup.**
   `TerminalEvalRequest.compute_request_key` (`terminal_eval_contracts.py:39-45`) hashes only
   `{candidate_artifact_digest, manifest_digest, benchmark_protocol_digest}` — it omits **both**
   `study_digest` **and** `event_type`. The spec requires `(study_digest, event_type)`
   (`normative_spec.md:129`, `invariants.yaml:309`).
   Therefore P0 *"confirmation and terminal share a transaction key"* is **not a hazard to guard
   against — it is structurally present today**, latent only because no confirmation event is wired.
**Fix at the key, then at the lookup, then wire it. In that order.**

**Third instance of the validator-vs-runtime divergence pattern.** The spec keys one-shot
semantics on `(study_digest, event_type)` with commit counts equal to exactly one; the runtime
keyed it on `request_key` alone and **lost the outcome dimension entirely**. Same direction as
the other two (missing key registry, missing caller boundary): the runtime implements a weaker
version of a control the spec got right. See standing rule 5 in [[decisions]].

## T-011 — a second test's docstring contradicts its behaviour
`tests/backend/test_v5_stages_modular.py::test_full_v5_pipeline_fast_run` is documented
*"completes cleanly with MockBrain in < 3s"* but measured **507 s**. Same class as
`test_all_dev_rows_used_in_nested_cv`, whose comment claims stages are mocked "to avoid heavy
model training" while it builds a real `OllamaBrain()`. **Two tests now assert in prose that they
are cheap and mocked while actually running unbounded work.** Both are marked `integration` as of
T-010, so the gate is safe — but the docstrings are actively misleading and should be corrected or
the mocking actually implemented. Owner: whoever next touches the test suite.

## T-010 — ✅ CLOSED 2026-08-09 (commit `0c73a6a`)
Fixed by marker-based exclusion, not by name: `integration` marker registered in `pytest.ini`
with `addopts = -m "not integration"`. Declarative, survives renames, visible in the test file
rather than in a command someone must remember. Existing settings preserved (`testpaths`,
`stage1`–`stage5`, `tier_a`–`tier_c`). Explicit run: `pytest tests/backend -m integration`.
Collection reconciles exactly: **787 default + 2 integration = 789 total**.
**Gate now runs with NO deselection argument: 14 failed / 772 passed / 1 skipped / 2 deselected
in 11m24s**, failing set identical to baseline. Test logic untouched — one decorator each;
neither test is expected to pass.

**Integration tests' known state (measured 2026-08-09, so "excluded" never becomes "never run"):**
`pytest tests/backend -m integration` → **2 failed, 787 deselected, 24m14s.**
Both fail, as they did in the baseline. **Failure accounting reconciles exactly:
14 gated + 2 integration = the original 16.** The marker hid nothing.
Note the unbounded variance again: this run of `test_all_dev_rows_used_in_nested_cv` **completed**,
where an earlier isolated run exceeded 25 min without finishing — same commit, same test.

**THE GATE COMMAND IS NOW SIMPLY:**
`/home/shady/Vixana/backend/.venv312/bin/python -m pytest tests/backend -q`
Expected: **14 failed / 772 passed / 1 skipped / 2 deselected, ~11.5 min.** Any deviation is real.

### Original diagnosis (kept — the reasoning is reusable)
`test_bounded_loop_orchestrator.py::test_all_dev_rows_used_in_nested_cv` builds a real
`OllamaBrain()` and runs a **full `V5Pipeline.run()`** (`tests/backend/test_bounded_loop_orchestrator.py:82-97`),
despite a comment claiming stages are mocked "to avoid heavy model training". Its measured duration
has ranged **1004 s → >3300 s (never completed)** across runs on the same commit, because latency
depends on Ollama's model load/unload state and GPU contention (GTX 1650, 4 GB VRAM).

Consequence: a full-suite run took 37 min once and **timed out at 55 min having completed 47 of
784 tests** the next. **A gate that cannot be re-run to the same result is not a gate.**
`test_v5_stages_modular.py::test_full_v5_pipeline_fast_run` (507 s) has the same shape.

**Diagnosed 2026-08-09 — NOT a hang, and NOT caused by the WP2 seam.** Timed in isolation:
`real 25m0s / user 68m20s / sys 11m10s` before being killed. ~2.7 cores busy throughout, so it is
**compute-bound**, not blocked — a hang or an I/O wait would show near-zero user time. Ollama was
up and responding, with a model runner loaded, ruling out connection-timeout stalls.
Contributing factor: the desktop consumes ~25% of CPU (2×electron, brave, gnome-shell at
load average 1.2–2.4), which is enough to push a 17-minute training test past 25.
The seam adds **one static-method delegation per split** to a training workload — it cannot
account for minutes, and the routing-only diff was verified independently.

Both were **already failing in the baseline**, so deselecting them for comparison purposes is
legitimate provided the caveat is stated. Proper fix: make them deterministic (stub the brain) or
mark them integration-only and exclude from the gate. Related: [[T-008]] single-core, no xdist.

## T-008 — regression suite is single-core and dominated by two tests
`pytest-xdist` is not installed; the box has 8 cores. Full run = **36m31s**, of which
`test_all_dev_rows_used_in_nested_cv` (1004 s) and `test_full_v5_pipeline_fast_run` (507 s)
are **69%**. If regression runs at every gate from here, that compounds. Log only — not a WP1
detour. Several other failures need a live Ollama (`OllamaBrain: all models failed`), so the
suite is also environment-dependent, not purely deterministic.

## T-007 — declared-vs-emitted type mismatch survives in the terminal ledger
`terminal_eval_contracts.py:59` still declares `timestamp: float = 0.0` while `:106` now emits
`int(time.time() * 1000)`. T-004's runtime fix landed but the dataclass annotation was not
updated — the same declared-vs-emitted class T-004 existed to close. Fold into WP1 exit.

## T-005 — ⛔ FINAL: `PROCESSES_LEFT_RUNNING` / `PS_OUTPUT` FROM CODEX CARRY NO INFORMATION
**Ignore both fields entirely. Do not cross-check them** — cross-checking implies they might
sometimes be right, and they are not. Always run the orphan pre-flight yourself.
Consistent across the whole project: Codex reported "no matching processes" or an empty block on
**every** occasion, including runs where **three to four `bwrap`-parented pytest orphans aged one
to five hours** were live. Most recent: three at ~1 hour, reaped 2026-08-10.
Asking for `ps` output was still worth it — it made Codex state explicitly *"I cannot obtain it"*
at least once, which is honest — but the field is not evidence and never has been.

## T-005 — (historical) ESCALATED 2026-08-10: Codex reports "none" while leaking
**Four `bwrap`-parented pytest orphans found running simultaneously, the oldest at 4h56m**, across
work orders where Codex had explicitly reported `PROCESSES_LEFT_RUNNING: none` and, in one case,
"interrupted it cleanly". The field is unreliable — it reports intent, not state.

They had been competing for CPU with **every measurement taken in that window**, which plausibly
explains gate wall-clock creeping 11m24s → 12m49s and repeated G1 "unobservable" reports from
Codex's own runner.

**Do not trust `PROCESSES_LEFT_RUNNING`. Check `ps` yourself before AND after every Codex call,
and always before trusting a timing.** Kill only `bwrap`-parented pytest; never the
`antigravity-ide` python child.

## T-005 — Codex MCP leaks orphaned processes when its own call times out
Observed 2026-08-09: four `pytest tests/backend` runs, 29–40 minutes old, still executing under
`codex-linux-sandbox` → `bwrap` **after** the corresponding `codex-reply` calls had already
returned (Codex reported "exceeded the runner's 30-second process limit"). Codex returns on
timeout but does **not** reap the child.

Impact: five concurrent pytest suites on an i5-11300H starved the real regression run; they also
hold write access to `/home/shady/Vixana` for the sandbox's lifetime, so a long-running orphan can
still touch the worktree long after its work order closed.

**This is a CONTAINMENT flaw, not a reporting flaw** — distinct from Codex's three
evidence-misjudgement classes. The orphan can write to the worktree during a window when you
believe nothing is touching it, including during your own verification runs.

**Operational rule — PRE-FLIGHT, not just post-timeout.** Check `ps -eo pid,etime,comm` and reap
`bwrap`-parented pytest **before trusting any measurement**, whether or not a timeout was
reported: a work order that returns cleanly may still have left something running. Do not kill
the `antigravity-ide` python child — that is the user's IDE.

Consequence for the record: all pre-T-005 clean-worktree / scope assertions carry a caveat.
See [[decisions]].

## T-001 — Packaged Electron build cannot reach the backend
`frontend/electron-main.js:37` loads `vixana/dist/index.html` over `file://` and defines
no `/api` proxy, while the UI hardcodes `/api` (`vixana/src/app/lib/utils.ts:16`).
Dev mode works via `vixana/vite.config.ts:38`. **Real bug, zero WP0 relevance.**
Gate: whenever packaging/UI work resumes.

## T-002 — `joblib.load` survives in four files
`backend/model_registry.py:317,326`, `backend/portable_export.py:271,323,326`,
`backend/portable_notebook.py:270`. Not in the evaluator path today, but P0
"evaluator loads arbitrary code" is one import away.
**Gate: WP5 (restricted builder) / WP7 (process isolation) — must be resolved before
either passes.** No `pickle.load`/`torch.load` in first-party code.

## T-004 — `terminal_eval_contracts.py:106` emits float seconds, violating a FROZEN clause
**Owner: WP1 (re-scoped) — pulled forward from WP3. Still blocks WP8.**
Pulled forward because WP1 makes runtime canonicalization real, and this line sits in the
**one-shot `TerminalEvalLedger` entry** — the P0 one-shot guarantee path.

**Mechanism correction (verified, matters for how it's caught):** float seconds does **NOT**
trip `IntegerDomainError`. Measured: `1786000000.123` → `{"timestamp":1786000000.123}`,
canonicalizes cleanly. Only *integer nanoseconds* raises. So the failure surfaces at **schema
validation**, not canonicalization — which is worse, because canonicalization will happily
produce a **valid signature over a schema-invalid payload**. Canonicalization is not a type gate.

**Related gap found while checking this:** the declared bounds `0 .. 253402300799999` do not
discriminate units. An *integer seconds* value (`1786000000`) passes both canonicalization and
schema validation while being wrong by a factor of 1000 — a silent unit error the frozen spec
cannot catch. **Recommend raising `minimum` to `946684800000`** (2000-01-01 in ms), which puts
every second-scale value structurally below the floor. Fold into WP1.
`backend/brain/v5/terminal_eval_contracts.py:106` emits `"timestamp": time.time()` (float
seconds). The frozen schema requires **integer Unix-epoch milliseconds**
(`normative_schema_registry.md:95,96,147,205,224,324,351,501,522,542`;
invariant at `invariants.yaml:324`).

This is **live code contradicting a frozen contract clause**, not a style issue. Under
`rfc8785` a float timestamp canonicalizes without error but violates the declared type, and
a nanosecond timestamp would raise `IntegerDomainError` outright. The connected slice cannot
emit a conformant receipt until this is fixed.

Recorded as an invariant annotation only until now — **it needed a ticket with an owning WP,
or it would still be sitting there when the connected slice needs a conformant timestamp.**
No `time_ns()` exists in first-party code, so the ns hazard remains latent.

## T-003 — `backend/ruflo/swarm_config.json` is load-bearing, NOT deletable as-is
Requested for deletion as retired-architecture residue, but it is read at ~14 call sites:
`backend/main.py:96,318,505,820,1035,1727,1938,2319,4511,4593,4711,5799` and
`backend/llm/model_router.py:311-329`. It supplies live LLM routing, `scientific_loop`
config, and architecture-mode resolution. Loaders fall back to `{}` on absence
(`model_router.py:325,327`), so deleting it would not crash — it would **silently change
LLM routing and architecture defaults**. That is a worse failure mode than leaving it.
**Correct fix is a code work order** that lifts the live config out of the `ruflo/`
namespace and removes the `ruflo_available()` npx probe (`main.py:829-837`), then deletes
the file. Deferred until after WP0 remediation.

See [[architecture-reality]], [[decisions]].


## T-019 — UI renders `cancelled` and `paused_for_review` as "running"
`useRunPolling.ts:5-10` has branches for `completed`/`failed`/`blocked` only; everything else falls
through to `"running"`. **A user-cancelled run displays as actively working, indefinitely**, as does
one suspended awaiting human review. Frontend change (`WorkspaceStatus` is a TS union); deliberately
out of scope for WP3 step 4 so that step does not become a UI package.

## T-020 — resume teleports to intake; clause 27's entry state is never read back
`backend/main.py:4858`, commented *"Reset status/state to running"*, writes
`stage = "stage_1_data_reasoning"` unconditionally. A run paused at `S_FINALIST_FROZEN` resumes
claiming to profile data.

**The clause exists and is correct — only the read-back is missing.** The clause 27 amendment made
suspension *record* its entry state precisely to forbid the universal teleport; nothing reads it.
So the clause was gated, the digest re-minted, and **the production path that motivated the
amendment never changed.**

**This is the second instance of rule 0p** (an amendment is complete at the digest, not at the
runtime). The first was the custody layer. Worth treating the pattern as expected rather than
surprising: *every spec amendment needs a runtime obligation with its own check, or it lands only
in the document.*

Deferred from step 4 by ruling: restoring the recorded entry state is a resume-semantics behaviour
change on the HITL path, not subordination work. **Named in T-F's residual**, not ticketed as a
class. → its own package, after step 4.

> ⛔ **SUPERSEDED IN SHAPE, 2026-08-11 (WP3 step 5).** This ticket's fix — *read back the recorded entry state* — **cannot be written: there is no recorded entry state.** Nothing in production enters `S_PAUSED_FOR_REVIEW` (the escalation exception is never raised, `_pause_and_exit` has no callers), so `_pre_suspension_state` is never set and `resume_run` cannot pass its own preconditions. The line at `main.py:5041` is **unreachable, not merely unvalidated** — routing it through the funnel would turn T-C/T-F green while changing nothing. The obligation is now carried by the two-part check **T-L**, which fires the day a pause is wired without the read-back. Full evidence: [[wp3-step5-recon]].

## T-021 — V4 names `completed` with zero confirmation (forces the T-013 ruling)
`backend/main.py:2214` writes `stage = "completed"` for V4. `grep -c confirmation
backend/brain/v4/v4_pipeline.py` → **0**. `S_END` sits downstream of `S_CONFIRMATION` in the frozen
transition table, so **V4 cannot legitimately reach it.**

⛔ **Do not map V4 onto `S_END` to make the diff close.** That tells the machine a lie which closes
the diff and is invisible afterward — and it is the single most likely thing an implementation under
time pressure does here. The ruling is whether V4 is **retired, gated, or governed**; this is where
T-013 stops being deferrable. **Named in T-F's residual.** → ruling required before the fix.


## T-022 — `brain_v2_stage`: precedence AND whether it should exist
Frontend half of T-J. `vixana/src/app/lib/brain-governance.ts:205`
`firstValue(root.brain_v2_stage, root.stage, ...)` prefers the ungoverned field over the one step 4
subordinated. The backend twin (`governance_summary.py:170`) is fixed in step 4; this is not,
because it is the package's first UI edit **and sits on an unanswered design question**.

⛔ **Reordering may be the WRONG fix.** If `brain_v2_stage` is a legacy parallel to `stage` that the
subordination has made redundant, the correct action is removal, not re-ranking. Answering that by
accident inside a wiring order is exactly what we have avoided since `PreregisteredStabilityCatalog`.
**Both questions ruled together.**

## T-023 — retroactive 0ag sweep: what READS each governed field, and in what order
Every subordination this project has performed has been **writer-side**. The reader-side question
has never been asked once. `stage` turned out to be outranked by an unvalidated field in **both**
the backend and frontend governance views — so the entire step-4 exercise could have completed
successfully with the operator still seeing an ungoverned string.

**Sweep every field this project has governed** — `confirmation_outcome`, the terminal state,
`status`, the receipt fields — and for each, find its readers and check the precedence chain.
**A fallback chain is a silent authority ranking, and the ungoverned field sits first because it was
there first.** Nobody decided that; it is precedence by chronology, invisible to any writer-side
audit. See [[decisions]] 0ag.

## T-024 — ✅ CLOSED 2026-08-11, commit `04fc871`. Landed as ONE funnel, not four site edits
The pre-commitment named four sites. The implementation added `"completed"` to
`MACHINE_TERMINAL_STAGE_TARGETS` and routed every `set_stage` caller through it, so
`controller.py:952`, `controller.py:2662` and legacy-linear are covered **without `controller.py`
being edited at all**; V4's raw write and its dynamic-RHS callback are routed explicitly.
**Third time Codex's implementation improved on the order.**

⚠ **The pre-commitment's failure-signal was WRONG, and inherited work was nearly judged by it.**
It predicted `test_v4_pipeline_syncs_live_runtime_stage_on_completion` "must move", with
*"if the failing set is unchanged, the wiring is not in the path"* as the fallback. The test passes
unmodified — **necessarily**, because the same pre-commitment ruled that `S_END_UNGOVERNED`
projects to `COMPLETED`, making `state["stage"]` and `live_state.stage` invariant across the
change. Two paragraphs of one document contradicted each other and the later one was the signal.

**No existing check discriminated**, so reachability was probed directly: T-K is an AST check
(naming, not reaching — 0ad/0af), and the gate cannot see a state change the display hides.
Probe result: a V4 run arrives at `S_END_UNGOVERNED` with **exactly one** recorded
`s_intake → s_end_ungoverned` transition, `reason_code=RUN_COMPLETED_UNGOVERNED`, and
`confirmation_outcome=None`.

Residuals: **T-029** (the edge is legal for V5 too), **T-020** (T-F's remaining deferral),
**T-022**. Claim boundary held: three pipelines now *name* a terminal state that asserts no
confirmation. **They are not governed and their evidence is not separated** — clause 28's
non-comparability control is spec-only until an evidence-layer package implements it.

### T-024 (original) — three ungoverned pipelines can display `completed` (T-013 is bigger than "legacy")
Computed, not asserted: **8 terminal-label `set_stage` sites.** Five have defensible formal targets
(3 × `failed` → `S_FAILED`, 2 × `blocked` → `S_BLOCKED`). **Three do not, and all three are
`completed`:**

| site | pipeline |
|---|---|
| `main.py:4509` `run_legacy_linear_pipeline` | legacy linear |
| `controller.py:952` `run` | Brain V2 |
| `controller.py:2662` `run` | Brain V2 |

Plus `main.py:2338` `_run_v4_pipeline` (F3/T-021). **Four sites, three distinct ungoverned
architectures** — legacy linear, Brain V2, V4 — each able to display a successful terminal label
with no confirmation path at all.

Routing them to `S_END` requires **inventing a PASS**, which violates the explicit-value rule step 4
exists to establish. Routing them to `S_FAILED` **misrepresents a successful run**. There is no
correct answer inside step 4's scope; the missing decision is **T-013**, and it is not "the legacy
pipeline" — it is **three pipelines**. → ruling required. Supersedes the narrower T-021.


## T-025 — CLOSED 2026-08-11. WP1's evidence CONFIRMED, not corrected
**Result first: 24 attacks / 1 breach, byte-identical before and after.** See §outcome below.

## T-025 (original) — 8 remaining rule-0y sites: `except Exception` recording a pass
Found by the **AST** version of the 0y sweep at WP3 step 4 close. My first attempt at this sweep
scanned *the four lines after* the `except`, which matched the **next check's comment header** and
returned 15 sites, most of them noise. **A detector that over-reports is ignored, which is the same
outcome as not having one.** The AST version inspects the handler body itself: 9 real sites.

**Fixed:** `wp3_independent_state_attack.py` T-A — now catches `IllegalStateTransition` specifically,
with any other exception reported as NOT_EXERCISED. *"A refusal for the wrong reason is not evidence
the prohibition holds."*

**Remaining 8, all in already-committed suites:**
- `wp1_independent_runtime_attack.py` — 7 sites (`:203, :210, :221, :237, :245, :264, :281`), each an
  `except Exception` whose handler calls `repelled(...)`. So **any** error in an attack step is
  recorded as the defence working. WP1's headline result (24 attacks, 1 breach) rests partly on
  these, and **re-running the suite does not test them** — they would pass identically whether the
  control exists or not.
- `wp3_independent_artefacts_attack.py:215` — A-4. Guarded for `TypeError` already, but the
  constructor genuinely raises `TypeError` on `R(outcome="PASS")` because required arguments are
  missing, so **the PASS check has probably never run** (rule 0x — read the constructor before
  writing the fixture). Needs a correctly-constructed receipt before the outcome check means
  anything.

Not fixed in step 4: these are prior packages' evidence, and editing them silently would change what
those packages claim. → own package, re-run each suite after.

## T-026 — run both shape-detectors at package close, mechanically
Two rules describing code shapes now have detectors: **bare `except` recording a pass** (0y) and
**positional/offset comparison** (0ae). Both must run at **package close**, not on recall.

Evidence they are needed: recording 0ae did not stop me writing a positional comparison **in the
very next check**, and recording 0y did not stop 8 sites surviving across three packages.
**A rule in a notes file is a memory item; a detector is a control.** See [[decisions]] 0ae, 0y.


## T-025 outcome — the instrument was re-derived before the claim was restated
WP1's 24/1 is a **published result**, so tightening the instrument that produced it without
re-deriving the claim would have quietly restated history. Sequence used:

**1. Instrument before editing.** Patched `repelled()` to record `sys.exc_info()` and ran the suite
unmodified, to find out what each repel *actually* caught:

| caught | count |
|---|---|
| `SchemaValidationError` | 12 |
| `SigningConfigurationError` | 2 |
| **no exception at all** (reached `repelled()` via an `else`/comparison branch) | 7 |
| `TypeError` / `KeyError` / `AttributeError` / anything accidental | **0** |

**So every exception-based repel caught a TYPED GOVERNANCE EXCEPTION.** The bare excepts were a
**latent risk, not an active defect** — WP1's result is confirmed and now *stronger*, because it
rests on typed refusals rather than on "something went wrong."

**2. Then narrow the handlers** so it stays true: A3/A4 → `SchemaValidationError`, A7/A8 →
`SigningConfigurationError`, A5/A9/A10 → fixture failure is `NOT EXERCISED` (a `not_exercised()`
helper that reports a **breach**, since the suite's own header says non-exercise is a breach).

**3. Re-run and compare:** 24 attacks / 1 breach — **identical**. A2 remains the single known-open
breach (WP7).

### ⛔ My own probe was the thing that was wrong
I had written that A-4's PASS check "has probably never run". **That was false, and it came from my
own malformed probe:** I called `R(outcome="PASS")` with no receipt, got Python's missing-argument
`TypeError`, and inferred the *attack* had the same defect. The attack calls it correctly —
`R(cr, outcome="PASS", reason_code=...)` — and instrumentation shows it reaches the constructor's
own `ValueError("confirmation failure outcome must be FAIL or INCONCLUSIVE")`.

**A diagnosis drawn from a probe I wrote carelessly, asserted about code I had not instrumented.**
Same shape as the 6-vs-14 grep and the 8-vs-9 count: **the error was never in the code, it was in
the thing I measured it with.** Narrowed anyway, so an unrelated `ValueError` can no longer pass.

**Rule 0y detector now reports 0 sites across all suites.** Artefacts still 6/6.


## T-027 — extract-validator cannot verify runtime conformance (accepted weakening)
`validate_wp0_pack.py`'s runtime conformance check imports `backend.brain.v5.run_state`. T07
extracts **only** the 15 pack files, so in a portable extraction there is no runtime and the check
degrades to a labelled `[SKIP]` with the RESULT line changed to *"ALL PACK-LOCAL VALIDATION TESTS
PASSED — RUNTIME CONFORMANCE NOT VERIFIED IN THIS EXTRACTION"*.

**Ruled 2026-08-11: accept, ticket, do not chase.** The labelled skip is the correct handling — a
silent skip printing a full all-clear would be `WP0-AMEND-UNGOVERNED-001`'s own defect one level up.
The residual is honest and now visible: **the portable pack carries a weaker guarantee than the
in-repo run.**

Improvement, when it is cheap: an extract-validator accepting a supplied `backend/` path.
**Depth limit applied deliberately** — this is the thread that would otherwise consume a package.


## T-018 scope addendum — the four entry-point `target_metric` values
`regression/run_suite.py:74` = 0.75; `run_live_v5_run{1,2,3}.py:32` = **0.90**.

**Not library coupling** — they are where a *caller supplies the wrong contract*. The fix must make
it **hard to pass an aspirational number where a preregistered floor belongs**: different parameter,
different type, or a required provenance field, so that "the number I hope for" cannot be spelled
the same way as "the number I committed to before seeing results".

> **The generality prerequisite is ONE ticket.** The R0 sweep found zero row-count constants and
> zero real dataset couplings in `backend/`, so nothing else blocks dataset independence.
> **T-018 is the gating item for agentic Stage 0**, not one entry on a list.
