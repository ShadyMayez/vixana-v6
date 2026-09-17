# be9d617 truncation fix — acceptance pre-commitment

**Written BEFORE the post-fix run. The BEFORE figure was already on disk and is quoted below
unaltered.**

## Why this document exists

The truncation fix shipped with **no acceptance criterion that could observe it**. The gate runs
against a mock brain behind `PrivateNetwork=yes`, so no gated test can exercise a real model call
(standing GATED vs UNGATED ceiling). The gate returning 9-vs-9 says the fix broke nothing; it says
**nothing whatsoever about whether the fix works**.

An acceptance criterion existed on disk the whole time and I had not read it.

## ⛔ Correction to a prior finding, recorded before the new claim

My seam table reported `stage4_code_lab.propose` and `stage4_code_lab.generate` as **ABSENT** and I
read that as evidence the connected chain produces no proposals. **Neither method has ever
existed.** The real method is `propose_candidate` (`stage4_code_lab.py:32`), invoked from `run()`
at `:170`. Reporting a never-defined name as "absent" is a vacuous measurement, and I converted it
into a conclusion about the system.

**Stage 4 ran, and produced eight proposals.** The 0-NAME family again: the grep pattern encoded an
assumption about the *name*, and a null result was read as a property of the *subject*.

## BEFORE — measured, from the traced production run (pre-`be9d617`)

`/tmp/v5slice_run.log`, one full production run, 2,716s. Stage 4 ran 8 of 8 iterations.

| outcome | n |
|---|---|
| `rejected by AST validator: Code body is empty` | **7 / 8** |
| failed sandbox execution — `KeyError: 'Drafted'` | 1 / 8 |
| promoted | **0 / 8** |

⛔ **All eight iterations expanded from `root_node` (score 0.7921).** The tree search never
deepened, because no candidate ever became eligible to be a parent. With 7/8 bodies empty, the
"tree search" was a flat retry loop — a second defect that the empty bodies were masking, and one
that will only become visible if the bodies stop being empty.

## Pre-registered prediction

`be9d617` raised `num_ctx` 3,584 → 8,192 against a measured requirement of 3,901 (the old cap was
**317 tokens short**). If empty `code_body` is caused by output truncation, the empty count must
fall.

> **Prediction: empty-code-body count drops from 7/8 to ≤ 2/8 on a re-run of the same slice.**

## Branches — fixed before the number exists

| outcome | licenses | does NOT license |
|---|---|---|
| **Empty count ≤ 2/8** | truncation was the dominant cause; the fix is accepted on its own terms | that Stage 4 now yields a feature — promotion is a separate question, and the flat-tree defect is untouched |
| **Empty count 3–5/8** | truncation was *a* cause, not the whole cause; a second mechanism is present and must be named before any further tuning | reading a partial drop as success |
| ⛔ **Empty count still ≥ 6/8** | truncation was **not** the cause. `be9d617` is then a correct change to a real defect that was **not this one**, and the empty-body cause is unidentified | reverting the fix — the 317-token shortfall was measured independently and is real regardless |
| **Empty count 0/8 AND ≥1 promoted** | the strongest available result | any claim about other datasets, models, or schemas |
| **Run does not reach Stage 4** | the INSTRUMENT failed | anything about truncation |

## Stated limits (0al)

- **n = 8**, one run, one dataset, one model (`qwen3:4b-q4_K_M`), one schema. A count out of 8
  distinguishes 7 from 0; it does **not** estimate a rate to any useful interval.
- **Class: UNGATED.** Host network, real model, not gate-verifiable. Environment stated with the
  number, never in a footnote.
- The run is **not** deterministic end-to-end; `KeyError: 'Drafted'` is data-dependent and a
  different candidate mix is expected regardless of the fix.
- ⛔ **T-066 applies.** A candidate that times out on the 5s sandbox deadline is reported through
  the same channel as a candidate rejection, and the host is known to perturb wall-clock timings.
  Any execution-stage failure in the AFTER run must be checked against that before being
  attributed to candidate quality.


---

# ⛔ CONFOUND recorded MID-RUN, before any Stage 4 outcome existed

**Timing, stated so it can be checked:** appended while the AFTER run was at **Stage 2**
(`stage2_model_council`, `s_intake -> s_search`), with **zero** code-lab starts in the log. No
Stage 4 candidate outcome existed when this was written. The prediction and branches above are
**unaltered**.

## What happened

At 17:40:39 the AFTER run logged
`OllamaBrain: all models failed. Returning fallback response.` — **once**. `KeepWarm` then loaded
`qwen3:4b-q4_K_M` in 6.5s and the run continued. Ollama was `active` throughout with the model
present; this was a **cold-start miss on the first call**, not an outage.

## Why it threatens THIS measurement specifically

> **A fallback response produces an empty `code_body` — the same observable as a truncated one,
> by a completely different mechanism.**

Every fallback landing inside Stage 4 inflates the empty count and pushes the result toward the
**">= 6/8 falsifies truncation"** branch. That branch would then fire on the instrument's own
failure while looking exactly like a substantive result — the fix would be wrongly exonerated of
working.

This is the same shape as the P3 control that caught a classifier labelling **transport failures**
as format rejections. Same confusion, opposite direction.

## ⛔ AND THE BASELINE HAS IT TOO — checked immediately after writing the rule above

I wrote, one paragraph up, that this "nearly went unhandled because the BEFORE run happened to have
a warm model." **I asserted that without checking it, and it is false.** Measured from
`/tmp/v5slice_run.log`:

| BEFORE run | count |
|---|---|
| `all models failed` — whole run | **8** |
| `all models failed` — inside the Stage 4 window | **1** |
| `Code body is empty` — inside the Stage 4 window | 7 |

> **The baseline I was about to measure against is contaminated by the same confound I had just
> written a rule to exclude from the new run.** I applied the rule forward to the AFTER run and not
> backward to the number it would be compared against.

**Restated BEFORE figure, by the rule in section 3 above, applied symmetrically:**

    empty / (n - instrument_failure)  =  6 / 7   (instrument_failure = 1)

The proportion barely moves (0.88 -> 0.86), so **the prediction stands unaltered** — this does not
rescue or endanger the fix. What it changes is that both sides of the comparison are now measured
by the same rule, which they were not five minutes ago.

⛔ **The 8 whole-run fallbacks are a separate and larger concern.** A production run in which the
brain returned a fallback eight times is degraded well beyond Stage 4, and every agent-derived
artefact from that run inherits it. That is not this package's question, but no figure from
`/tmp/v5slice_run.log` should be quoted again without stating it. -> filed as **T-067**.

**The reusable form:** a confound rule written for the new measurement must be run against the
baseline in the same breath. An exclusion applied to one arm and not the other is not a correction,
it is a bias with a rationale attached.

## Handling rule — fixed now, applied after

1. Count `all models failed` occurrences **within the Stage 4 window** (between
   `STARTING SANDBOXED CODE ESCALATION LAB` and the Stage 4 completion line).
2. **Any candidate whose generating call returned a fallback is EXCLUDED from the denominator and
   reported separately as `instrument_failure`.** It is never counted as an empty body.
3. Report the empty count as `empty / (8 - instrument_failure)`, and **state both numbers**. If
   `instrument_failure >= 3`, n is too small to map to a branch and the run is **rerun**, not
   interpreted.
4. If `instrument_failure == 0` — the expected case, since the model is now warm — the branch table
   above applies unmodified.

## Also caveat T-066 in the AFTER reading

A candidate that dies on the 5s sandbox deadline under host load is reported through the same
channel as a candidate rejection. Any execution-stage failure must be checked against host load
before being attributed to candidate quality.


---

# ⛔ ALTERNATIVE MECHANISM, NAMED IN ADVANCE — the fix may address the wrong budget

**Timing:** written with the AFTER run at **Stage 2** (`Training CatBoost with Optuna HPO`),
**0 code-lab starts, 0 empty bodies observed**. No Stage 4 outcome exists. The prediction and the
branch table are **unaltered**. This is registered now precisely so that, if the ">= 6/8" branch
fires, the "name the second mechanism" requirement is discharged by a claim made *before* the
number rather than after it.

## The observation that prompted it

The AFTER run has produced **2 fallbacks, each immediately preceded by
`OllamaBrain received non-JSON output from model=qwen3:4b-q4_K_M`** — 2 for 2. The second came
after a **2.5-minute** generation. This is not a cold-start miss and not VRAM: the model
*responded*, at length, and the JSON did not parse.

## The mechanism

`be9d617` raised **`num_ctx` 3,584 -> 8,192**. `num_ctx` is the **INPUT** budget. The measured
"317 tokens short" shortfall it fixed was an *input* shortfall, and that defect was real.

**A truncated JSON response is an OUTPUT budget symptom**, and the output budget is untouched:

    AGENT_OUTPUT_RESERVE_TOKENS = 1_024        base_agent.py:27  -> num_predict

`qwen3` is a hybrid reasoning model that emits `<think>` blocks by default. **Nothing in
`shared_ollama.py` or `base_agent.py` suppresses it** — no `/no_think`, no `think: false`, no
`<think>` stripping. If reasoning consumes the 1,024-token output allowance, generation ends inside
the think block and the JSON object is never emitted.

> **Hypothesis: empty `code_body` is caused by OUTPUT exhaustion by unsuppressed reasoning tokens,
> not by INPUT truncation. If so, `be9d617` fixed a real defect that was not this one — exactly the
> ">= 6/8" branch, and the branch says do NOT revert.**

## How to discriminate — deliberately NOT run now

Running a probe during the AFTER run would add host load and perturb the very measurement in
progress (T-066), so this is specified and deferred:

1. Call the real `stage4_code_lab.py:74` schema at `num_predict=1024`, capture the **raw** string
   before JSON parsing, and measure what fraction is `<think>` content.
2. Repeat at `num_predict=4096` with the input budget unchanged.
3. **Discriminating outcome:** if empty/non-JSON rate collapses when only `num_predict` rises while
   `num_ctx` stays at 8,192, the output budget is the binding constraint and `num_ctx` was never
   the operative fix.
4. **Negative control:** raise `num_ctx` further with `num_predict` held at 1,024. If the rate does
   not move, input budget is confirmed non-binding.

⛔ **Do not run 1-4 until the AFTER run completes.** Concurrency would contaminate both.

## What this does NOT license

- **No revert.** The 317-token input shortfall was measured independently and is real regardless of
  which budget causes the empty bodies.
- **No claim that this IS the cause.** Two non-JSON events, one model, one run. It is a named
  candidate with a stated discriminating test, nothing more.
- **No amendment to the prediction.** If the count comes in at <= 2/8, this hypothesis is simply
  wrong and will be recorded as such.


---

# RESULTS — appended after the AFTER run. Pre-commitment above unaltered.

**UNGATED.** `qwen3:4b-q4_K_M`, host network, one full production run each arm, n=8 candidates.
AFTER run: 17:33:33 -> 18:57:58 (84 min), ended `ConfirmationFailedError` (expected: criterion
absent, B-1).

## The measurement, decomposed inside the Stage 4 window

| Stage 4 window (8 candidates) | BEFORE | AFTER |
|---|---|---|
| `structured circuit is open` — **NO model call** | **6** | **6** |
| `all models failed` — parse failure | 1 | 1 |
| **successful model responses** | **1** | **1** |
| empty code bodies | 7 | 7 |
| sandbox execution failures | 1 | 1 |

**Byte-for-byte the same decomposition in both arms.** `be9d617` changed nothing here, and the
raw headline is unchanged: **7/8 empty, before and after.**

## ⛔ The pre-registered rerun rule FIRES — and rerunning would be the wrong move

The rule committed before the run: *"Any candidate whose generating call returned a fallback is
EXCLUDED from the denominator... If `instrument_failure >= 3`, n is too small to map to a branch
and the run is **rerun**, not interpreted."*

    instrument_failure = 6 circuit-open + 1 parse failure = 7
    valid n            = 8 - 7 = 1

**The rule fires at 7, more than double its threshold.** But it was written assuming instrument
failures are *noise* — that a rerun would resample them away. **They are not noise here. They are
the answer.** The mechanism is structural: the circuit breaker opens and suppresses every
subsequent structured call for 120s. A rerun reproduces it exactly, as the two runs already
demonstrate by matching in every cell.

> **Invoking the rerun rule here would be running a weaker version of a question the design cannot
> answer.** Reported as unanswerable rather than re-run.

## Branch mapping

**">= 6/8 empty" FIRES** (7/8) -> *"truncation was NOT the cause; `be9d617` is a correct change to
a real defect that was not this one"* -> **and explicitly does NOT license a revert**, because the
317-token input shortfall was measured independently.

**The branch is correct and was reached for a stronger reason than it anticipated.** It expected to
distinguish truncation from some other generative cause. The actual finding is that **7 of 8
candidates never involved a generative act at all** — 6 were never sent, 1 came back unparseable.

The pre-registered alternative mechanism (output-budget exhaustion by unsuppressed `<think>`)
is **NOT confirmed and NOT refuted**: with a single successful call in the window there is no
evidence either way. It remains the P8 question.

## ⛔ What this design can and cannot resolve

**Can:** that empty `code_body` in production is dominated by *suppressed and unparsed calls*, not
by truncated ones; that `be9d617` does not move it; that the effect is deterministic across runs.

**Cannot:** anything about proposal quality, truncation, or model capability — **n=1 usable
candidate per run.** And that one was invalid: it referenced a column absent from the dataset
(`KeyError: 'income'` against NBA-draft columns), so **0/8 usable, 1/8 model-reached.**

**Alternatives, per the standing instruction to bring them rather than weaken the question:**
1. **Fix the parse failures first (P8, owner-ruled, in flight).** With the fallback rate near zero,
   this same design yields ~8 real candidates and becomes answerable as written.
2. Instrument the circuit breaker's contribution directly — **barred in P8 by owner ruling** until
   what trips it is fixed.
3. Bypass the brain and call the model directly for a truncation-only measurement — this is exactly
   P8 Phase 1, so it is already scheduled.

**(1) is the live path and needs no new ruling.**

## Finding most worth keeping

> **A "0/8 proposal yield" that reads as a model-quality result was 6 calls never sent, 1 unparsed,
> and 1 invalid.** Every quality figure this pipeline has produced sits on that decomposition, and
> nothing in the artifacts distinguishes the three.
