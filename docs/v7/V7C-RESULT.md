# V-7c — a candidate the closed list did not contain

## Two results, reported separately. They are never summed.

| instrument | frozen at | result |
|---|---|---|
| `v7c_novel_proposal_attack.py` — N-0..N-6 | `f180c50`, byte-identical since | **7 PASSED / 0 FAILED / 0 NOT_EXERCISED** |
| `v7c_provenance_n7x.py` — N7-X, **supplemental** | `a7fdea7`, byte-identical since | **PASSED**, 3 proposals bound to 4 invocations |

⛔ **A green N-0..N-6 is not evidence that an agent proposed anything.** All seven are
properties of the *proposal*; none is a property of its *author*. That gap is why N7-X
exists, and the negative controls below are what make the claim of authorship real
rather than asserted.

## What the model actually proposed

Development partition of `v6_cls`: 1820 rows, 15 features, `balanced_accuracy`,
maximise. 5-fold out-of-fold throughout. `qwen3:4b-q4_K_M`, loopback-pinned, 4 calls
against a cap of 12.

| candidate | family / params | OOF score | disagreement vs nearest listed |
|---|---|---|---|
| `prop_c4a71dcc3c` | HistGradientBoosting lr=0.2 depth=8 iter=400 l2=5.0 | **0.6541** | 0.0912 vs `hgb_default` |
| `prop_6523a56c1b` | ExtraTrees n=400 leaf=5 depth=35 | 0.5431 | 0.0989 vs `random_forest` |
| `prop_793546b589` | RandomForest n=450 leaf=10 depth=38 split=10 | 0.5696 | 0.0747 vs `random_forest` |

Listed baseline: `hgb_shallow` 0.6532, `hgb_default` 0.6482, `linear` 0.6183,
`random_forest` 0.6089, `extra_trees` 0.5845.

**Selection changed: `hgb_shallow` → `prop_c4a71dcc3c` (0.6532 → 0.6541).**

⛔ **That margin is 0.0009 and it is NOT the finding.** It is one seed, one fold
assignment, no repetition, and far inside the noise this project has repeatedly
measured on this frame. The success condition was pre-committed as *real, safe,
attributable proposal generation*, and a performance gain was explicitly excluded from
it. Two of the three admitted proposals score **worse** than every listed candidate and
they pass exactly as hard. Do not cite 0.6541 as an improvement.

### ⛔ Four calls, but only TWO distinct responses — and effectively ONE

The four invocations produced **2 distinct response digests**: attempts 0 and 2 are
byte-identical, as are 1 and 3. Varying `options.seed` by attempt at temperature 0.6 did
**not** diversify the output. Every admitted proposal appears in attempt 1's response, so
the honest count is **one model response did all the work**; the other three added
nothing.

This does not weaken N-0..N-6 or N7-X — one genuine response is still a genuine response,
and all three proposals re-parse from it. But *"4 generative calls"* would misdescribe the
evidence, and the sampling seam should be treated as unproven rather than working.

A fourth proposal, `Linear {}`, was parsed and correctly **rejected by structural dedup**:
it is byte-identical to the listed `linear`. The model's first instinct was to re-propose
a candidate it had just been shown — the same behaviour V-7 found in the six-role team.

## The negative controls — N7-X fails ALONE

The requirement was that substituting a hard-coded proposal or a mock must fail N7-X
and nothing else. Verified by substitution, not by argument:

| control | N-0..N-6 | N7-X | clause that caught it |
|---|---|---|---|
| NC-1 hard-coded factory: proposals with no receipt at all | **7/7 GREEN** | **FAILED** | 1 RECEIPT |
| NC-2 mock dressed as real: `transport="mock"` | **7/7 GREEN** | **FAILED** | 4 TRANSPORT |
| NC-3 injected proposal no model produced | **7/7 GREEN** | **FAILED** | 6 UNBACKED PROPOSAL |
| NC-4 params edited after parsing | **7/7 GREEN** | **FAILED** | 7 MUTATED AFTER PARSE |
| restored | 7/7 GREEN | GREEN | — |

Every substitution left the frozen attack fully green. That is the gap, demonstrated
rather than described. Artifacts were restored byte-identically afterwards; originals
held at `.claude/codex-artifacts/v7c_negative_controls/`.

## ⛔ The bounds. Both were stated before the runs, not after.

**Novelty is bounded by the candidate LIST, not by the harness's expressive capacity.**
Executing agent-authored code is prohibited, so `v6.candidates.1.0.0` (5 candidates over
4 families) is the frontier this package crosses. `_estimator` builds exactly those 4
families; the registry knows 5 more (CatBoost, LightGBM, XGBoost, FT-Transformer,
TabNet) it cannot build. The proposition proved is *"outside the frozen list, safely
realisable, behaviourally distinct."* It is **not** *"outside anything the harness could
express."* Do not let this be cited as the stronger claim.

**N7-X proves absence of fabrication, not absence of forgery.** It defeats a factory, a
mock, an injected proposal and a post-parse edit. It does not defeat a deliberately
forged receipt hand-written to parse correctly — only the model signing its own output
could, and no local model does. It is proof against *nothing generative having
happened*, which is the failure this project keeps actually finding.

## What the boundary now admits

V-6's seam admitted one token: a `candidate_id` already in a closed list. V-7c widens it
to `family` + `params`. The widening is the risk and it is bounded at the schema:

- `family` ∈ an allowlist **derived by AST** from `v6_arms._estimator` and asserted equal
  at import — the two cannot drift into a proposal the harness cannot build
- every `params` key must be in that family's schema; every value type-checked and
  range-bounded on **both** sides (an unbounded `max_iter` is a one-token DoS)
- `Linear` accepts **no** parameters, because `_estimator` ignores them — a parameterised
  `Linear` would be structurally new and behaviourally identical, the exact rename N-2
  rejects. It is refused at the gate rather than left for a downstream check, because a
  gate that passes what it knows is inadmissible is what produced four inert V-6 arms.
- nothing in a response is ever interpreted: no code, expressions, column names,
  thresholds, paths, imports, or metric/fold choices cross. `code_executed: false` is
  **recorded**, not inferred from absence.

## Known weakness of the frozen instrument, not corrected retroactively

N-5 passes if the evaluated set **or** the selection changes. The set always changes by
construction when a proposal is admitted, so that clause is trivially satisfied and only
the selection clause carries signal. Here the selection did change — but N-5 would have
passed even if it had not. The instrument stays as frozen at `f180c50`; this is recorded
as a limitation rather than edited into a stronger check after seeing the result.

## Boundary

No protected data. No V-6 rerun, no new cohort, no entitlement consumed. Development
partition only. `study_digest` ticket untouched.
