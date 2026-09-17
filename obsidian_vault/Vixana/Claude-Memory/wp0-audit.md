---
name: wp0-audit
description: "WP0 v13 contract pack audit result — REJECT, with the three defects that block the freeze"
metadata: 
  node_type: memory
  type: project
  originSessionId: cf4529d8-43be-470f-a965-57c51b53855c
---

# WP0 v13 audit — 2026-08-09 — GATE DECISION: **REJECT** (defects since remediated, see below)

## ⚠️ ARCHIVE DIGEST LINEAGE — two byte-sets answer to "v13". Do not confuse them.
| Digest | Size | Status | Why |
|---|---|---|---|
| `ff6a22adc863460f5088ff818886b18ec8c104685ceea847a3647a5a1d9d078d` | 43,171 | **SUPERSEDED** | The audited pack. Contained D1–D5. Preserved at `/home/shady/Vixana/wp0_v13_superseded_ff6a22ad/`. |
| `fd00a97aa58161b6d4562b1b7fb1a90357345a8fb2a4085d87aed01a1d8aee48` | 46,349 | SUPERSEDED | Post-remediation (WP0-CANON-001). D1–D5 fixed. |
| `64c1969f3cb8e504de3f986085d9a061c2014a1dddc4625e204e2c57dde8d675` | 51,207 | SUPERSEDED | WP0-AMEND-BIND-001 — clause 26, one-time bindings. Preserved at `wp0_v13_superseded_64c1969f/`. |
| `9bca468214ad97873c113ee16448774e288f8ac0b689397a0791e47444416818` | **52,879** | **CURRENT** | WP0-AMEND-STATES-001 — clause 27, terminal outcome states + suspension. Validator **296 `[OK]`**. |

**Lineage is now four deep.** Each amendment kept the v13 label deliberately — all were contract
*completeness* defects, never transfer defects. Superseded bytes are preserved for every step.
⚠️ `wp0_remint_failed_attempts_2026-08-10/` holds two **invalid** intermediate re-mint attempts,
moved out of the superseded directory so nobody mistakes them for canonical bytes. They are debris,
retained rather than deleted, and are **not** any version of the pack.

Transport zip: superseded `244478e1…` (43,401) → current `cea0f4cbea4ab0a832790434f03ffa39cdfda92710dfedadef352bfc4e19f32c` (46,579).
Version label deliberately **not** bumped: these were contract defects, not transfer defects.
**Any size other than 43,171 or 46,349 is wrong.** The old 43,170 / 43,180 claims were always wrong.

## Remediation status (verified independently 2026-08-09, WO WP0-CANON-001)
D1 D2 D3 D4 D5 — all **fixed and independently reproduced**: validator exits 0 with 284 `[OK]`
(was 90), including with `node` stubbed to exit 127 and from a fresh extract outside any git repo.
`9007199254740993` / `9007199254740992` / `2^64+1` all raise `IntegerDomainError`; legitimate
`1780` canonicalizes normally; lone surrogate rejected; 13/13 digests; `controlling_plan_digest`
now matches the real plan bytes `9a8680d0…`. Canonicalizer is `rfc8785==0.1.4`, zero `subprocess`.

## ⛔ THE 16-FAILURE REGRESSION RESULT IS NOT A MEASURED BASELINE
`16 failed / 758 passed / 1 skipped` (36m31s, 2026-08-09) is the post-WP1 state. **There is no
pre-WP1 measurement to compare it against.** Causal chain, so this is never later mis-cited:
1. Collection was blocked entirely by the `Tuple` NameError until it was fixed — so no suite
   result exists from before WP1 landed.
2. A clean baseline worktree at `08c8966` was built and abandoned: that commit lacks the
   ~3.5 GB of untracked runtime modules, so it manufactures false failures.

**The 16 failures are attributed to pre-existing causes by ARGUMENT (blast-radius analysis),
not by measurement.** Defensible to proceed on; not defensible to later cite as "we baselined WP1".

## ⛔ THE RETIRED ACCURACY TARGET IS INSIDE THE GOVERNANCE LAYER — quote verbatim
> **Confirmation currently passes or fails a study on `score < self.target_metric`
> (`v5_pipeline.py:1262`) — an aspirational target — where BL21-CLAUSE-17 requires a preregistered
> absolute-floor contract. A legitimate, well-generalising pipeline at 74% would be TERMINATED at
> confirmation for missing a number the project explicitly refuses to promise.**

The brief forbids accuracy-target-driven stopping and guarantees no accuracy number. The retired
90%-target thinking is therefore sitting **inside the governance layer, deciding whether studies
live or die.** Tracked as **T-018**, scoped with T-016 (both need preregistration infrastructure).

## ⛔ PREPARATION ARTEFACTS ARE NOT EXECUTION EVIDENCE — quote verbatim
> **A committed partition that is never evaluated is indistinguishable, in the evidence package,
> from one that was. The evidence lies without anyone lying.**

Live case: `v5_pipeline.py:304` carves `df_confirmation` and commits it at `:312-313` with a row
count and content digest. **It is never evaluated.** An auditor reading the evidence package sees
confirmation carved and committed, with **no way to tell the event did not happen.**

**A new failure shape.** Prior instances were a control *absent*, *unwired*, or *wrong*. This is a
control whose **artefact of having run exists without it running.**

**Diagnostic question for every future package:**
> ***Does this evidence distinguish the control RUNNING from the control being PREPARED?***

**Commitments, ledger entries, reservations and partition carvings are all preparation artefacts.
None of them attests to execution.** Require an artefact that can only exist *after* the control
ran — a signed receipt over the result, not over the inputs.

## ⛔ THE 82.87–85.20% RANGE IS **INVALID**, NOT MERELY UNATTRIBUTABLE — quote verbatim
> **The 82.87–85.20% range was computed over the 696 rows whose target column contains row
> indices rather than labels. It is not unattributable — it is invalid. There was no target to
> score against.**

Verified 2026-08-10 from the dataset bytes ([[dataset-facts]]): those 696 rows carry `Drafted`
values 2781…3476, exactly the sequential range, **each equal to its own row index**. A model
scored on them was graded against its own position in the file.

**This resolves the 556-vs-696 conflict open since the original handoff.** The two numbers were
the same artefact seen from opposite sides: the 2,781 "repaired" total was never a decision, just
the count of rows retaining a usable label; the "696-row holdout" was never a holdout, just the
corrupted remainder. **Ruling: exclude at Stage 0 as a typed intake finding, never a silent drop.
Do not attempt recovery — the original labels were overwritten, not corrupted-but-inferable, and
anything reconstructed would be a guess entering the training set.**

The ~71% and 80.80% figures keep their weaker status below: **unattributable**, not invalid.

## ⛔ ATTRIBUTION CEILING — quote verbatim. This qualifies EVERY score this project has recorded.
> **Under default settings the production pipeline does not partition at all. The 1,780 / 445 / 556
> three-way split exists in specification and in test-only modules; no production path has ever
> produced it.**

`disable_internal_holdout` defaults to `True` (`v5_pipeline.py:254`), so the default branch sets
`df_holdout = None` and puts all rows into nested CV. The two-way `train_test_split` at `:265-271`
is the non-default branch. Neither branch produces the three-way split.

**Consequence: the ~71% baseline, the 82.87–85.20% range, and the retired 80.80% are
UNATTRIBUTABLE — not merely unverified.** None of them can have come from the architecture as
specified, because the architecture as specified has never run. "Unverified" implies a number
awaiting confirmation; "unattributable" is stronger and correct: there is no protocol to attribute
them to. Do not compare them, and do not treat any of them as a baseline for a governed run.

## ⛔ COMPLETENESS CEILING — quote verbatim, alongside the claim ceiling below
> **The WP0 freeze certifies the canonical-bytes layer of the contract as written. It does not
> certify that the contract is complete: `BIND_FINALIST` / `BIND_TERMINAL_ARTIFACT` were absent
> from the frozen pack and added by amendment at WP2.**

**WP0's audit asked whether the pack was internally consistent and tamper-evident. It never asked
whether it was complete.** Those are different questions and only the first was tested — 284 `[OK]`
checks all verify internal cross-references, not coverage of the architecture. A contract can be
perfectly self-consistent and still be missing a control.
**This must inform how WP3+ gates are written: add a completeness check, not just a consistency check.**

## ⛔ CLAIM CEILING — quote this whenever WP0's freeze is cited
> **The WP0 freeze covers canonicalization and digest binding only. Signature and custody
> trust are UNPROVEN until independent attack at WP2 and WP6.**

**Stronger true statement, one notch tighter:** the entire receipt architecture is
**specification plus a demo living inside its own validator**. There is no runtime
implementer — `rfc8785` appears only in `validate_wp0_pack.py`, and there is no Ed25519
anywhere in `backend/`. **WP0 froze bytes that no production code currently produces.**
A frozen contract with no runtime implementer is a design document with good tests.
The gap between *frozen* and *implemented* is exactly where this project's earlier
reported-vs-verified failures came from. Closing it is re-scoped WP1 ([[decisions]]).

Saying "WP0 is frozen" without that qualifier is overclaiming. WP0 frozen certifies the
**canonical-bytes layer**, not the **receipt-trust layer**. This is the drift that becomes
"the receipts are verified" three sessions from now.

## GATE: **WP0 = FROZEN** (2026-08-09), scope stated
Independent adversarial boundary audit — **written by Claude, not by the pack's implementer**,
with expectations derived from RFC 8785 (safe-integer domain |n| ≤ 2^53−1), not from the
implementation under test: `docs/wp0_independent_boundary_audit.py`.
**117 checks, 0 failures**, also passing from a fresh archive extract with `node` unavailable.

Covers what T01–T09 did not: values straddling ±(2^53−1) from both directions, the boundary
values themselves, negative overflow, exact-digit round-trip of accepted integers, a collision
sweep over distinct unsafe integers, unsafe integers nested at depth 1/3/5 and inside arrays
within `hyperparameters` / `feature_plan` / `search_fold_protocol`, a key-ordering permutation
sweep, sibling-masking cases, and a guard that legitimate floats are NOT over-rejected.

**Residual, explicitly not covered by the freeze:** the Ed25519 mutation sweep, custody
concurrency, overlap and cloned-authorization negative suites remain **author-written**. They
become live in WP2 (custody) and WP6 (receipt trust) and must be attacked independently there.
Freezing the contract is not system acceptance.

---
## Original audit findings (historical — all now remediated)

## Bytes settled (VERIFIED, do not re-derive)
- `vixana_wp0_contract_pack_v13.tar.gz` = **43,171 bytes**, SHA-256 `ff6a22adc863460f5088ff818886b18ec8c104685ceea847a3647a5a1d9d078d`.
  The `ff6a22…` claim **holds**. Sizes 43,170 / 43,180 were wrong; 43,171 is authoritative.
- Transport zip = 43,401 bytes, SHA-256 `244478e1619f99c02158baed10db721f3bc4b9e3bd9aaec81ec8b20af2294c3e`, contains exactly one inner gzip.
- Three identical copies exist: `/home/shady/Vixana/`, `/tmp/`, `.gemini/antigravity-ide/brain/c3a9628e-…/`. All byte-identical.
- Inner tar: 204,800 bytes, 14 regular files + 1 root dir, **no** traversal/absolute paths/symlinks/duplicate members.
- **13/13 stored digests verified independently** from a fresh extract. Manifest is correctly non-recursive.
- Fresh extract is byte-identical to `docs/v6_governance_wp0/` in the repo.
- `validate_wp0_pack.py` runs from a fresh extract: **exit 0, 90 [OK], 0 real failures.**

**Transfer is no longer the problem. The package arrived intact. The defects are substantive.**

## Blocking defects (all VERIFIED by executed probe, not inference)

### D1 (P0) — Signature collision via silent integer truncation
`jcs_canonicalize_node` round-trips through `json.dumps` → `node JSON.parse`. Integers beyond 2^53 are
silently coerced to the nearest double.
`canon({"rows":9007199254740993}) == canon({"rows":9007199254740992})` → **True**.
Two distinct payloads produce one signature. There is **no domain policy** rejecting out-of-range integers.
Worse: the pack's own Test Vector 2b *asserts this truncation is correct* and logs `[OK]`.
The brief required the opposite — an explicit rejection policy. The package tests the *formatting*
and mistakes it for the *policy*. This defeats P6 (typed artifacts) and the whole receipt chain.

### D2 (P0) — Canonicalization depends on an unpinned external `node` binary
`validate_wp0_pack.py:147` shells out: `subprocess.check_output(["node","-e",js,json.dumps(obj)])`.
No `shutil.which` guard, no version pin, no hermetic fallback. Consequences:
- Canonical **signing** bytes are produced by whatever `node` is on `$PATH`.
- When `node` is absent, `verify_governance_receipt` returns **`False`** (swallowed by a bare
  `except Exception`) — a *tooling absence* is indistinguishable from a *forged signature*. Violates P2.
- Object is passed via `argv` → ARG_MAX ceiling on large receipts.
- Makes WP1's "cross-process golden vectors" unachievable as specified.

### D3 (P1) — Lone surrogates not rejected
`canon({"\ud800":"x"})` returns `{"\ud800":"x"}` instead of raising. The brief explicitly requires
lone-surrogate rejection.

### D4 (P1) — Dangling controlling-plan reference
`wp0_artifact_digests.json.controlling_plan_digest = 71f58e1a7c3a…`.
No file in the repo hashes to it. The handoff plan now hashes `9a8680d07943d8f6afd8deed3a2f0dab792e64d8f2c31dac6da6f6aedb905e19`
(edited 2026-08-09 00:51, after the manifest was built 2026-08-06). The binding is broken.

### D5 (P2) — Worktree-manifest scope wording still overstates
`inspected_worktree_manifest.json` has no clause stating that an extraction outside the source repo
**cannot** recompute HEAD/branch/diff/lock bytes. This was a v12 complaint, only partly addressed.

## Correct remedy
Fix D1–D5, **do not bump the version label** (these are not transfer problems) but **do mint a new
archive digest**, since bytes change. Correctly passing validator output is not architecture acceptance.

See [[architecture-reality]], [[active-task]].


## CEILING — three of Vixana's four pipelines can complete with no confirmation
Established 2026-08-10 during WP3 step 4. **True throughout the project; only now expressible.**

Computed, not asserted: of the 8 terminal-label `set_stage` sites, **three write `completed` from
pipelines that have no confirmation path at all** — `main.py` `run_legacy_linear_pipeline`, and
`controller.py` `run` (Brain V2, two sites) — plus `_run_v4_pipeline`. Three distinct ungoverned
architectures: **legacy linear, Brain V2, V4.**

> **Every guarantee the confirmation machinery provides holds of V5 and of nothing else.**
> V5 is the default path, **not the only reachable one.**

So any claim of the form *"Vixana cannot reach a terminal partition without a PASS"* must be read as
*"V5 cannot"*. The other three complete successfully, display `completed`, and emit artefacts,
having never confirmed anything. **Quote this alongside the attribution ceiling.**

### Ruling — `S_END_UNGOVERNED` (→ `WP0-AMEND-UNGOVERNED-001`, fifth digest)
A successful ungoverned pipeline gets **neither** `S_END` **nor** `S_FAILED`.
- `S_END` sits downstream of `S_CONFIRMATION`, so mapping onto it **invents a PASS that never
  happened** — the exact lie step 4 exists to make impossible, and **invisible afterward because
  `S_END` is the correct-looking answer.**
- `S_FAILED` **misrepresents a run that succeeded on its own terms.**

The honest third option: these pipelines complete, and their completion **carries no confirmation
guarantee**. A state that says so is accurate rather than a compromise — and it makes **the
ungoverned surface visible in the state machine itself rather than tracked in a ticket**, which is
what stops T-013's drift from repeating.

Clause requirements:
1. `S_END_UNGOVERNED` is **terminal — no outgoing transitions** — with a distinct reason code.
2. It **MUST NOT** be reachable from `S_CONFIRMATION`; and `S_END` **MUST NOT** be reachable from
   any pipeline lacking a confirmation event.
3. ⛔ **Evidence bearing `S_END_UNGOVERNED` MUST NOT be compared against evidence bearing `S_END`.**

**Clause 3 is the load-bearing one.** Without it a governed and an ungoverned completion produce
**comparable-looking artefacts**, and the attribution problem reappears one layer up — the same
shape as a committed-but-never-evaluated partition. See [[tickets]] T-024, [[decisions]].


## WP0-AMEND-UNGOVERNED-001 — landed 2026-08-11
> ⛔ **CORRECTED 2026-08-11 FROM BYTES: THE FIFTH DIGEST WAS NEVER BUILT.** The on-disk archive is
> still **`9bca4682`, 52,879 bytes, mtime Aug 10 06:37**, and its contents are the **14-file
> pre-amendment set** — it does not contain `wp0_deferred_obligations.json`. No
> `wp0_v13_superseded_9bca4682/` exists. **`30ac9bb7` is a number that was written down, not an
> archive that was produced.** The amendment re-minted the per-file digests inside
> `wp0_artifact_digests.json` and recorded a lineage entry without rebuilding the pack.
> **Do not cite `30ac9bb7` as a pack state.** → **T-028** in [[tickets]].

Digest lineage as actually realised: `ff6a22ad` (43,171) → `33fc95f6` (46,349) →
`64c1969f` (51,207) → **`9bca4682` (52,879 — current on disk)** → ~~`30ac9bb7`~~ **NEVER BUILT**.

Adds `BL21-CLAUSE-28` / `INV-28` / `TC-UNGOV-01` / `TC-UNGOV-02` / `S_END_UNGOVERNED`.
Pack file set **14 → 15** (new `wp0_deferred_obligations.json`); invariants **27 → 28**;
states **15 → 16**; closure rows **27 → 28**; test IDs **40 → 42**.
Validator exit 0, T05 (node-absent) and T07 (fresh extraction) both OK.

### ⛔ THE STRUCTURAL CHANGE — this gate now reads the runtime
**Before this amendment the WP0 validator compared spec documents to each other and never imported
the runtime at all.** That is precisely how `WP0-AMEND-STATES-001` shipped with **15 states in the
spec and 11 in `RunState`** — a drift no gate could see, and whose constrained-resume requirement
is *still* **UNREACHABLE** by production two packages later (T-020/F1).

> ⛔ **CEILING CORRECTED 2026-08-11 (WP3 step 5): "unread" → "UNREACHABLE".** The two words license
> different claims, and the weaker one flatters the runtime. *Unread* implies something records an
> entry state and nothing reads it back. The truth is that **no production path reaches any of it**:
> `VixanaPauseEscalationException` is defined and never raised, `_pause_and_exit` has no callers,
> `run_state.json` has two readers and zero writers, and the only transition into
> `S_PAUSED_FOR_REVIEW` sits inside a dead `except` block. The correct clause, correct guard,
> correct table and correct enforcement all exist, and nothing reaches them.
> Evidence: [[wp3-step5-recon]]. Now carried by the two-part check **T-L**.
>
> ⚠ **The frozen pack says "unread".** `vixana_baseline_2_1_normative_spec.md:218` carries the
> weaker word, so the pack holds a statement **weaker than the truth**. That is **not a defect in
> the pack and not grounds to reopen it** — this pointer is the fix. A future reader who finds both
> should treat **this file as current** and the pack's wording as superseded.

The amendment adds a runtime conformance section that splits the obligation:

1. **Vocabulary conformance is NOT deferrable.** `RunState` must contain exactly the spec's states —
   both directions, so an unspecified runtime state also fails.
2. **Reachability IS deferrable, as a TWO-PART condition** read from
   `wp0_deferred_obligations.json`: *the gap exists* **AND** *the owning ticket is open*.

**Proved to fail in both directions before being trusted** (rule 0ab — an assertion never observed
failing is untested in the direction that matters):
- ticket marked `CLOSED` while unreachable → *"T-024 is CLOSED but S_END_UNGOVERNED is still
  unreachable — the deferral has outlived its owner"*
- an edge added while the ticket is `OPEN` → *"S_END_UNGOVERNED is REACHABLE from ['S_REPORT_FROZEN']
  while T-024 is still OPEN"*

### Portability tension, resolved honestly
T07 extracts **only** the pack, so there is no `backend/` to conform to. The check degrades to a
labelled `[SKIP]` **and the RESULT line changes** to *"ALL PACK-LOCAL VALIDATION TESTS PASSED —
RUNTIME CONFORMANCE NOT VERIFIED IN THIS EXTRACTION"*. Per rule 0z a checker's all-clear must be
conditional: a silent skip that still printed the full all-clear would be the same defect this
amendment exists to fix, one level up.

**Runtime today:** `S_END_UNGOVERNED` exists in `RunState` and `TERMINAL_STATES`, with **no
inbound or outbound edges**. T-024 wires the three confirmation-less pipelines to it.


## ⛔ CEILING — the typed-proposal boundary is ADVISORY UNTIL ISOLATION LANDS
Recorded 2026-08-11, **before** agents enter the spine, at the owner's instruction. Verbatim:

> **The typed-proposal boundary is advisory by convention, not enforced, until isolation lands.**

Agents enter at the **kernel package**; process isolation comes **much later**. **A2** (no
caller-identity gate — agent-context code obtained a valid signature) and **C2b** are open, so
**anything in-process can mint authorizations and sign payloads.**

"Agents propose, deterministic services commit" is therefore a **design convention that the runtime
does not enforce**. An agent that calls the signer directly gets a valid signature. Nothing rejects
it for being an agent.

**No governance claim about agent authority limits may rest on anything before isolation lands.**
Quote this alongside the attribution ceiling and the three-of-four-pipelines ceiling whenever agent
authority is described. Owners: **WP7** (A2 + C2b, must close together).
