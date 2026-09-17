# Pre-P5 — proposal diversity measurement: pre-commitment

**Written BEFORE any numbers exist.** Committed before the measurement runs.

## Recon

**Q1 — what is already failing that says this?** Nothing in `gate-baseline-9.txt`. No test
anywhere asserts anything about proposal diversity. **Every check in this stack measures
VALIDITY, and validity is orthogonal to diversity** — eight identical valid proposals pass
every gate that exists. This is a property with no instrument, invisible because everything
looking at it is looking at something else.

**Q2 — does it exist in parts?** Partially. `phase0_harness._ast_symbols_digest` already
computes `ast.dump(...)` shape digests and is the right shape to reuse. The `diversity`
mentions under `backend/agents/` are unrelated subsystems (plateau awareness, forensics), not
a proposal-diversity metric.

## ⛔ CORRECTION to the finding that motivated this package

P3-b reported "7 of 8 `code_body` responses identical in length; the model returns essentially
the same proposal every time." **The attribution was wrong.**

`OllamaBrain.reason()` defaults to **`temperature=0.0`** (greedy decoding), and my census
called it without a temperature. Identical outputs at temperature 0 are *what temperature 0
means* — I reported a property of my sampling as a property of the model.

**But the finding survives, sharpened:** neither `backend/brain/v5/base_agent.py` nor
`backend/brain/v5/stage4_code_lab.py` passes a temperature either. **Production generates
every agent proposal at greedy default.** So:

> The pipeline is configured for DETERMINISTIC proposal generation. Repeated sampling cannot
> produce a candidate pool by construction. Whether the model *can* spread is UNTESTED.

That is a configuration property, not a model incapability, and it is the actual question P5
must answer before assuming a candidate pool exists.

## The metric — defined BEFORE measuring

**Measure the proposal, not the string.** Identical length was a signal, not a metric.

1. Parse each `code_body` to an AST. Unparseable → recorded as its own bucket, never silently
   dropped.
2. **Normalise**: rename identifiers to positional placeholders and drop constants' values, so
   two proposals differing only in a variable name are THE SAME candidate.
3. **Fingerprint** = `sha256(ast.dump(normalised, include_attributes=False))`.
4. **Structural diversity** = distinct fingerprints / n.
5. Report **surface diversity** (distinct raw strings / n) ALONGSIDE it. The gap between the
   two is the whole point: high surface + low structural is the dangerous case.

## Sampling design

Vary two axes deliberately, because a fixed-input repeat measures determinism, not capability:

- **Temperature**: 0.0 (production default), and >0 (e.g. 0.7) — is the pipeline's determinism
  a choice that can be reversed?
- **Context**: several DIFFERENT dataset descriptions — this is what an operator policy would
  actually vary, and it is the variation source available while staying greedy.

**n**: 8 answered a validity question and is NOT enough to characterise a distribution. Use at
least 4 contexts x 4 samples per cell. ⛔ State n with every figure.

**Class: UNGATED** — real model, host network, `qwen3:4b-q4_K_M`, not gate-verifiable,
environment stated inline with every number.

## ⛔ Pre-registered branches — including the middle case I omitted last time

| outcome | licenses | does NOT license |
|---|---|---|
| **Structural diversity HIGH at temp>0 AND across contexts** | a candidate pool exists; P5 proceeds; the operator policy has a real search space | that greedy production is fine — it would still need a deliberate variation source |
| **Zero at fixed input, SPREADS across contexts (greedy)** | CORRECT deterministic behaviour; P5 viable **with context as the variation source**; the operator policy must vary context, not resample | that temperature is unnecessary for other purposes |
| ⛔ **Varies but only TRIVIALLY** — high surface diversity, low structural (distinct strings, same normalised AST) | **THE DANGEROUS CASE.** A pool that looks real and is one candidate. P5 would be theatre and every downstream ablation would measure noise | any claim that the search has options |
| **Low even at temp>0 AND across contexts** | proposal generation is genuinely degenerate; P5 BLOCKED until a variation source exists | that the model is incapable in general — one model, one schema |
| **Most bodies unparseable** | the INSTRUMENT has failed | anything about diversity |

## Acceptance

Every figure carries n, temperature, context count, and evidence class. The outcome maps to
exactly one branch above, or is recorded as unregistered and marked post-hoc — as the P3-b
census outcome was.

---

# RESULTS — appended AFTER the run, pre-commitment above unaltered

**UNGATED. Real model `qwen3:4b-q4_K_M`, host network, 2 temperatures x 4 contexts x 4 samples,
n=16 per temperature, n=4 per cell. Not gate-verifiable.**

| temperature | n | pooled distinct AST shapes | unparseable |
|---|---|---|---|
| **0.0** (production default) | 16 | **4** | **0/16** |
| **0.7** | 16 | **9** | **3/16 (19%)** |

Per cell (structural / surface / n):

    t0.0: c0 1/1  c1 1/2  c2 2/2  c3 1/2      <- repeated sampling gives ~ONE shape per context
    t0.7: c0 1/4  c1 3/3  c2 4/4  c3 3/4      <- real structural spread

## Branch mapping — TWO registered branches fire, and they are not exclusive

**"Zero at fixed input, SPREADS across contexts (greedy)"** — CONFIRMED. At temperature 0,
within-context structural diversity is ~1 (1,1,2,1), while **across** contexts it is 4 distinct
shapes. Greedy determinism is CORRECT BEHAVIOUR, and **context is a working variation source.**
*Licenses:* P5 viable with context as the variation source; the operator policy must vary
context, not resample.

**"Structural diversity HIGH at temp>0"** — CONFIRMED. 3-4 distinct shapes of 4 samples within
a single context. **The model CAN spread; the pipeline was choosing not to.**
*Licenses:* a candidate pool exists; P5 proceeds.

## ⛔ The dangerous middle case APPEARED, and the metric caught it
Three of four greedy cells show **surface 2 with structural 1** — strings differ, normalised
AST identical. **A string-based diversity check would have reported a pool that does not
exist.** This is precisely the branch omitted from the P3-b table and registered here; measuring
the parsed artifact rather than the string is what made it visible.

## ⛔ NEW FINDING, NOT PRE-REGISTERED — diversity is bought with validity
Temperature 0.7 produced **3/16 unparseable bodies (19%)**; temperature 0.0 produced **0/16**.
All three came from one cell (`t0.7_c0`), so the per-context rate is uneven and n=4 per cell is
too small to characterise it.

**Recorded post-hoc and marked as such:** raising temperature to obtain a candidate pool costs
proposal validity, and the AST validator will reject the difference. **P5 cannot treat the
candidate count as the yield** — it must budget for the parse-failure rate, and that rate is
currently measured only to +/- a very wide interval.

## Caveats stated with the numbers, not in a footnote
- **n=4 per cell.** Sufficient to distinguish 1 shape from 4; NOT sufficient to estimate the
  unparseable rate, whose interval at 3/16 is very wide.
- One model, one schema, one host. Says nothing about other models or larger schemas.
- The correction in the pre-commitment stands: the original "7 of 8 identical" observation was
  taken at greedy default and reported as model behaviour when it was sampling behaviour.

---

# ADDENDUM — characterising the rejection rate (design fixed BEFORE the run)

The 19% pooled figure is the one number here too weak to act on: 3/16, all three from a single
cell. It is a **budget input** for P5 — the difference between 5% and 25% rejection changes what
an operator policy can afford — so it needs a real characterisation, kept small.

**Design (owner-constrained):**
1. **More CONTEXTS, not more samples per context.** The variance we cannot see is BETWEEN
   contexts; all three failures landing in one cell says exactly that. Widening n within a cell
   estimates a rate already known not to be the pooled rate. → **8 contexts x 3 samples.**
2. **Per-context rates with Wilson intervals. NO pooled headline figure** — a pooled rate over
   uneven cells is wrong for every individual context and is the number that gets quoted.
3. **Temperature as a CURVE, not a point** — 0.4 and 0.8 — because the rejection cost is what
   makes the temperature choice a real trade.
4. ⛔ **Four-way outcome split, not "unparseable".** Instruments for all three exist as of
   `603cc64`; lumping them discards what the last two packages built:
   - `schema_failure` — the brain recorded `schema_invalid`/`response_unparseable`
   - `python_unparseable` — `code_body` is not parseable Python
   - `ast_rejected` — parses, but `validate_code_ast` refuses
   - `ok` — passes all three

**Class: UNGATED**, `qwen3:4b-q4_K_M`, host network, n stated per cell.

## ADDENDUM RESULTS — per-context, no pooled headline

**UNGATED, `qwen3:4b-q4_K_M`, host network, 8 contexts x 3 samples x 2 temperatures, n=3 per
cell.** Intervals are Wilson 95%; at n=3 they are very wide and that is the point of showing them.

| temp | per-context rejected (of 3) | spread |
|---|---|---|
| **0.4** | `[1, 0, 0, 0, 0, 0, 1, 0]` | 0..1 |
| **0.8** | `[1, 1, 1, 2, 0, 0, 2, 0]` | 0..2 |

Representative cells: a 0-of-3 context carries 95% CI `[0.0, 0.562]`; a 2-of-3 context carries
`[0.208, 0.939]`. **At n=3 no single context's rate is usefully bounded** — what IS established
is the between-context spread and the direction of the temperature effect.

### ⛔ THE FINDING — every rejection is DOWNSTREAM of the schema. `schema_failure = 0` in all 48 calls.
Not one failure at the schema layer, at either temperature, in any context. Every rejection was
`python_unparseable` (the `code_body` string is not valid Python) or `ast_rejected`.

**The schema layer cannot constrain the CONTENTS of a string field.** `code_body` is declared
`"str"`; a JSON Schema guarantees it is a string, never that the string is code. Structured
output is doing its job perfectly and is *incapable* of catching this class by construction.

This is a ceiling for P5/P6, not a defect: **no amount of schema engineering reduces this
rejection rate.** The levers are prompt, temperature, constrained decoding over a code grammar,
or a repair-retry — and the four-way split is what makes that visible. Had this been lumped as
"unparseable" it would have read as a structured-output problem and invited the wrong fix, the
same error the format-rejection misclassification would have caused.

### Temperature is a real trade, direction established, magnitude not
Rejections rose from 2/24 at 0.4 to 7/24 at 0.8. The DIRECTION is consistent across contexts;
the MAGNITUDE is not established at n=3 per cell.

⛔ **0.4 was NOT diversity-measured.** Diversity was measured at 0.0 and 0.7. That 0.4 has a
lower rejection rate says nothing about whether it produces a candidate pool. **Do not select
0.4 as a P5 operating point on this evidence** — it would be choosing a temperature on the cost
axis while assuming the benefit axis.

### P5 budget input (what this was for)
Plan for a rejected fraction that varies BY CONTEXT between 0 and ~2/3 at 0.8, and 0 to ~1/3 at
0.4. **Candidate count is not yield.** An operator policy must over-generate, and the
over-generation factor is context-dependent, not a constant.
