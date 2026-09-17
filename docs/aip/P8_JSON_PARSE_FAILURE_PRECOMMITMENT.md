# P8 — eliminate JSON parse failures in the agent layer: pre-commitment

**Written BEFORE any measurement. Owner-ruled package, ahead of the wiring work.**

## The defect, and why it outranks what it was found inside

Measured across two full production runs, by counting **both** fallback messages:

| | BEFORE (`v5slice_run.log`) | AFTER (`v5slice_after.log`, partial) |
|---|---|---|
| `all models failed` — after a non-JSON parse failure | 8 | 6 |
| `structured circuit is open` — **returns without calling the model** | **33** | **26** |
| successful responses (`responded in`) | 14 | 13 |
| **fallback rate** | **0.745** | **0.711** |

⛔ **Provenance, stated because both numbers were first reported wrong.** I initially recorded this
ceiling as "~1 call in 3" (0.350/0.316) by counting only `all models failed`. That was an
**undercount** — I measured one of two fallback messages and reported it as the rate. The
circuit-breaker path is the larger one and it never calls the model at all. Both figures above
supersede the published ones; the undercount is retained in [[r0-realignment]] ceiling 5 rather
than overwritten.

**Cascade mechanism** (`ollama_brain.py:346-356`, verified to log once then `return`): one parse
failure opens the circuit; for the next **120 seconds every structured call returns a canned
response with no model call**. 8 parse failures produced 33 suppressed calls.

**Every `all models failed` event — 11 of 11 across both runs — was preceded within three lines by
`received non-JSON output`.** The model was reachable every time. This is a parse problem, not an
availability problem.

## ⛔ Owner constraint: the budget is NOT sacred

`AGENT_OUTPUT_RESERVE_TOKENS = 1_024` (`base_agent.py:27`) is a number someone picked. The binding
limit is the model's context window — `num_ctx` is at **8,192** against a **32,768** minimum across
the routed set. **Both can go higher.** If the model needs 4,000 or 8,000 output tokens to finish a
JSON object after its reasoning block, it gets them.

> **Derive the requirement. Do not guess it, and do not set the minimum that worked once.**
> A budget exactly sufficient today fails on the next longer prompt. This is the **second** time in
> this project a budget has been correct for a premise that stopped being true.

## Phase 1 — raw-response measurement (the requirement falls out of this)

Capture the **raw string before JSON parsing**. Every prior instrument in this stack inspected the
*parsed* artifact and therefore could not see this at all.

Per response record: total chars and est. tokens; `<think>` block char/token count and whether it
**closed**; whether a `{` ever appeared; whether the JSON object closed; the API's reported stop
reason (`done_reason` — `stop` vs `length`); and elapsed time.

**`done_reason` is the decisive field.** `length` means the budget was hit; `stop` means the model
chose to end. A budget fix is licensed by `length`, and is the wrong fix for `stop`.

### Design — 2x2 factorial, both axes crossed, plus the observed baseline

| arm | `think` | `num_predict` |
|---|---|---|
| **A** (production baseline) | on | 1,024 |
| **B** | on | large (>= 4,096) |
| **C** | **suppressed** | 1,024 |
| **D** | suppressed | large |

⛔ **CORRECTED BEFORE MEASURING — my claim that "nothing in the stack passes `/no_think` or
`think: false`" is FALSE.** Derived by reading `shared_ollama.py`, not by running anything:

    shared_ollama.py:318
    think_requested = _env_flag("VIXANA_ENABLE_THINKING", True) if thinking_requested is None
                      else bool(thinking_requested)

**Thinking is plumbed end-to-end and defaults to ON.** `think` is an explicit parameter of both
`_post_generate` (:582) and `_post_chat_structured` (:615) and reaches the Ollama payload.
**Arm C is therefore an environment variable, `VIXANA_ENABLE_THINKING=0` — no code change.** Had I
measured before reading, I would have built a suppression mechanism that already existed.

Whether the flag actually changes model behaviour is still an outcome: if arm C equals arm A, the
flag is not taking effect and that is reported, not absorbed.

## ⛔ SECOND FINDING, derived by reading — the no-think RETRY IS UNREACHABLE for this failure

`shared_ollama.py:439-441` — the non-JSON branch:

    if expect_json and not _is_json_text(text):
        warnings.append(...)
        last_exc = StructuredOutputUnparseableError(text)
        continue                      # -> next MODEL

`continue` advances to the next candidate **model**. The `think=False` retry (:464-474) sits in the
`except Exception:` handler and fires only when the request **raises**.

> **A non-JSON response does not raise. It takes `continue`. So the retry-without-thinking recovery
> path NEVER EXECUTES for the failure mode that produces every fallback in both production runs.**

The recovery for this exact defect was written, and is dead code with respect to it. Same family as
this project's recurring finding — a control that exists, works, and sits on a path nothing reaches
([[wp3-step5-recon]], T-035, clause 27).

⛔ **This is a candidate one-line fix independent of any budget change**, and it must be measured
**separately** from the budget arms or the two become unattributable — the same reason the owner
barred touching the circuit breaker in this package. Filed as **T-068**.

**n >= 12 per arm**, across **>= 4 distinct prompt contexts** (a fixed prompt repeated measures
determinism, not capability — established in P5). The real `stage4_code_lab.py:74` schema, since a
toy schema would not reproduce the failure.

**Class: UNGATED.** Real model `qwen3:4b-q4_K_M`, host network, not gate-verifiable.

## Pre-registered branches

| outcome | licenses | does NOT license |
|---|---|---|
| **`done_reason == "length"` dominates in A, and `<think>` is most of the output** | output exhaustion by reasoning is the cause; set the budget from the observed requirement | any claim about the circuit breaker's contribution |
| **Suppression (C) alone drives parse failures to ~0** | suppression is the cheap fix; prefer it to paying reasoning tokens on every call | dropping the budget increase — headroom is still required |
| **Larger budget (B) alone drives failures to ~0, suppression ineffective** | the model needs room to reason AND emit; buy it | that suppression was tried correctly — verify the flag took effect |
| **Only D works** | both are required; report the interaction | treating either alone as sufficient |
| ⛔ **`done_reason == "stop"` dominates and JSON is still malformed** | **the budget is NOT the cause.** The model is emitting invalid JSON by choice — a prompt/schema/grammar problem, and this package's premise is FALSE | any budget change; report and stop |
| **Nothing reproduces the failure at all** | the INSTRUMENT failed, or the failure is context-dependent in a way the 4 contexts miss | anything |

## Phase 2 — acceptance is the FALLBACK RATE on a real run, not the parse rate

⛔ Owner-set. A parse-rate improvement in a harness is not the deliverable.

Re-run the full production slice with the chosen configuration and report, **on matched
denominators**:

    circuit is open   = N        all models failed = N        successful responses = N
    fallback rate     = (circuit_open + all_models_failed) / (that + successes)

**Success = fallback rate near zero.** Baselines to beat: **0.745** BEFORE / **0.711** AFTER, both
stated with the undercount provenance above.

## ⛔ Do NOT touch the circuit breaker's 120s window in this package

Owner ruling. That amplifier is a separate defect and a separate ruling. **Fix what trips it
first** — then how much of the cascade was ever real becomes measurable rather than assumed.
Changing both at once makes neither attributable.

## Cost measurements — required, not optional

The card is a **4 GB GTX 1650**, currently **429 MiB free with the model loaded at `num_ctx=8192`**.
Larger context and larger output budget both consume KV-cache memory.

Report per configuration: whether the model still **loads**; peak VRAM; **latency per call**; and
whether latency makes a full production run unworkable. A configuration that eliminates parse
failures but triples run time is a trade the owner rules on, not one I take silently.

## Stated limits (0al)

- One model, one schema, one host, one dataset. Says nothing about other routed models.
- The BEFORE/AFTER baselines come from runs whose Stage 4 never completed in the AFTER case at
  time of writing; the AFTER figure is **partial** and labelled as such wherever quoted.
- T-066 applies to any execution-stage timing in this package.


---

# PHASE 1 RESULTS — appended after the run. Pre-commitment above unaltered.

**UNGATED.** `qwen3:4b-q4_K_M`, host network, `/api/chat` with the real Stage 4 schema,
temperature 0.0, `num_ctx=8192`. **n=12 per arm** (4 contexts x 3 reps), 48 calls,
**0 transport failures**.

| arm | think | num_predict | parses | done=length | eval med | latency med |
|---|---|---|---|---|---|---|
| **A** baseline | on | 1,024 | **3/12** | **9** | 1,024 (pinned at cap) | 77.4s |
| **B** | on | 4,096 | **12/12** | 0 | 80 | 112.6s |
| **C** | **off** | 1,024 | **12/12** | 0 | 70 | **4.8s** |
| **D** | **off** | 4,096 | **12/12** | 0 | 70 | **4.8s** |

## The mechanism, resolved exactly

An internal inconsistency in the first pass forced this open: arm B reported `eval_count=80` while
carrying 6,106 chars of thinking. Both could not be true under one definition.

**`prompt_eval_count` rises from 218 (arm A) to 2,116 (arm B) for the SAME prompt.** The delta is
the thinking block being **re-fed as prompt for a second pass**. Ollama generates reasoning, then
re-prompts with it included; `eval_count` reports only the final answer.

> **`num_predict` caps the THINKING phase.** Reasoning needs ~1,900 tokens against a 1,024 budget,
> so generation dies mid-thought, never reaches the answer, and `content` is **empty**.
> **That is the empty `code_body`.**

**Internal validation, exact:** minimum observed total requirement is **991 < 1,024**. That is
precisely why **3 of 12** arm-A calls succeeded — the successes are the calls whose reasoning
happened to fit under the cap. The failure is not stochastic; it is a threshold.

## The requirement — derived, not guessed

| thinking ON | tokens |
|---|---|
| thinking | min 921 · med 1,338 · **max 1,986** |
| answer | min 67 · med 80 · max 100 |
| **total** | min 991 · med **1,424** · **max 2,061** |

**Production's 1,024 sat below the MEDIAN requirement and at half the max.**
With thinking **off**: total generation **60-78** tokens.

## Branch mapping

- **"`done_reason == length` dominates in A"** — **FIRES.** 9/9 of arm-A failures are `length`.
- ⛔ **"`done_reason == stop` and JSON still malformed -> premise FALSE"** — **REFUTED, 0/9.**
- **"Suppression (C) alone drives failures to ~0"** — **FIRES.** 12/12 at 4.8s.
- **"Larger budget (B) alone drives failures to ~0"** — **ALSO FIRES.** 12/12 at 112.6s.
- Both single-factor branches fire, so **"only D works" does NOT apply.** The factors are
  independently sufficient; the choice between them is **cost**, and the cost gap is 23.5x.

## Cost — measured on the 4 GB GTX 1650

**The GPU is already saturated.** `size_vram` is **3.36 GB at both** `num_ctx=8192` and `16384`;
raising context does not fit more on the card, it grows total footprint **4.31 -> 5.57 GB** and
pushes the remainder to **CPU** (0.95 -> 2.21 GB offloaded).

    num_ctx= 8192  think=off  num_predict=4096   latency med 5.23s
    num_ctx=16384  think=off  num_predict=4096   latency med 8.38s      (+60%)

## ⛔ The interaction that would have re-introduced the defect

`base_agent.py`: `MAX_AGENT_INPUT_TOKENS = num_ctx - AGENT_OUTPUT_RESERVE_TOKENS - 103 - 1`.
**Raising the reserve SHRINKS the input budget.** At `num_ctx=8192`, `reserve=4096` yields
**3,992** against the measured **3,901**-token input requirement — **91 tokens of headroom**, and
input truncation (the defect `be9d617` was written to fix) returns on the next slightly larger
context. The obvious fix would have quietly undone the previous one.

## Recommended configuration — derived, with headroom, not the minimum that worked

    AGENT_OUTPUT_RESERVE_TOKENS  1_024 -> 3_072
    OLLAMA_REQUEST_NUM_CTX_TOKENS      8_192  (UNCHANGED - avoids the +60% CPU-offload penalty)
    thinking                            OFF by default

| clause | value | headroom |
|---|---|---|
| output vs think-ON max (2,061) | 3,072 | **1.49x** |
| output vs think-OFF max (78) | 3,072 | 39x |
| input budget 8192-3072-104 = **5,016** vs required 3,901 | | **1.29x** |
| latency | 5.2s | no penalty |

**Thinking off is the operating default and the budget still covers thinking ON** — so flipping
`VIXANA_ENABLE_THINKING` back on cannot resurrect the failure. That is the specific trap the owner
named: a budget correct only for the premise currently in force.

## Stated limits (0al)

- One model, one schema, one host. n=12 per arm across 4 contexts.
- `est_*_tokens` (chars/3.2) **overestimates** on reasoning text - 1,503 est vs 1,024 true. **Every
  figure above uses `eval_count`/`prompt_eval_count`**, never the estimator.
- Latency medians exclude a first-call warm-up outlier (13.07s / 17.76s), which is reported here
  rather than dropped silently.
- Phase 2 (production fallback rate on matched denominators) is **not yet run**; no acceptance
  claim is made from Phase 1.
