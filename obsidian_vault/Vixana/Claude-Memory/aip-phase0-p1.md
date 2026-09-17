---
name: aip-phase0-p1
description: "AIP Phase 0 + P1 loader — the benchmark scored 7 datasets on different data because the ID→name table was wrong, not the download."
metadata:
  node_type: memory
  type: project
---

# AIP Phase 0 CLOSED + P1 package 1 landed (2026-08-23)

Plan persisted at `/srv/vixana/docs/aip/AGENT_INTELLIGENCE_PLAN.md`. Findings at
`docs/aip/PHASE0_FINDING.md`, `phase1_corrected_specification.json`.

## ⛔ THE BENCHMARK REPORT IS SUPERSEDED
**Not a Bayes ceiling. Not leakage. The wrong datasets were scored.**

I first reported "wrong file cached under right name". **That was wrong too.** The script's
**ID→name table has wrong OpenML IDs**; the downloader fetched exactly what it asked for.
Verifying the file would NOT have caught it — the file was the honest contents of a wrong id.

| benchmark name | actually is | rows |
|---|---|---|
| `california_housing` | **mu284** (Swedish municipalities) | 284, not 20,640 |
| `concrete` | **ilpd** (Indian Liver Patient) | 583 |
| `cpu_act` | **cpu** | 209 |
| `segment` | **cnae-9** (text, 856 cols) | 1,080 |
| `vehicle` | **steel-plates-fault** | 1,941, not 846 |
| `wine_quality` | wine-quality-**white** only | 4,898, not 6,497 |
| `auto_prices` | auto_price | 159 |

⇒ **R² = −31.2 is a regressor on 284 rows of an unrelated table.** The `vehicle` **1.0000**
is a perfect CV score on a different, easier problem under vehicle's name.

**Three groups, re-derived live from OpenML (owner said not to take a recalled list):**
- **A. FULLY CLEAN (9):** bank-marketing, car, cmc, credit-g, kc1, kr-vs-kp,
  phishing-websites, steel-plates-fault, wilt
- **B. NAME-ONLY (3)** right data, non-canonical alias: blood-transfusion →
  `blood-transfusion-service-center`, housing → `boston`, wall-following →
  `wall-robot-navigation`
- **C. SUBSTITUTED (7):** the table above

**Part 7 targets stand for A **and** B = 12 datasets** — the owner's list had
blood-transfusion in A; it is B.

## ⛔ THE STRUCTURAL DEFECT, which outranks the loader
The reported score is **`max(stage2 candidate val_score)`** — a maximum over candidates of a
**validation** score. **The winner's-curse statistic reported as a benchmark result**, on
every dataset including the correctly-loaded ones.
Compounding: **a crashed seed is recorded as `0.0` and averaged in**; and
`except ConfirmationFailedError: pass` swallows the `INCONCLUSIVE` that every run produced.
⇒ **The harness cannot distinguish success, failure, and crash.**

## Also corrected: the harness does NOT bypass the reasoning plane
It builds `OllamaBrain` and `V5Pipeline` directly. The plan's assumption was wrong.
It lives in `/home/shady/Vixana` (dirty main), **not** the canonical `/srv/vixana`.

## P1 package 1 — `731b323`, gate `14 failed / 1297 passed / 0 new / 0 fixed`
`backend/benchmark/dataset_identity.py`. Name checked against OpenML **before any cache is
read** (DI-10) — a cache from a wrong id is indistinguishable from a correct one on disk.
**Deliberately strict:** normalisation is case+separators only. `auto_prices` vs
`auto_price` fails, and the remedy is to fix the SPEC to the canonical name. **DI-2b is
why:** any rule lenient enough to accept that also accepts `wine_quality` as
`wine-quality-white` — a real substitution. `IdentityUnverifiable` ≠ mismatch: a network
failure means UNKNOWN, and DI-4 asserts that does not read as verified.

**Next, in order (owner ruling): the scoring path, then the executor.** The scoring fix
changes every number, so it must land before the executor fix is measured or the
improvement cannot be attributed.

---

## ⛔⛔ P1 package 3 — THE EXECUTOR DEFECT, MEASURED. `dd15de9`, gate **12 failed / 1312 passed**

**BASELINE MOVED 14 → 12. First baseline movement in the project.** Predicted 2 fixed / 0 new
BEFORE the gate; gate returned exactly those two. New artifact `gate-baseline-12.txt`;
`gate-baseline-14.superseded.txt` retained so earlier runs stay verifiable.

### The mechanism, measured not guessed
`MetricPolicy.for_target` did `primary = primary_override or "accuracy"` **regardless of class
balance**. Optimising accuracy on an imbalanced target selects the **majority-class predictor**,
because that genuinely IS the accuracy-maximising model.

| dataset | pos rate | majority acc | majority AUC | REPORTED AUC |
|---|---|---|---|---|
| bank-marketing | 0.1170 | 0.8830 | **0.4999** | **0.5002** |
| blood-transfusion | 0.7620 | 0.7620 | 0.4966 | 0.5264 |

**0.5002 is the majority classifier's AUC to four places.** The search was not failing — it was
succeeding at the objective it was given, and the objective was wrong.

### What the data actually supports (five-line sklearn baseline)
blood-transfusion **0.7514** (target ≥0.72) · bank-marketing **0.7653** without `duration`
(target ≥0.75). **Both cleared before any Vixana machinery.** The Bayes-ceiling claim is refuted
by measurement.

### ⛔ A NUMBER I ALMOST REPORTED — the third post-outcome leak this session
bank-marketing reaches **0.9065 / 0.9306** *with* column V12. **V12 is `duration`**, which
OpenML documents as unknowable before the call completes. Published baselines ~0.766 match the
**without-duration** 0.7653 almost exactly. Reporting 0.93 would have repeated the `Age` mistake.
⇒ **When a measured number BEATS the published baseline, suspect a leak before celebrating.**

### Layer isolation — the loss was not where it looked
plain logreg 0.7514 · `v6_arms._build_preprocessor`+logreg **0.7514** · `fit_oof` linear **0.7512**.
Preprocessing and modelling were both intact; the defect sat above them in the objective.

### The recurring shape, third instance
`test_stage2_agentic_hpo` **already asserted the correct contract and had been failing
throughout**. Phase 4 found the `Age` leak and Phase 6 ignored it. The AIP report's ceiling claim
sat beside a failing leakage detector. **A specification nothing consumes is decoration.**


## P3-a CLOSED `b4958d9` — the instrument before the census

Gate `224c0155`: **9 failed / 1357 passed, 0 new / 0 fixed**, predicted before dispatch.
Digest stable, head matched.

**The package inverted the plan.** AIP §3.4 asks "how often the circuit opens, on which
models, **with what error**". The code could not answer: `ollama_brain.py` recorded
`last_structured_failure_reason = "all_models_failed"` — a CONSTANT — while the real exception
was logged and discarded. One string for five worlds (unreachable / missing model / timeout /
rejected format param / response arrived unparseable). Four are transport, one is not.

Measuring the census first would have returned `all_models_failed` for every sample — a
green-looking measurement certifying nothing. **A single-constant failure reason is a check
whose success condition is satisfied by five different worlds.**

⛔ **The observed `Code body is empty` (8/8) names the WRONG SUBJECT.** It comes from
`ast_validator.py:214` rejecting the DETERMINISTIC FALLBACK's output — two steps downstream of
the circuit, carrying no evidence about schema validity. The owner's framing ("the model can't
emit schema-valid JSON") was one hypothesis of five, and the one the error least supports.

### ⛔ The same defect, one layer down, inside my own fix
Codex found `SharedOllamaClient._request_local_text()` silently catching a rejected
format/schema request and retrying `/api/generate`. **`FORMAT_UNSUPPORTED` was UNREACHABLE in
production while my acceptance tests PASSED** — they injected at the brain boundary, above
where the evidence was discarded. A census on that instrument would have reported ZERO format
failures and concluded the schema parameter works. **I built an instrument against
evidence-discarding and left evidence-discarding intact directly beneath it.**
Sixth Codex contradiction; sixth time correct.

### ⛔ THE FINDING — a category I deleted is the most useful output
**This stack has NO parsed-response-vs-`response_schema` validation boundary.** Nothing
compares a parsed response to the schema requested. Schema-invalid output is **UNOBSERVED,
not passing.** `SCHEMA_INVALID` was REMOVED rather than shipped: it would have reported zero
occurrences and read as validation success — the P2 defect exactly (nine members, zero emit
sites, green test certifying the vocabulary through a six-hour hang).
`test_every_structured_failure_category_has_a_reachable_emit_path` fails if the vocabulary
regrows a decorative member.

**Consequence for the owner's decisive question:** *"can the local model emit schema-valid
JSON?"* is **not answerable by observation today, because nothing checks.** P3-b can report
circuit-open frequency and transport-vs-response-side split. It CANNOT report schema validity
until that boundary is built — likely its own small package before the census means what it
is wanted to mean.

⛔ **P3-b inherits (recorded in-code):** the unavailable-model cache (P2/TAU-12) classifies
only the FIRST failure per model; later ones are suppressed, not categorised. A naive tally
under-reports every category except whichever fired first per model.

## Ticket premises re-derived 2026-08-25 (both UNMOVED)
- TRANSFORM-STATE-CAPTURE-001 — expiry NOT tripped; all four callers still construct a fresh
  executor (`stage1_data_council:1708`, `experiment_runner:56`, `replay_v5_baseline:54,56`).
- GATE-INTERPRETER-BINDING-001 — premise HOLDS; the runner still records no interpreter
  identity.


## P3-a2 CLOSED `603cc64` — the validation boundary now exists

Gate `6655d0b0`: **9 failed / 1361 passed, 0 new / 0 fixed**, predicted before dispatch.
Digest stable, head matched. Baseline unchanged at 9.

**Nothing was built — two existing things were joined.**
`build_json_schema_from_response_schema` already converted the caller's `response_schema`;
`ollama_brain.py:486` already SENT it to Ollama as the `json_schema` parameter. The schema was
built, transmitted, then **discarded as a validation instrument**. `jsonschema==4.26.0` was
already installed AND already in the receipt-bound lock — no dependency change, no re-mint.

⛔ **Third instance this session of a capability that existed in parts and was never wired:**
τ had a vocabulary with zero emit sites; `agent_loop` had no production caller; the schema was
built and never used to validate. **The recurring defect in this codebase is not missing
capability — it is unconnected capability.**

### Placement was DERIVED, and the derivation mattered
Owner constraint: trace the parse path, do not pick the obvious spot — the previous two
packages both inverted because the natural instrumentation point sat ABOVE the layer that
mattered. Tracing found **TWO** sites where raw text becomes a dict: `json.loads(cleaned)` and
the bracket-matching fallback. **Instrumenting only the first would have missed every response
recovered by the fallback, and the tests would still have passed.**

### RECORDS, does not ENFORCE (owner ruling)
A schema-invalid response is still returned unchanged; circuit stays closed; no fallback, no
retry. Verified STRUCTURALLY (no added line touches `circuit_open`/`raise`/fallback/
`MAX_RETRIES`) and by asserting the RETURNED VALUE, not merely that nothing threw. What the
pipeline should DO about invalid responses is a separate ruling — landing capability and
behaviour together makes neither attributable.

`SCHEMA_INVALID` returns to the vocabulary **with a real emit site** (`:592`, reached via
`reason → _call_ollama → extract_json`). Retains the raw failing text AND which jsonschema rule
failed, in a buffer separate from parse failures. A count gives a rate and nothing about cause;
"missing required key" vs "wrong type" point at different fixes.

## ⛔ P3-b PRE-COMMITMENT INPUTS (owner-ruled: these belong in the pre-commitment, not only in-code)
1. **The unavailable-model cache (P2/TAU-12) classifies only the FIRST failure per model**;
   later ones are suppressed, not categorised. A naive tally has a denominator that is wrong
   **in a way that looks fine.** Work per-model-first-failure, or reset routing state
   deliberately and say so.
2. **The boundary is NEW as of `603cc64`.** Any schema-failure rate is measured from this
   commit forward. **There is no historical rate, and the 8/8 figure is NOT one** — that named
   `ast_validator.py:214` rejecting the deterministic fallback's output, two steps downstream
   of the circuit, carrying no evidence about schema validity.

## Injection-proof rule (owner, from the P3-a near-miss)
> **Injection tests the path from the injection point DOWN, and says nothing about the path
> above it.** A test that injects above the defect certifies the layer it entered, not the path
> production takes.

This is the one weakness of the injection method this project defaults to. It is how
`FORMAT_UNSUPPORTED` was unreachable in production while its acceptance tests passed.


## P3-b CLOSED `8cc6eff` — structured output is NOT the binding constraint

Gate `3eb78f55` @ `0f5fbd5`: **9 failed / 1363 passed, 0 new / 0 fixed.** Digest stable, head
matched. Baseline unchanged at 9.

**THE ANSWER to the AIP's decisive question.** Ungated, host network, `qwen3:4b-q4_K_M`, the
REAL `stage4_code_lab.py:74` schema, n=8, routing reset between samples:
**8/8 schema-valid AND 8/8 AST-passed** — the exact inverse of the reported 8/8 failure, at the
same gate. §3.4's "binding constraint" is not binding here.

### ⛔ The pre-registered control FAILED FIRST, and that is the whole value
Predicted 100% `transport_unreachable`; got `{"format_unsupported": 6,
"transport_unreachable": 3}`. A bare `except Exception` around the schema-bearing `/api/chat`
attempt labelled **every transport failure as a schema rejection** — a false positive in the
most damaging direction, since "the schema parameter is rejected" invites shrinking the schema
or abandoning structured output when the server is merely unreachable.
**Had the control not been pre-registered, the census would have reported format rejections
that never happened and P5–P8 would have been ruled on from it.** Fixed `0f5fbd5`, in TWO
sites (I identified one, from a grep). Re-run: `{"transport_unreachable": 9}`, exact match.

### Three honesty markers on the result
1. **The outcome was NOT pre-registered** — "no failures at all" is absent from the branch
   table. Licence recorded post-hoc and marked as such.
2. **I measured the WRONG SCHEMA first** — an n=6 6/6 on a toy two-scalar schema of my own
   invention, when the stated subject was `stage4_code_lab.py:74`. Nearly reported it.
3. **The original 8/8 stays UNDETERMINABLE.** Consistent with a network artifact; not proof,
   because the artifact does not record its environment. Not settled by plausibility.

### ⛔ NEW FINDING — degenerate proposal diversity (lands on P5)
**7 of 8 `code_body` responses were IDENTICAL IN LENGTH (109 chars).** The model returns
essentially the same proposal every time. Not a validity problem, and **invisible to every
check that exists.** A search whose proposal distribution is degenerate does not search — it
repeats. **Measure proposal diversity BEFORE P5 assumes a candidate pool exists;** an operator
set and selection policy over one repeated candidate is theatre.

### ⛔ STANDING CEILING recorded before P4 — two evidence classes
`PrivateNetwork=yes` means **no gated test can ever exercise a real model call.** P4–P8 all
involve model calls, so the agent layer's real behaviour is unmeasurable inside the environment
that produces the baseline. Not a defect — the isolation is deliberate.
- **GATED** — reproducible, digest-bound, deterministic mock brain ONLY. The control arm, and
  the reason the mock brain is PERMANENT rather than scaffolding.
- **UNGATED** — real model, host network, NOT gate-verifiable, environment stated inline.
Every AIP result from P4 on carries its class; they must never be conflated. Written down
before P4 because *the pressure to blur it arrives the first time an ungated result is good.*


## P5-a CLOSED — `c9a5b6f` (tau) + `647e027` (family_budget)

Both gates: **9 failed, 0 new / 0 fixed**, predicted before dispatch. Digests stable, heads
matched.

### The rule, earned three times
> **Both the signal and the noise must come from the raw series. The running best is unusable
> for either.**

⛔ **A running best is monotone and SATURATES ON NOISE.** For a volatile series it is inflated
by an early lucky draw, so its later delta is ~0 regardless of trend. Measured: envelope
**0.00061** (improving) vs **0.00000** (flat) against MDE **0.02868** — *no threshold separates
them.* Raw half-difference: **0.03523** vs **0.00323**. **Never fixable by tuning.**

### ⛔ `d97f15b` stated the defective design AS the correction
"Improvement now comes from the running best, noise from the raw scores." The first half is the
bug. I diagnosed the envelope trap, fixed the half I was looking at, enshrined the other half in
the same sentence, and shipped it green — approved and quoted back approvingly.
**The half you examine gets fixed and validated; the half you don't gets certified by
proximity.** It survived because the P2 fixtures used a LARGE signal. The RED proof needed a
signal SMALL relative to its noise — a case those tests could not reach.

### Split ordering was the right call (owner-ruled)
`tau_controller` first — no production caller, so its gate was **provably unmoved**, giving a
clean discrimination proof (2 failed → 5 passed, both flat CONTROLS still firing). Then
`family_budget` as the measurement-affecting wired change, **reusing** the corrected
implementation rather than writing it twice. Same attributability reason as P2b/P2.

### ⛔ MEASUREMENT BOUNDARY 2026-08-25 `647e027` — FamilyBudgetPolicy is WIRED
| series | before | after |
|---|---|---|
| volatile_improving | 15, early_cut | **40, continue** |
| volatile_flat | 15, early_cut | 13, plateau_stop |

early-cuts **2→0**, plateau-stops **1→2**; 2 of 4 changed. **A genuinely improving family was
being cut at trial 15 on every study that ran** — its best model never found.
**This is a POLICY change, not a tuning change:** a family now continues if its raw trend
exceeds its OWN noise, a different rule from "its best got better."

`early_cut_delta`/`plateau_delta` were DERIVED to have no external readers and REMOVED rather
than left as declared-and-unread config — *a constant that looks like a tunable but tunes
nothing is worse than no constant.* `extend_delta` is still live in `_allowed_trials`; also
derived, after I declined to assert either way having described a different function in that
same file from its name earlier the same day.


## P5-c CLOSED `adcd2dc` — the FIRST genuine build in this plan
Gate `05f26a4a`: **9 failed / 1407 passed, 0 new / 0 fixed.** Digest stable, head matched.

Nine prior packages resolved to WIRING capability that already existed. This is the exception —
and the recon narrowed even it: the never-executed boundary already existed (`ast_validator`), a
candidate type already existed (`CodeFeatureCandidate`, carrying `parent_node_id`), and closed
vocabularies already existed in `plan_schema` **as comments, unenforced**. The only thing absent
anywhere was the **Pass A/B declaration mechanism** — one comment in `physics_math_kb.py:837`.

Ten kinds DERIVED from `data_transforms.py`, not from my list; Codex found **sum** and
**difference**, which I had not named. Exclusions each carry a stated reason: log transform and
hashing are **already owned by `plan_schema`** (adding them would be a second implementation of
an existing vocabulary — the divergence pattern avoided PROSPECTIVELY for once); threshold
indicators couple to proposal/selection and mutate sample weights; domain composites are
dataset-specific (the `0b497bf` defect); arbitrary snippets are incompatible with a
never-executed contract and no bridge was built.

⛔ **Acceptance is BEHAVIOURAL, not declarative.** Each kind's DECLARED pass is proved against
what it COMPUTES: Pass A row-0 output invariant when every other row changes; Pass B not. Fold
locality asserted separately — each Pass B operator replays fixed training state, so changing
validation rows without refitting leaves row 0 unchanged. That is P2b's leak class (`67a0ab6`)
asserted by construction rather than by reading a declaration.

Guarded structurally: AST test confirms no `eval`/`exec`/`compile`/`__import__`/`importlib`,
unresolved dynamic calls failing BY NAME. Every enum member has a constructor.


## P5-d CLOSED `c7c38b0` — π_sel, and the vocabulary deadline discharged
Gate `cf697a41`: **9 failed / 1416 passed, 0 new / 0 fixed.** Digest stable, head matched.
**Sixteen packages, sixteen gates, every prediction met; baseline has never moved off 9 except
where predicted.**

**Adopted `FeatureProposal`** — live via DEFERRED imports (`v5_pipeline:176,806` →
`iterative_feature_research:116` → `feature_experiment:128,159`), the SIXTH surface, and the
previous five would all have reported it dead.

⛔ **`kind` stays `ProposalKind`.** An earlier ruling to merge it into `FeatureOperatorKind` was
WITHDRAWN: `ProposalKind` answers HOW a feature is obtained
(`derived_formula|bounded_synthetic|external_enrichment`), `FeatureOperatorKind` answers WHICH
operation. Orthogonal, composing. Merging would have destroyed a distinction with real
approval-path consequences. **The operator goes in `formula_or_spec`, whose own field comment
already said "typed formula (derived) or spec JSON" — the type specified the placement before
either of us asked the question.** After five misread names in this area, a field comment
resolved it.

⛔ **My first backtracking fixture was TOO WEAK and its own output caught it.** Best-node-is-a-
dead-end was passed by merely FILTERING unexpandable nodes — no backtracking required. It would
have certified a non-backtracking policy while looking rigorous. Strengthened so `greedy_descent`
returns **None** (structurally stuck) while the global frontier returns C. The control lives IN
the test so the discrimination cannot silently rot.

**Intervals, not points:** 0.80±0.01 and 0.80±0.15 are EQUAL under a point estimate; bounds
0.780 vs 0.506. ⛔ **Undefined dispersion EXCLUDES a node rather than reading as zero** —
otherwise an unmeasured node has the tightest interval and always wins: the point-estimate defect
inverted, absence of measurement becoming maximal confidence.

⛔ **My contract was SELF-CONTRADICTORY** — "reuse `raw_score_statistics`" and "do NOT touch
`raw_score_statistics`". Codex refused rather than picking an interpretation (10th contradiction,
10th time correct). A local `mean - 1.96*sd` would have been the SECOND dispersion implementation
— **the constraint would have caused the exact divergence it was written to prevent.** Resolved
by extending the shared module: purely additive, zero deletions, both existing functions untouched
because `family_budget` (WIRED) and `tau_controller` consume them.


## ⛔ CORRECTIONS 2026-08-25 — three, all about the record rather than the code

### 1. The cohort is TEN, not twelve (and was NINE before this correction)
`phase1_dataset_identity_truth.json` recorded `identity_holds: 9`. **The owner said "twelve
correctly-loading datasets", I repeated it in three messages, and it survived in both
directions.** After resolving blood-transfusion it is **10 holds / 9 fails of 19**.

⛔ **A NEW mechanism, distinct from every other stale figure this session:** the measurement
EXISTED, was CORRECT, and was explicitly LABELLED *"Derived, not taken from the benchmark's
specification table. The owner asked for re-derivation rather than accepting a recalled list."*
It lost anyway — **because neither of us reopened a file we had both already read.** Every other
stale figure was recalled in the ABSENCE of a measurement; this one was recalled AGAINST one.

### 2. blood-transfusion: GROUP B, not group C
OpenML id 1464 **is** `blood-transfusion-service-center` — 748 instances, 4 predictors + target,
2 classes. Declared ID correct, DATA correct, only the name string differs (`_normalise` strips
case and separators only). Spec corrected to the canonical name — the `auto_prices → auto_price`
remedy. `5b8d839`.
**"identity fails" read identically for a naming artifact and for wrong data until separated** —
which is the distinction the loader package exists to make.

### 3. ⛔ My exposure alarm was FALSE, and wrong in the alarming direction
I said *"that is the dataset every measurement in P3, P5 and the operating-point package ran
on."* **No session measurement loads a dataset at all** — verified: no `read_csv`,
`fetch_openml` or `load_verified` in any of the six scripts. `748` was an ARGUMENT to
`derive_budget`; `"blood-transfusion cls best=0.78 n=748"` was a scenario LABEL; the prompts
describe INVENTED columns. Those packages measured MODEL PROPOSAL BEHAVIOUR, not a dataset.

**I read a string in my OWN NOTES and inferred a dataset had been loaded.** Sixth instance of
name-read-as-specification, and the first where the misread text was written by the person
misreading it.

> ⛔ **Wrong in the alarming direction is the direction that wastes a ruling.** The owner would
> have re-run three packages on my say-so. What stopped it was verifying my own alarm — and the
> check came AFTER the escalation. **Verifying before raising is cheaper than verifying after.**
