# ERRATUM — V-G of the V-1 blind attack is INVALIDATED

**Status:** V-G is withdrawn from acceptance. The instrument targets the wrong invariant.
**Ruled:** owner, 2026-08-12 (Option D).
**Subject:** `docs/v1_agent_contracts_attack.py`, committed RED at `4b2ca07`.
**Digest of the preserved instrument:** `f087dc5b8d8b7a7cf1d955745999133d` (md5).

The blind attack is preserved **byte-for-byte**. It is not amended, not annotated in place, and no
`xfail` is added to it. This erratum is the record; the file is the artifact.

---

## V-G's original proposition

> **REACHABILITY IS CHECKED, NOT ASSUMED (step 7a). A registry entry discharging is a claim that a
> field EXISTS; that is not a claim that anything reaches it. Every new field is constructed through
> its real constructor and read back.**

The proposition is correct and remains in force. Only the method is defective.

## The defective method

```python
sentinel = f"__v1_probe_{field}__"
try:
    instance = cls(**{field: sentinel})          # ONE field, nothing else supplied
except TypeError:
    unreached.append(f"{contract}.{field}: not accepted by the constructor")
```

It constructs each contract with **exactly one field supplied**.

## Why the method contradicts required constructor integrity

V-G asserts that a single-field construction must **succeed**. Constructor integrity — ruled after
V-1 review, and enforced by `docs/v1_constructor_integrity_coverage.py` — requires that an
incomplete construction must **fail**:

| | requires |
|---|---|
| **V-G** | `AgentDecision(decision_id="x")` succeeds |
| **N-B / N-C** | any construction missing a required field, or supplying it empty, raises |

These cannot both hold. **V-G tests "individually sufficient" while claiming to test "reachable".**
Those are different propositions, and the second does not entail the first.

The method was written against the permissive class shape that existed at authoring time. **The blind
instrument inherited the defect it was meant to guard against** — reachability was probed in a way
that only works if construction is unguarded.

> **A check you must delete to let correct work land is aimed at the wrong invariant.** Unlike T-060,
> this one does not block a further fix to an unreachable path. It blocks the correct fix outright,
> on live code.

## Observed signature

With `@dataclass(kw_only=True)` and `__post_init__` validation in place:

```
10 checks - 9 PASSED, 1 FAILED, 0 NOT_EXERCISED
  [FAILED] V-G REACHABILITY: 51 field(s) declared but not reached:
           'Observation.observation_id: not accepted by the constructor' ...
```

Nine passes; V-G alone fails; the 51 "unreached" fields are an artefact of the probe, not of the
code. Every one of them is reachable — `docs/v1_constructor_integrity_coverage.py` N-I demonstrates
it from a valid base instance.

## How to report this result

⛔ **Do not write `9/10`.** A failed implementation and an invalid test are not the same category,
and a fraction silently merges them.

```
Blind attack:
  - 9 valid checks: PASS
  - V-G: INVALIDATED — instrument aimed at the wrong invariant
```

If the attack is executed during a future audit, its V-G failure **must be reported as invalidated,
never counted as an implementation failure.**

## Standing consequence

> **A frozen pre-commitment may be invalidated when its measurement is shown to contradict the
> intended property. Freezing prevents silent rewriting; it does not give a defective instrument
> permanent authority over correct code.**

The original attack becomes an **immutable audit artifact**, not a permanently red must-green gate.
The owner's original `10/10` acceptance requirement is **withdrawn**, having been proved
unsatisfiable without restoring the defect.

## Where the proposition went

`docs/v1_constructor_integrity_coverage.py`, check **N-I**, labelled:

> POST-IMPLEMENTATION COVERAGE
> Precommitted field set; corrected probe method designed after implementation review.

**The evidential loss is real and bounded, and is recorded rather than glossed:**

- the **required field inventory** and the **reachability proposition** were committed *before*
  implementation, at `4b2ca07`;
- only the **probing method** is replaced;
- **step 7a is inherently post-implementation** exercise tracing — it never needed to be blind;
- executable reachability for these four contracts is now **post-implementation coverage**, and its
  score is **not combined numerically** with the blind checks.

Blindness cannot be recreated after seeing the implementation, and this project does not pretend
otherwise.
