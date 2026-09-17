# Instrument lifecycle record

Applicability metadata for frozen instruments. A change-aware runner **must consult this record**
before interpreting a raw result. Raw execution may legitimately fail; that result is interpreted
through the entries below, never taken at face value.

> **STANDING RULE (owner, 2026-08-12).** A frozen check that correctly asserts a revision-bounded
> state remains **valid historical evidence**. When authorised later work intentionally changes that
> state, record the check as **SUPERSEDED**, name its successor, and preserve both artifacts. Never
> silently tolerate it, never rewrite it, and never count it as a current pass or failure.

## Categories of a hardcoded count

Not every hardcoded count expires. Each must declare which category it belongs to:

| category | meaning | example |
|---|---|---|
| **immutable historical snapshot** | records a state at a moment; never re-evaluated as current | — |
| **revision-bounded invariant** | true until an authorised package changes the state; needs an explicit successor | **V-1 / V-H** |
| **maintained current commitment** | updated only after independent derivation, by the reviewer | `EXPECTED_MISSING` in `agent_contract_conformance_attack.py` |

---

## V-1 / V-H — SUPERSEDED BY V-2 / E-K

| | |
|---|---|
| **frozen attack** | `docs/v1_agent_contracts_attack.py` |
| **digest (md5)** | `f087dc5b8d8b7a7cf1d955745999133d` |
| **category** | revision-bounded invariant |
| **valid at** | `db7bd5a` (V-1 close) |
| **superseded at** | V-2 (`EvidenceBundle` built to §5.1 and wired) |
| **successor** | `docs/v2_evidence_bundle_attack.py` :: **E-K** |
| **status** | **SUPERSEDED** — not failed, not invalidated |

### Original proposition

> The residual conformance gap is exactly **14**, composed of `EvidenceBundle` 13 + `AgentDecision`
> 1 (`proposal_ids_considered`). *"A residual of 13 means the withheld field was built."*

This was **correct, applicable and passing** when V-1 closed. Later authorised work does not
retroactively weaken that evidence.

### The authorised change that ended its applicability

V-2 builds all 14 `EvidenceBundle` fields in `context_packet.py` and removes the legacy dataclass
from `agent_kernel.py`. The residual gap is intended to become **1**. V-H asserts it is 14. Both
cannot hold, and V-2's is the current one.

### Observed raw rerun result

```
[FAILED] V-H RESIDUAL GAP IS NOT 14: derived 15, shape {'AgentDecision': 1, 'EvidenceBundle': 14}
10 checks - 8 PASSED, 2 FAILED, 0 NOT_EXERCISED
```

The `15` arises because V-H's `_AUTH` map pins `EvidenceBundle` to `agent_kernel.py`, where the class
no longer exists. **This is not why it is superseded.** Had the map searched `backend/` generally it
would read `1`, which is equally ≠ 14. **V-H is unsatisfiable after V-2 by construction, however it
addresses.** The map staleness is incidental; the snapshot expiry is the cause.

### Successor proposition — V-2 / E-K

> The registry holds exactly **one** OPEN entry, and it is **T-048** ·
> `AgentDecision.proposal_ids_considered`. T-043 (`EvidenceBundle`) is CLOSED.

### Preservation

`docs/v1_agent_contracts_attack.py` remains **byte-identical**. Its `_AUTH` map is not repaired, its
expected count is not changed, no `xfail` is added, and raw execution is not made green.

### How to report V-1 from here

```
Historical V-1 acceptance at db7bd5a:
  - 9 valid blind checks: PASS
  - V-G: INVALIDATED

Current applicability after V-2:
  - 8 continuing checks: PASS
  - V-G: INVALIDATED — wrong instrument when written
  - V-H: SUPERSEDED BY V-2 / E-K — valid snapshot whose scope ended
```

⛔ Never as a fraction. The two reports are **distinct** and both are true: the historical record of
what V-1 established, and the current applicability of each check.

---

## V-1 / V-G — INVALIDATED (distinct disposition, recorded separately)

Full record: `docs/v1_erratum_vg_invalidated.md`.

**V-G was wrong when written** — it probed reachability by constructing each contract with a single
field, asserting *"individually sufficient"* while claiming to test *"reachable"*. That is a
different category from V-H, which was right when written and whose scope simply ended.

| | V-G | V-H |
|---|---|---|
| correct when written? | **no** | **yes** |
| disposition | INVALIDATED | SUPERSEDED |
| successor | coverage N-I | V-2 E-K |

---

## V-3 / W-K — INVALIDATED — UNFALSIFIABLE METHOD

| | |
|---|---|
| **frozen attack** | `docs/v3_deterministic_loop_attack.py` |
| **digest (md5)** | `3f1221360e41444743b298698950e563` |
| **category** | instrument defect — the method cannot license the proposition |
| **status** | **INVALIDATED** · reason code **UNFALSIFIABLE METHOD** |
| **successor** | `docs/v3_critique_repair_coverage.py` (post-implementation coverage) |

### The intended proposition — which is CORRECT and remains in force

> Budget exhaustion stops honestly; the default is **one critique**; **at most one repair** without
> materially new evidence.

Nothing is wrong with what W-K asserts. V-3's required-behaviour list names both limits explicitly.

### The method

```python
if int(getattr(r, "critique_rounds", 1)) != 1:  ...
if int(getattr(r, "repairs", 0)) > 1:  ...
```

It reads two fields off the result. In the implementation those fields are **hardcoded literals at
both construction sites** — `critique_rounds=1, repairs=0` at `agent_loop.py:316` and `:394`. The
`reasoning_budget={"max_critiques": 1, "max_repairs": 1}` at `:293` is declarative metadata that
nothing consults.

### The perturbation that failed to move it

Raising the caps to `{"max_critiques": 3, "max_repairs": 4}` changed **nothing**. W-K stayed green.

> **A check that reads a constant asserts the constant, not the property.** The pass carried no
> evidence: it was true because the values could not vary, not because a limit was enforced.

### Why this is INVALIDATED and not a fourth disposition

Same disposition as V-G, **different reason code**:

| | V-G | W-K |
|---|---|---|
| reason code | WRONG INVARIANT | UNFALSIFIABLE METHOD |
| failure mode | contradicted correct code | silently permits incorrect code |

`INVALIDATED` means *the instrument cannot license its claimed proposition*. Both qualify.

### Preservation

`docs/v3_deterministic_loop_attack.py` remains **byte-identical**. W-K is not edited, not removed,
not given an `xfail`. Raw execution may still show it passing; that result is interpreted through
this record and **must not be counted as evidence for the critique or repair limits**.

---

## V-3 / W-H — VALID, RETAINED

Recorded because it was briefly suspected and the discrimination is worth keeping.

An initial perturbation (admitting a proposal at the loop's general rejection path,
`agent_loop.py:360`) failed to move W-H. That was a **mis-aimed mutation**: `inject_invalid_proposal`
is handled at `:365` by a separate branch. Perturbing the predicate **actually responsible** —
admitting the placeholder instead of letting `_validate_admission` reject it — turns
**W-H red and only W-H**.

> **A perturbation that fails to move a check is not yet evidence about the check. It is evidence
> about the perturbation until the responsible predicate is identified.** W-K and W-H produced the
> same initial symptom and had opposite causes.

---

## V-1 / V-E — SUPERSEDED BY V-3 / declaredness coverage D-A

| | |
|---|---|
| **frozen attack** | `docs/v1_agent_contracts_attack.py` |
| **digest (md5)** | `f087dc5b8d8b7a7cf1d955745999133d` |
| **category** | revision-bounded invariant |
| **valid at** | `db7bd5a` (V-1 close) |
| **superseded at** | V-3 (`proposal_ids_considered` declared and loop-derived) |
| **successor** | `docs/v3_declaredness_coverage.py` :: **D-A** (and V-3 **W-O** for the registry) |
| **status** | **SUPERSEDED** — not failed, not invalidated |

### Original proposition

> `AgentDecision` carries 9 of its 10 missing §5.1 fields, and
> `proposal_ids_considered` is **ABSENT**. T-048 closes at 9 of 10.

**Correct, applicable and passing at V-1.** Asserting the absence was the honest encoding of the
V-1 ruling: the spec wants references, and at V-1 no `Proposal` ids were minted on that path, so
declaring the field would have produced a green registry over an unmet obligation.

### The authorised change that ended its applicability

**V-3 is the package that mints them.** Proposals now receive deterministic, attributable,
content-derived ids, the supervisor receives them, and `proposal_ids_considered` is supplied at
construction from the admitted-proposal ledger. The premise V-E rests on has expired.

> The clearest evidence is V-E's own failure text: *"no Proposal ids are minted on that path"*.
> V-3 mints them. **A check can outlive its own stated rationale, and this one says so out loud.**

### Observed raw rerun result

```
[FAILED] V-E AgentDecision: `proposal_ids_considered` IS PRESENT and must not be.
10 checks - 7 PASSED, 3 FAILED, 0 NOT_EXERCISED
```

Three failures, three dispositions: **V-E SUPERSEDED**, **V-G INVALIDATED**, **V-H SUPERSEDED**.

### Preservation

`docs/v1_agent_contracts_attack.py` remains **byte-identical**. V-E is not edited, not removed, no
`xfail`, raw execution not made green.

### How to report V-1 from here

```
Historical V-1 acceptance at db7bd5a:
  - 9 valid blind checks: PASS
  - V-G: INVALIDATED

Current applicability after V-3:
  - 7 continuing checks: PASS
  - V-E: SUPERSEDED BY V-3 / D-A — valid ruling whose premise V-3 ended
  - V-G: INVALIDATED — wrong instrument when written
  - V-H: SUPERSEDED BY V-2 / E-K — valid snapshot whose scope ended
```

---

## conformance / CONTROL — SUPERSEDED BY V-3 / C0 ZERO-GAP CONFORMANCE GUARD

| | |
|---|---|
| **instrument** | `docs/agent_contract_conformance_attack.py` |
| **digest (md5)** | `7060130dcd431fc004e20783f1ef1e82` |
| **category** | revision-bounded invariant |
| **valid at** | the entire nonzero-gap phase, 87 → 1 |
| **superseded at** | V-3 (final real gap closed; T-048 discharged) |
| **successor** | `docs/c0_zero_gap_conformance_guard.py` (**C0-A .. C0-G**) |
| **status** | **SUPERSEDED** · reason: valid nonzero-gap anti-vacuity precondition ended by authorised closure |

### Original proposition

> The derived gap is **non-zero**, so that *"every missing field has a registry entry"* cannot pass
> over an accidentally empty derived set.

A correct anti-vacuity precondition for the whole nonzero-gap phase.

### The authorised change that ended its applicability

V-3 closed the final real gap. **A red check is not itself success** — the successful event is the
independently verified transition to zero; the old control is now revision-inapplicable.

### Observed raw rerun result

```
[FAILED] CONTROL NOTHING IS MISSING: the derived gap is zero, which would make an
         empty registry trivially correct.
[passed] T-B every one of the 0 derived missing fields has a registry entry
```

⛔ **T-B is now VACUOUS.** It remains logically PASS while the derived gap is empty; **that pass must
never be cited as zero-gap conformance evidence.** C0 supplies the evidence instead. T-C..T-F still
discriminate, so the registry survives as a **sealed regression ledger**.

### Preservation

The instrument stays **byte-identical**. CONTROL is not edited, not removed, no `xfail`.

---

## V-2 / E-K — SUPERSEDED BY V-3 / W-O

| | |
|---|---|
| **frozen attack** | `docs/v2_evidence_bundle_attack.py` |
| **digest (md5)** | `9d4051c944f2006e3d15498a99cd0225` |
| **category** | revision-bounded invariant |
| **valid at** | `b57b3d1` (V-2 close) |
| **superseded at** | V-3 (T-048 discharged; registry 1 → 0) |
| **successor** | `docs/v3_deterministic_loop_attack.py` :: **W-O** |
| **status** | **SUPERSEDED** — not failed, not invalidated |

### Original proposition

> The registry holds exactly **one** OPEN entry and it is **T-048** ·
> `AgentDecision.proposal_ids_considered`. T-043 is CLOSED.

**Correct, applicable and passing at V-2**, and it was itself the successor to V-1 / V-H — the
second link in the same chain.

### The authorised change that ended its applicability

V-3 declares `proposal_ids_considered` and derives it from the deterministic supervisor's
admitted-proposal ledger, so T-048 discharges and the residual becomes **zero**. E-K asserts one.

### Successor proposition — V-3 / W-O

> The registry holds **zero** OPEN entries, and `proposal_ids_considered` is a declared field
> supplied at construction by the live loop.

### Preservation

`docs/v2_evidence_bundle_attack.py` remains **byte-identical**; E-K is not edited or removed.

> **Three links now: V-H → E-K → W-O.** Each was correct when written and each was ended by the next
> authorised package. A registry that shrinks by design produces a chain of superseded snapshots, and
> the chain is the record — not a defect in any link.

---

## V-4 / A-10 — INVALIDATED — SCHEMA VOCABULARY MISMATCH

| | |
|---|---|
| **frozen attack** | `docs/v4/v4_class1_deterministic_attack.py` (controlling commit `d593314`) |
| **status** | **INVALIDATED** · reason code **SCHEMA VOCABULARY MISMATCH** |
| **successor** | `docs/v4/v4_successor_coverage.py` :: **A10-X** |

A-10 read a `classification` key with the vocabulary *authoritative / advisory / display / dead*.
The reviewer artifact emitted `semantic_kind` and `effect`. A-10 therefore reported **"80 site(s)
unclassified" regardless of the artifact's content** — it could not license its proposition whatever
the evidence said. Attempting to make the artifact emit the key was the right direction (the artifact
conforms to the instrument, never the reverse) but does not repair the instrument's blindness to its
own schema assumption.

The attack is **byte-identical**; A-10 is not edited. A10-X reads the artifact's actual schema and
proves all 80 references are classified on both axes, zero ambiguity remains, and the derived
prohibited set is **14**.

---

## V-4 / C-7 — INVALIDATED — NON-INDEPENDENT ORACLE

| | |
|---|---|
| **frozen attack** | `docs/v4/v4_class3_connected_attack.py` (controlling commit `d593314`) |
| **status** | **INVALIDATED** · reason code **NON-INDEPENDENT ORACLE** |
| **successor** | `docs/v4/v4_successor_coverage.py` :: **C7-X** |

C-7 compared `search_row_ids_seen` against `committed_search_row_ids`. The gateway minted **both**
from one loop — `search_ids = [f"search-{i:04d}" for i in range(count)]`. **Two sets minted by the
same code always match.**

> ⛔ **AN ORACLE PRODUCED BY THE SUBJECT IS NOT AN ORACLE.** I had already strengthened C-7 from a
> row count to exact set equality precisely to close the duplicate/substitution hole. That was the
> right fix to the wrong layer: set equality is worthless when both sets originate inside the system
> under test.

**Codex found this and reported its own passing check as invalid evidence rather than banking the
green.** Eighth halt this project, and the most valuable — the reviewer's instrument was the defect,
and the implementer said so.

Successor: **C7-X**, which reads `docs/v4/custody/v4_search_membership.json` — 1780 content-bound row
ids produced by the deterministic custody path, digest-bound, committed immutably before the
connected run — and fails while any synthetic `search-{i}` identifier survives.

---

## V-4 / A-12 — reviewer-owned, PENDING

Requires `docs/v4/fixtures/sample_development_bundle.json`, a known-good bundle in the real emitted
format. **That format does not exist until the first genuine connected run produces one.** Authoring
it earlier would test the reviewer's guess at a schema rather than the implementation's bundle. The
fixture is frozen from the first real bundle and labelled post-run coverage.

---

## STANDING RULE (owner, 2026-08-14) — widening a sampling frame changes the estimand

> **A measurement that proves too small must not be widened and pooled. Enlarging the
> sampling frame to buy statistical power CHANGES WHAT IS BEING ESTIMATED. The larger run is
> not a refinement of the smaller one, and the two must never be pooled or read as a trend.**

**Where it came from.** V-9b sampled compositional pairs from a pool of 35 individually
non-winning predicates and measured `q = 0.00667` at `n = 150`. The interval was too wide to
place against the threshold, so V-9c raised `n` — which required widening the pool to 58,
because 35 predicates admit only 595 distinct pairs and the committed stop was 1000. V-9c
measured `q = 0.01857` at `n = 700`, **~2.8× higher**.

That is not the same quantity measured better. A different pool induces a different pair
distribution, so the two runs estimate rates over **different populations**.

**Why it will recur.** The instinct when a sample proves too small is to widen and pool, and
it is usually available precisely when the frame is the thing constraining `n`. The rule has
to be applied at the moment the widening is proposed, not when the numbers are compared.

⛔ **THIS IS THE SAME FAMILY AS THE FOUR DECLARATION-VS-REALITY DEFECTS** recorded in
`docs/v6/TICKET-id-column-as-feature.md`: **the label `q` stayed constant while the thing
underneath it moved.** A check, a variable, or a reported statistic keyed to a name while the
referent changes is the recurring shape in this project, and a sampling frame is simply
another place it appears.

**Practical requirement.** When a frame must be widened, the earlier estimate is **superseded,
not refined**. Record it as a distinct estimand with its own frame, exactly as a
revision-bounded invariant is recorded above.

---

## STAGE A / A-1 — **INVALIDATED**, superseded by nothing; successor coverage A1-X

| | |
|---|---|
| **frozen attack** | `docs/stage_a/stage_a_downstream_of_pass_attack.py`, committed RED 2/6 at `a705e95` |
| **check** | A-1 — "a PASS is persisted somewhere other than a transition line" |
| **disposition** | ⛔ **INVALIDATED — HARDCODED HISTORICAL ARTIFACT LOCATOR** |
| **successor** | `docs/stage_a/stage_a1x_pass_receipt_coverage.py` (A1-X), post-implementation coverage |
| **owner ruling** | 2026-08-18 |

### Why INVALIDATED and not SUPERSEDED

A-1 hardcoded `RUN = REPO / ".claude/codex-artifacts/v5_acceptance"` and used **one old
directory as a proxy for "the live acceptance run"**.

> ⛔ **IT WAS WRONG WHEN WRITTEN.** No authorised change made its proposition expire. A
> SUPERSEDED check correctly asserted a revision-bounded state that later work legitimately
> ended; A-1 asserted a **wrong invariant** — that a fixed path is a run. The other five
> checks in the same instrument remain valid, which is why the disposition attaches to the
> CHECK, not the file.

This is the proxy-vs-reality family, committed **inside the instrument written to catch
proxy-vs-reality**. The satisfier detector made the same error twice and its CONTROL caught
it; A-1 had no control.

### What is preserved

`docs/stage_a/stage_a_downstream_of_pass_attack.py` remains **byte-identical** at `a705e95`.
A-1 is not edited, not removed, and **stays RED there permanently**. That red is the honest
record of an instrument defect, not of an unfixed implementation.

⛔ **The two results are reported SEPARATELY and must never be combined into "6/6".**

### A1-X — the successor, and how it differs

⛔ **COVERAGE, NOT PRE-COMMITMENT.** Written after the implementation, with the answer in
hand. Never citable as blind evidence.

**The run directory is a REQUIRED EXPLICIT ARGUMENT.** It does not scan for "latest", does
not default, and refuses with exit 2 when given no subject. *A verifier that chooses its own
subject can choose a subject that passes.*

Seven checks: run COMPLETED **and** verdict PASS corroborated from the transition record
(two propositions, because a truncated run also lacks a failure receipt); receipt persisted;
receipt payload outcome PASS; **detached signature verified through the production verifier
against the trusted registry** (a signature field is not a verified signature);
`receipt.manifest_digest` **recomputed** from the persisted manifest, which binds the receipt
to the committed criterion because `criterion_ref` lives inside that hash; and
`s_terminal_eval` absent while `s_terminal_eligible` is present.

### Evidence, reported separately

| instrument | subject | result |
|---|---|---|
| frozen attack `a705e95` | `.claude/codex-artifacts/v5_acceptance` (pre-fix) | **5 passed / 1 FAILED (A-1)** — permanent |
| A1-X | `.claude/codex-artifacts/v5_pass_receipt_verify` (post-fix) | **7 passed / 0 failed** |
| A1-X *discrimination* | `.claude/codex-artifacts/v5_acceptance` (pre-fix) | **3 passed / 1 FAILED / 3 NOT_EXERCISED** |

The discrimination run is the anti-vacuity evidence: A1-X fails on exactly the artifact the
defect produced, so its pass on the post-fix run is not a check that cannot fail.

---

## M-7 — SUPERSEDED by `docs/v8/v8b_m7_successor.py`

**Instrument:** `docs/v8/v8b_mint_isolation_attack.py`, clause M-7, frozen `df0c338`.
**Disposition:** **SUPERSEDED** — valid when written, scope ended by an authorised change.
**Not INVALIDATED.** M-7 measured a real property through the API that then existed.

⛔ **NEVER HEADLINE THE RAW `6 PASSED / 2 FAILED`.** After the M-1..M-4 package
(`0b61325`) the frozen attack reports M-7 as PASSED. That green is an artifact.

M-7's probe begins `signer.register_local_development_key()`. That function was removed
by `0b61325` and now raises `SELF_REGISTRATION_REMOVED`. The probe dies on its first
line, never prints `READABLE`, and the clause reports PASSED — while the key is exactly
as readable as before.

The attack predicted this in its own header: *"a green M-5..M-7 on a single-uid host
would mean the check is wrong, not that the boundary closed."* It was right, and the
failure arrived through the door it named.

**Current truth: M-1…M-4 CLOSED. M-5, M-6, M-7 OPEN.**

`docs/v8/v8b_m7_successor.py` reaches the question through the current API and confirms
M-7 open: uid 1000, mode `0o600`, 32 bytes read successfully.

The frozen attack is **not edited** — byte-identical at `df0c338`, verified at every
landing since. Rewriting an instrument to keep its score truthful is how a suite stops
being evidence.

⛔ **The general rule this earned:** when an API is removed, every frozen probe that
CALLS it may turn green by dying early. **Re-read green clauses after any API removal.**
A check that stopped being able to fail is worse than one that fails, because it reads
as progress. Compare A-1, which was INVALIDATED (wrong when written — a path was never
a run); M-7 was right when written and was overtaken.

---

## I-2 and I-7 — agent-vantage acceptance method INVALIDATED

**Instrument:** `docs/v8/v8c_os_isolation_attack.py`, clauses I-2 and I-7, frozen `9b69e18`.
**Disposition:** **INVALIDATED** — wrong when written, not overtaken by any later change.
**Not SUPERSEDED.** No authorised change ended a valid scope; the proposition
"verify this by having `vixana-agent` read the file" was never a coherent check to write.

⛔ **THE ORIGINAL ACCEPTANCE WORDING WAS WRONG, NOT JUST HARD TO SATISFY.** The standing
rule was *"I-1 through I-7 must all pass as `vixana-agent`."* I-2 verifies the key and
registry are exclusively custody-owned; I-7 verifies the registry holds exactly the
pinned trust root. Both require **reading** the file to check what is inside it. I-3 —
decided in the same run, moments earlier — already establishes that `vixana-agent`
receiving `EACCES` on exactly those files is the *correct* outcome. An agent identity
that could read the key or registry to verify their ownership and pinning has, by that
same act, **already defeated I-3**. There is no vantage point from which `vixana-agent`
can both be denied a file and confirm what is inside it; a literal PASS on I-2 or I-7
from that identity would be the security failure, not the evidence of its absence.

This was discovered empirically, not derived in advance: `v8c_i2_successor.py` run as
`vixana-agent` produced two `DENIED` informational results — correct, but incapable of
confirming the ownership half of I-2's proposition. `v8c_acceptance_successor.py`'s I-7
hit the identical shape, and hit it TWICE from the same root cause
(`Path.exists()` raising `PermissionError` rather than returning `False` on a
leading directory it cannot traverse — the same defect I-2's own crash already
catalogued, applied to a second call site the first fix missed).

**The corrected acceptance method is multi-vantage, not single-identity:**

    I-1, I-3, I-4, I-5, I-6   verified AS vixana-agent — the identity the property is ABOUT
    I-2, I-7                  verified AS vixana-custody — the identity that can legitimately
                              read its own material, via `v8c_custody_vantage_successor.py`

The frozen attack is **not edited** — byte-identical at `9b69e18`, re-verified at every
landing since this finding. Its I-2 and I-7 clauses stay red-by-crash on this host
forever, which is the honest record: the check as *written* cannot be run to a clean
result under any identity, because there is no identity for which its proposition and
its precondition do not contradict each other.

⛔ **The general rule this earned:** an acceptance criterion that names a single
identity for every check assumes every check's evidence is observable from that one
vantage point. Some properties are only verifiable by the identity the property
*restricts*, and some are only verifiable by the identity it *protects* — conflating
the two into one required identity produces a criterion that can never be literally
satisfied, no matter how correct the underlying system is.
