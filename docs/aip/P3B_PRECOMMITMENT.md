# P3-b pre-commitment — the structured-output census

**Written BEFORE any numbers exist.** Committed before the control or the census runs.

## Recon (both required questions, run on this package's own subject)

**Q1 — what is already failing that says this?** Nothing in `gate-baseline-9.txt` names the
census subject. Nearest candidate `test_skill_compiler_sanitizer::test_schema_version_filtering`
is the skill compiler, a different subsystem — rejected by inspection, not by name.

**Q2 — does this already exist in parts?** Yes, and it is why P3-b is a script and not a
build: `StructuredFailureCategory` + per-attempt records + bounded raw-sample buffers (P3-a,
`b4958d9`) and the schema-validation boundary (P3-a2, `603cc64`) already exist. The census
consumes them. *(Q2 is now a permanent recon step: this codebase's characteristic defect is
unconnected capability, not missing capability — τ's vocabulary with zero emit sites,
`agent_loop` with no production caller, a schema built and never used to validate.)*

## ⛔ THE STRUCTURAL CONSTRAINT — two evidence classes from here on

`/etc/systemd/system/vixana-runner.service` sets `PrivateNetwork=yes`, and
`docs/runner/LIMITATIONS.md:37-40` already records that host loopback services are unreachable
from it. Therefore:

> **No gated test can ever exercise a real model call.**

P4–P8 all involve model calls, so the agent layer's real behaviour is **unmeasurable inside
the environment that produces the 9-failure baseline.** This is not a defect — the isolation is
deliberate and correct. It means the AIP has two evidence classes that must never be conflated:

| class | properties |
|---|---|
| **GATED** | reproducible, digest-bound, deterministic mock brain ONLY. The control arm — and the reason the mock brain is PERMANENT, not temporary scaffolding. |
| **UNGATED** | real model, host network. NOT reproducible by a gate. Environment stated inline with every number. |

**Every AIP result from P4 onward carries its class.** An agent-vs-baseline comparison run
ungated is real evidence AND is not gate-verifiable; the honest report says both. Recorded as a
ceiling now, before P4, because *the pressure to blur it will arrive the first time an ungated
result is good.*

## Step 1 — NEGATIVE CONTROL (run FIRST, under the runner)

A condition whose answer is known in advance, where the instrument getting it wrong
invalidates everything downstream.

**PRE-REGISTERED PREDICTION: 100% `transport_unreachable`.**

- **If it returns 100% `transport_unreachable`** → confirms (i) the isolation model and (ii)
  that the instrument classifies correctly. Proceed to the census.
- **If it returns ANYTHING ELSE** → my understanding of `PrivateNetwork=yes` is wrong.
  ⛔ **THE CENSUS STOPS** until that is resolved. Do not reinterpret; stop.

## Step 2 — THE CENSUS (ungated, host network)

Run outside the runner against the real host Ollama. Primary subject is the production path:
eight callers pass `response_schema`, including `stage4_code_lab.py:74` — the site that
produced the 8/8.

### ⛔ Denominator conditions — stated with every number, never in a footnote

1. **Only the FIRST failure per model is classified.** The unavailable-model cache (P2/TAU-12)
   suppresses later failures rather than categorising them. The census therefore resets
   routing state between samples **deliberately**, and says that it did. A naive tally has a
   denominator that is wrong *in a way that looks fine.*
2. **The schema-validation boundary is NEW as of `603cc64`.** Any schema-failure rate is
   measured from that commit forward. **There is no historical rate.**
3. **Environment inline:** "ungated, host network, model `qwen3:4b-q4_K_M`, from `603cc64`
   forward."

### ⛔ What each outcome LICENSES — fixed before the numbers exist

| outcome | licenses | does NOT license |
|---|---|---|
| mostly **transport-side** (`transport_unreachable`/`model_not_found`/`timeout`) | the fix is ENVIRONMENT; P5–P8 are unblocked on the model-capability question | any claim about whether the model can emit schema-valid JSON — that would be untested |
| mostly **`schema_invalid`** (parsed, wrong shape) | the fix is PROMPT or SCHEMA engineering, and it PRECEDES P6 | that the model cannot be made to comply; a smaller schema is untried |
| mostly **`response_unparseable`** (did not parse) | constrained decoding / grammar sampling becomes the question | that prompt engineering is useless |
| counts **too small to distinguish** | **a fourth outcome: the census needs MORE RUNS, not a conclusion** | any of the three above |
| mostly **`unknown`** | the INSTRUMENT has failed | anything about the model |

## The 8/8 — may resolve to UNDETERMINABLE, and that is an acceptable result

The `Code body is empty` 8/8 came from `ast_validator.py:214` rejecting the **deterministic
fallback's** output — two steps downstream of the circuit, carrying **no evidence about schema
validity.** It has already been misread once in this thread as evidence about the model.

If the control returns 100% transport-unreachable, that is **consistent with** the 8/8 being a
network artifact — consistent, **not proof**, because the artifact does not record which
environment produced it. ⛔ **If it cannot be determined, record it as UNDETERMINABLE rather
than settling it by plausibility.**

## Acceptance

The census produces a report in which every rate is accompanied by its denominator conditions
and evidence class, and the outcome maps to exactly one pre-registered branch above.

---

# RESULTS — appended AFTER the runs, pre-commitment above unaltered

## Step 1 — negative control

**FAILED on first execution.** Predicted 100% `transport_unreachable`; got
`{"format_unsupported": 6, "transport_unreachable": 3}`. A bare `except Exception` around the
schema-bearing `/api/chat` attempt labelled every transport failure as a schema rejection.
Census HALTED per pre-commitment. Fixed in `0f5fbd5` — in TWO sites, not the one I identified.

**Re-run after fix: `{"transport_unreachable": 9}`** — 100%, zero misclassification, matching
the prediction exactly. Census permitted to proceed.

⛔ **Had the control not been pre-registered, the census would have reported format rejections
that never happened, and P5–P8 would have been ruled on from it.**

## Step 2 — the census

**Ungated, host network, model `qwen3:4b-q4_K_M`, real `stage4_code_lab.py:74` schema, from
commit `603cc64` forward, n=8, routing state reset deliberately between samples.**

| layer | result |
|---|---|
| schema-valid JSON | **8/8** |
| AST validator (the gate that produced the 8/8 failure) | **8/8 passed** |

### ⛔ This outcome was NOT pre-registered
The branch table assumed failures would occur and asked which KIND. "No failures at all" is
absent from it. Mapping it to "counts too small to distinguish" would be fitting the result to
the nearest branch after seeing it. **Recorded as a post-hoc licence, marked as such:**

- **Licenses:** structured output works for THIS model, THIS schema, THIS host, n=8. The
  structured-output circuit is NOT the binding constraint. P5–P8 are unblocked on the
  model-capability question.
- **Does NOT license:** "structured output always works"; any claim about other models, larger
  schemas, or the gated environment (where it cannot work at all, by design).

### ⛔ I measured the WRONG SCHEMA first
An initial n=6 run returned 6/6 using a toy two-scalar schema **of my own invention**, when the
stated primary subject was `stage4_code_lab.py:74`. That figure was worthless and I nearly
reported it. The 8/8 above is the real production schema.

## The 8/8 — UNDETERMINABLE, as the pre-commitment allowed
With host network the same path succeeds 8/8, **consistent with** the original failure being a
network artifact. Not proof: the artifact does not record which environment produced it. It has
already been misread once in this thread as evidence about schema validity. **Recorded as
undeterminable rather than settled by plausibility.**

## NEW FINDING — degenerate proposal diversity (not a validity problem)
**Seven of eight `code_body` responses were IDENTICAL IN LENGTH (109 chars).** The model
returns essentially the same proposal every time.

This is not structured output and it is not caught by any check that exists. It lands directly
on **P5**: a search whose proposal distribution is degenerate does not search, it repeats.
⛔ Measure proposal diversity BEFORE P5 assumes a candidate pool exists — an operator set and a
selection policy over one repeated candidate is theatre.
