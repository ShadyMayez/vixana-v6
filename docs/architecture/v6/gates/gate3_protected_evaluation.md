# Gate 3 — protected evaluation

Status: **VERIFIED**
Architecture brief: `1.0.0`
Verified: 2026-09-17

Gate 3 mechanizes preregistered protected-evaluation policy under
`backend/automl/v6/`. Verification is entirely static or scripted. It does not
fit an estimator, calculate scientific evidence, access a real protected
dataset, or change production dispatch.

## Review history

The first implementation review left Gate 3 as **IMPLEMENTED_UNVERIFIED** even
though the then-current V6 suite passed 116 tests. The review found one critical
custody defect: `ComparisonEvidence` identified candidates and statistical
outputs, but did not mechanically bind those outputs to the exact committed
Promotion partition, row identities, row order, or candidate artifacts.

That meant well-formed evidence produced from wrong-but-same-sized rows or a
different artifact under the same candidate ID could pass statistical-schema
validation. Gate 3 remained open until scientific custody and statistical
schema validation were joined by one enforced contract.

## Authoritative custody invariant

A Promotion comparison is valid only when it proves that the exact
preregistered hypothesis compared the exact committed incumbent and challenger
artifacts on the exact committed Promotion population and order under the exact
declared method and sample design.

The invariant is enforced with immutable identities for:

- canonical unordered membership and order-sensitive row sequences;
- the Promotion partition and dataset;
- the frozen Promotion artifact mapped to every shortlisted candidate;
- the recovery artifact independently mapped to every candidate;
- metric and effect orientation;
- comparison method, configuration, assumptions, and confidence level;
- observed sample-unit semantics and count;
- externally produced effective sample size only when preregistration requires
  it; and
- the exact Holm hypothesis family.

Gate 3 never derives p-values, confidence intervals, variance, MDE, or effective
sample size. It validates supplied evidence and deterministically applies the
declared multiplicity and decision policy.

## Delivered components

- Versioned immutable preregistration and protected-evaluation manifests.
- Exact Search, Promotion, and Terminal partition commitments containing both
  canonical row membership and order-sensitive identities.
- Frozen candidate-to-Promotion-artifact and candidate-to-recovery-artifact
  mappings.
- Typed comparison-design and comparison-evidence contracts.
- An exact-family single-comparison/Holm decision authority.
- Receipt-first, irreversible Promotion consumption, including permanent
  consumption after malformed, method-mismatched, row-mismatched, or
  artifact-mismatched evidence.
- Locked selected-recipe refit on exact Search+Promotion membership, with a
  preregistered Search-only recovery path.
- Semantic artifact freeze binding learner, preprocessing, ensemble,
  calibration, feature schema, class order, training membership, fit lineage,
  recipe, and configuration identities.
- Receipt-first, one-shot Terminal reporting with exact frozen-artifact,
  partition, membership, order, and metric validation.
- Reporting-only terminal result types with no shortlist, selection, or refit
  mutation interface.
- Append-only digest-chained receipts carrying explicit custody bindings and
  replay validation.
- A guarded scripted caller-to-consumer path with no fitting or statistical
  evidence generation.

## Caller, consumer, and proof map

| Capability | Implementation | Intended caller | Downstream consumer | Verification evidence |
|---|---|---|---|---|
| Preregistration and design | `preregistration.py` | future V6 coordinator | protected authority | preregistration and custody tests |
| One-shot Promotion | `protected_evaluation.py` | Gate 3 engine | locked refit | Promotion, Holm, custody, and irreversibility tests |
| Locked refit and recovery | `protected_evaluation.py` | protected authority | artifact freeze | refit/recovery negative tests |
| Artifact freeze | `protected_evaluation.py` | protected authority | Terminal access | semantic-bundle mutation tests |
| One-shot Terminal | `protected_evaluation.py` | protected authority | reporting-only result | Terminal custody and interface tests |
| Receipts and replay | `receipts.py` | protected authority | restart/audit verification | tamper and round-trip tests |
| Scripted vertical path | `gate3_engine.py` | authorized scripted caller | Gate 3 result | scripted integration and runtime trace tests |

## Custody closure tests

The closure suite proves rejection of:

- wrong Promotion partition identity;
- same-size wrong row identities, subsets, supersets, duplicates, and wrong
  row order;
- wrong, stale, uncommitted, or swapped incumbent/challenger artifacts;
- sample count, sample-unit, comparison-design, and effective-sample-source
  mismatches;
- replacement evidence after a failed consumed access;
- replay that would reopen a consumed access;
- receipt tampering with row or artifact custody bindings; and
- wrong Terminal artifact, partition, membership, order, or metric.

Positive tests prove exact committed custody, Holm over the exact frozen family,
externally supplied effective sample size only under a compatible preregistered
design, full receipt round-trip, locked refit, artifact freeze, and Terminal
reporting.

## Verification

| Command | Result |
|---|---|
| `python -m pytest tests/v6/test_gate3_preregistration.py tests/v6/test_gate3_promotion.py tests/v6/test_gate3_promotion_custody.py tests/v6/test_gate3_refit_terminal.py tests/v6/test_gate3_receipts.py tests/v6/test_gate3_scripted_engine.py -q` | `63 passed` |
| `python -m pytest tests/v6 -q` | `143 passed` |
| `python -m compileall -q backend/automl/v6 tests/v6` | Exit 0, no output |
| `git diff --check` | Exit 0, no output |
| `python -m ruff check backend/automl/v6 tests/v6` | Not executed: Ruff is not installed. |

## Acceptance boundary and limitations

Gate 3 is verified as engineering infrastructure. Scripted evidence proves the
state machine, custody checks, policy application, immutable commitments,
receipts, and intended caller-to-consumer path.

It is not scientific evidence. No real fitting, real protected evaluation,
training, benchmark, comparative experiment, or live Ollama call occurred.
No claim is made about model quality, power, or effect size. Those require a
separately authorized evaluator and experiment scope.

No AutoGluon dependency, import, wrapper, invocation, or benchmark was added.
Production dispatch and V5 behavior remain unchanged. No commit or push was
performed.

Receipt digests and custody bindings provide integrity and deterministic replay
within the declared process model. They are not claimed to provide adversarial
isolation against an equally privileged process capable of rewriting and
re-digesting every artifact.

## Focused closure review

- Plan alignment: **PASS**. Search remains adaptive, Promotion evaluates only
  the frozen artifact family once, locked refit executes only the committed
  recipe on Search+Promotion, freeze precedes Terminal, and Terminal is
  reporting-only.
- System integrity: **PASS**. Gate 3 remains isolated under V6, uses the existing
  authorization and canonical identity boundaries, and changes no production
  dispatch or V5 behavior.
- Production readiness for scripted Gate 3 scope: **PASS**. Wrong-but-same-sized
  rows, wrong artifact under a correct candidate ID, design mismatch, and
  post-failure retry all fail closed with append-only evidence.

Focused question: can structurally valid comparison evidence from the wrong
protected rows or wrong frozen artifacts still be accepted? **No.** The
authority checks exact partition, membership, order, candidate-artifact mapping,
and sample-design identities before applying Holm or support policy, while the
receipt-first access remains permanently consumed on failure.
