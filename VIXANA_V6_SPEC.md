# Vixana v6 — Defect Register, Competitive Architecture Analysis, and Implementation Specification

**Author of record:** Shady Mayez, Arab Open University – Egypt Branch
**Basis document:** *Vixana: Execution-Audited Agentic AutoML and the Silent-Degradation Problem in Bounded Reasoning Pipelines* (2026-09-15)
**Spec date:** 2026-09-17
**Status:** implementation-ready. Sections 1–5 are analysis. Section 6 onward is the executable brief.

---

## 0. How to use this document

This file has two audiences.

**Sections 1–5 are for you (the human).** They contain the competitive analysis, a re-reading of your own benchmark numbers, and the full defect register. Read them before you let anyone touch the code, because a few of the conclusions contradict the plan you were given previously.

**Sections 6–10 are the prompt.** They are written to be handed directly to a coding agent (Claude Code, Cursor, Codex CLI) as a work brief. Each work package is self-contained: objective, files, contract, acceptance criteria, and test. Feed them **one work package at a time**, in order. Do not paste the whole document into an agent and say "implement this" — WP-0 through WP-3 change the measurement substrate, and if they are not landed and verified first, every later measurement is uninterpretable, which is exactly the failure mode your own paper documents.

A short instruction block for the coding agent is provided in Section 6.0.

---

## 1. Executive assessment

### 1.1 What you actually built

Your paper's real contribution is not the predictor. It is the **audit harness**. Partition custody with SHA-256 commitments, one-shot terminal ledger, Ed25519 execution receipts, the Pass A/Pass B boundary with a metamorphic locality test, liveness telemetry that separates genuine model calls from fallbacks, and detection-floor accounting — that combination does not exist in AutoGluon, Auto-sklearn, LightAutoML, FLAML, MLZero, or AIDE. None of them can tell you whether the agent that "decided" something actually ran. You can. That is a defensible, publishable, and genuinely novel asset, and your instinct to release `vixana-audit` standalone is correct.

### 1.2 What is actually broken

The honest summary of the 19-task benchmark is that **the LLM layer contributed approximately nothing and cost approximately 30% of wall clock**. Sherlock Lead emitted `no_change_needed` on 186/190 folds. Stage 2 research actions were 100% dormant. Family ordering had 0% measured impact. Stage 3 fired 0 times. Stage 4 was disabled. So thirteen specialist roles, 15–16 calls per fold, ~5.2 minutes of deliberation per fold and 5.32M tokens bought you four `continue_local` decisions across the entire suite.

That is not a tuning problem. It is a structural one: the agents are positioned where they cannot add value (inside deterministic fold loops, choosing between model families that Optuna is going to evaluate exhaustively anyway) and are excluded from the one place they could (Stage 4 code synthesis, which was disabled).

### 1.3 The thing nobody has told you yet

Your benchmark comparison is worse than it looks, for a reason that has nothing to do with your code.

The AutoGluon column in your Table 7 is a published AMLB contextual reference. Those numbers correspond to AutoGluon of the 2023 AMLB era — multi-layer stacking over GBDTs and a tabular MLP. AutoGluon has moved twice since then:

- **1.0 (late 2023/2024):** dynamic stacking to defeat stacked overfitting, plus zeroshot-HPO learned portfolios mined from TabRepo replacing live hyperparameter search.
- **1.4 → 1.6 (2025–2026):** five-plus new model families (RealMLP, TabM, TabPFNv2, TabICL, Mitra), an `extreme` preset built from a TabArena-derived portfolio, and by 1.6 an `extreme_quality` preset of roughly seven configurations dominated by tabular foundation models (Nori, TabICLv2, TabDPT-Turbo), with a `noncommercial` variant adding TabPFN-3.

AutoGluon's own reported figure is that the 1.5 extreme preset wins roughly 70% of head-to-heads against 1.4 extreme on the 51 TabArena datasets, and that extreme at a 5-minute budget can beat the older `best_quality` preset given 4 hours. So the gap between Vixana and *current* AutoGluon on small tabular data is materially larger than your 1 win / 8 losses / 10 below-MDE table suggests.

**Implication for strategy.** "Beat AutoGluon on raw accuracy across a general tabular suite" is, in September 2026, a fight against an ensemble of pretrained tabular foundation models backed by a portfolio mined from ~25 million model evaluations. A solo research project will not win that fight by redesigning its agent councils. You need a different axis of victory. Section 5.0 defines one.

### 1.4 The strategic recommendation

Stop framing Vixana as "agentic AutoML that beats AutoGluon." Frame it as:

> **An execution-audited AutoML system whose deterministic core is competitive, and whose LLM layer buys measurable, attributable accuracy specifically on datasets with semantically meaningful schemas — with every one of those claims backed by an execution receipt.**

That gives you three winnable claims instead of one unwinnable one:

1. **Audit claim (already won):** you can prove agent liveness, reachability, and selection stability. No competitor can.
2. **Attribution claim (new, winnable):** an ablation — same deterministic core, agents on vs. off, paired, same seeds, same folds — that isolates the LLM contribution as a measured delta with a confidence interval. This is a *causal* claim about agentic AutoML that the field does not currently have, and it is publishable whether the delta is positive or zero.
3. **Parity claim (winnable with the v6 core):** match or beat AutoGluon's *AMLB-reference-era* numbers on the deterministic path alone, on a paired local rerun, and be honest that current AutoGluon presets are stronger.

Note what claim 2 does: it turns your biggest weakness (the agents did nothing) into the experimental design. You are the only person with the instrumentation to measure it properly.

### 1.5 On the plan you were given

The previous plan (kill per-fold deliberation, collapse 13 roles to 2, asynchronous fast/deep path, critic-in-the-loop sandboxing, wire up `select_one_se`, multi-layer stacking) is **directionally correct and I have kept about 70% of it**. Where it is wrong or incomplete:

- **It misses calibration entirely.** This is the single largest source of your losses (Section 3.2). Four of your eight resolved losses are log-loss tasks where the gap is 2–4× and the fix is probability calibration, not feature engineering.
- **It treats Optuna-per-fold as fine.** It is not fine. It is your main compute sink and a variance amplifier. Modern systems replaced live HPO with a fixed mined portfolio; you should too.
- **It proposes L2 stacking without a stacked-overfitting guard.** You already have partial evidence of baseline optimism under shared folds (your Contract C pilot). Turning up stacking without a leak probe will make your variance worse, not better.
- **It says "start fitting TabPFN immediately" without noting the license and hardware reality.** On a GTX 1650 with 4 GB VRAM, most tabular foundation models are out of reach. Your model zoo must be hardware-honest.
- **It doesn't fix the benchmark.** Ten of nineteen comparisons were below MDE. If you change the architecture but keep the same 19-task / 10-fold protocol, you will still be unable to resolve a 0.01 effect on nine of ten datasets, and your new results will be just as unresolvable as your old ones.
- **It leaves the `no_change_needed` incentive structure intact.** Collapsing 8 agents into 2 does not, by itself, make them propose anything. You need an acceptance gate that rewards proposals and a design where "propose nothing" is a measured outcome, not a free default.

---

## 2. Competitive landscape: how these systems are actually built (as of Q3 2026)

### 2.1 AutoGluon — the system you are measured against

Understand this properly, because almost every design decision in v6 is a response to it.

**Core thesis.** AutoGluon does not search for the best model. It trains a predetermined, diverse set of models and combines them. The original paper's argument is that ensembling many models is a better use of a fixed time budget than searching for a single best one. It deliberately spends *no* time on CASH-style joint algorithm/hyperparameter search by default.

**Layer structure.** Three layers. Layer 1: model families trained directly on the data. Layer 2: the same model types retrained as stackers, taking both the original features *and* the layer-1 out-of-fold predictions. Layer 3: a weighted ensemble over layer-2 outputs using Caruana-style ensemble selection — the same greedy-with-replacement procedure Auto-sklearn introduced to AutoML.

**Three refinements that matter to you:**

1. **Every stacker sees the original features, not just the base predictions.** Classical stacking theory says use a *simpler* model at the meta level. AutoGluon does the opposite — full-strength models, with feature passthrough. This is why their L2 works where naive stacking doesn't.
2. **k-fold bagging with repeated bagging.** All out-of-fold predictions used for stacking come from bagged models; the number of folds and stack levels are set heuristically from row count rather than tuned.
3. **Time-budget awareness is first-class.** Iterative learners are stopped early or skipped entirely to respect the deadline. The budget is a constraint the whole system is designed around, not a wrapper.

**Dynamic stacking (v1.0+).** This is the piece you most need to copy. Multi-layer stacking on OOF predictions can produce *stacked overfitting* — the L2 validation score looks great and the holdout score collapses. AutoGluon's mitigation is brutally simple and effective: before the real fit, it fits a copy of itself on a subset of the data (a "sub-fit"), evaluates on a held-out slice, and if stacked overfitting is detected, **it disables stacking for the real fit**. It spends ~25% of the time budget on this detection by default. The holdout gives an empirical ground truth rather than a heuristic.

**Portfolios replaced HPO (v1.0+).** The `zeroshot` hyperparameter set is a portfolio of ~100 configurations learned offline by ensemble simulation over ~200 datasets (TabRepo). v1.6 ships `zeroshot_2025_tabfm` (22 configs, TabArena-derived) and `commercial_2026_08_05` (7 configs, foundation-model-led). **The search is done offline, once, by the framework authors. At fit time there is no search — there is a list.** This is the single biggest architectural difference between AutoGluon and Vixana.

**Foundation models (v1.4+).** `extreme`/`extreme_quality` presets lean on in-context tabular learners that predict without gradient steps. They apply below ~30k samples (1.6 raised this toward ~100k) and require a GPU, ideally 32+ GB VRAM. Above that threshold AutoGluon falls back to the older portfolio.

**Weaknesses you can legitimately exploit:**
- No semantic understanding of columns. It never reads a column name and reasons about what it means.
- No automated feature synthesis beyond generic preprocessing.
- No execution provenance or audit trail.
- The extreme presets need serious GPU; on CPU-only or small-GPU deployments AutoGluon's frontier advantage largely evaporates.
- Foundation-model applicability is dataset-size-gated.

### 2.2 Auto-sklearn 2.0

Radically different from 1.0 despite the name. Key moves: restrict the search space to iterative learners and drop most preprocessing; use **successive halving** for budget allocation instead of giving every configuration the full budget; replace dataset-similarity meta-learning (kNN over meta-features) with a **data-agnostic greedy portfolio** built to maximise average performance across training tasks; add a policy-selection layer that picks the validation strategy automatically. Final ensemble via Caruana selection. Reported gains: up to ~4.5× relative error reduction versus 1.0, and better results in 10 minutes than 1.0 achieved in an hour. Classification only.

**Lesson for Vixana:** greedy portfolio construction is cheap to implement and gives you most of the benefit of meta-learning without needing meta-features. Successive halving is the correct answer to "I have 190 folds and a wall-clock deadline," and it is strictly better than what your `remaining_time / remaining_folds - 60s` policy does today.

### 2.3 LightAutoML and FLAML

**LightAutoML:** deliberately narrow — linear models plus CatBoost/LightGBM, expert rules to pre-select plausible hyperparameters, designed for fast inference and interpretability in financial services. It is competitive on your table despite being the simplest system there. That should tell you something about how much of tabular AutoML performance is "good preprocessing plus a couple of well-configured GBDTs."

**FLAML:** cost-frugal optimisation (CFO/BlendSearch) over boosting frameworks, explicitly optimising for accuracy-per-unit-cost rather than accuracy alone.

**Lesson:** your model zoo does not need to be large. It needs to be *well-configured and diverse*. LightAutoML beats you on several tasks with three model families.

### 2.4 Agentic AutoML systems

**MLZero / AutoGluon-Assistant (NeurIPS 2025).** Four modules: **Perception** (file grouping agent, task perception agent, ML library selection agent), **Semantic Memory** (condensed library documentation, summarised and retrieved — explicitly to fight hallucinated and outdated API calls), **Episodic Memory** (chronological execution records and an error analyser, used for targeted debugging), **Iterative Coding** (coder, executor, error analyser in a retry loop). Reported 92% success rate on their multimodal benchmark and six gold medals on MLE-Bench Lite; still ~45% success with an 8B model.

Note carefully: **MLZero's agents write code that calls AutoGluon.** The agents never touch model selection or the fold loop. The deterministic AutoML core is untouched and the LLM operates strictly above it. This is the same conclusion your own telemetry forces.

**AIDE, DS-Agent, AutoKaggle:** tree-search or case-based-reasoning over solution scripts, evaluated on MLE-bench-style Kaggle tasks. All operate at the script level, not inside a training loop.

**The pattern across every serious agentic system in 2026: agents write and repair code; agents do not participate in optimisation.** Your Stage 1/Stage 2 councils violate this, and your own data (97.9% passivity, 0% ordering impact) confirms why the rest of the field settled there.

### 2.5 LLM-driven feature engineering — where your remaining edge lives

This is the literature that matters most for Vixana v6, because it is the one place LLMs demonstrably beat gradient descent on tabular data.

**CAAFE (NeurIPS 2023).** Iteratively prompts an LLM with the dataset description to generate Python that adds semantically meaningful features, with cross-validation feedback deciding whether to keep each one, plus a natural-language explanation per feature. Improved 11 of 14 datasets, mean ROC-AUC 0.798 → 0.822 — an improvement the authors compare to swapping logistic regression for a random forest. Critically for you: **~7.4% of generated features were faulty at generation time and the loop recovered from them.** Faulty generations are normal and expected; the pipeline must be built to absorb them. Your 3/8 syntax failure rate is not an outlier, it is the baseline rate — you just had no recovery loop.

**OCTree (2024).** Feeds structured feedback back to the LLM via decision-tree reasoning over past attempts, and works even when column names are obfuscated. Reported relative error reductions in the 15–17% range on specific datasets, and outperforms CAAFE in head-to-head.

**LLM-FE (2025, updated 2026).** Treats feature engineering as **program search**: FunSearch-style evolutionary optimisation where the LLM proposes feature-transformation programs, a memory buffer of **islands** maintains diverse high-scoring programs, and k-shot examples are sampled from a Boltzmann-weighted island to build the refinement prompt. Programs that exceed time limits are disqualified and scored `None`. Consistently beats CAAFE, OCTree, and OpenFE across classification and regression. Island counts of 1/3/5 perform comparably — you do not need many.

**LATTEArena (2026).** A cost-aware benchmark that deconstructs 15 LLM-FE methods into a six-dimensional taxonomy and evaluates 24 configurations. Two findings you should design around: **Tree-of-Thought with MCTS gave the best cost-effectiveness**, and **output format matters by task type** — RPN-style expression output dominated on classification, raw code on regression. It also measures token efficiency and execution robustness as first-class axes, which is very close to your own thesis.

**Robustness caveat (arXiv 2509.25207, 2606.xxxxx):** LLM-generated features are inconsistent across contexts and can inject noise that *degrades* the classifier. Semantic cues in column names can produce spurious or discriminatory features. Acceptance gating is mandatory, not optional.

### 2.6 Gap table

| Capability | AutoGluon 1.6 | Auto-sklearn 2 | LightAutoML | MLZero | Vixana v5 | Vixana v6 target |
|---|---|---|---|---|---|---|
| Config source | Mined portfolio (7–100 cfgs) | Greedy portfolio | Expert rules | Delegates to AGL | Live Optuna TPE per fold | **Mined portfolio + optional SH refinement** |
| Ensembling | 3-layer stack + Caruana | Caruana | Blend | Delegates | Greedy OOF, partial L2 | **Bagged OOF + Caruana + guarded L2** |
| Stacked-overfit guard | DyStack sub-fit | n/a | n/a | n/a | **none** | **Noise-target leak probe + holdout sub-fit** |
| Selection rule | Val score + ensemble weights | Val score | Val score | n/a | **naive argmax (7 sites)** | **1-SE dispersion-aware** |
| Calibration | Post-hoc calibration | — | — | — | **none** | **Temperature / isotonic, OOF-fitted** |
| Foundation models | Nori, TabICLv2, TabDPT, TabPFN-3 | — | — | via AGL | TabPFN (partial) | **TabPFN where VRAM allows, honest fallback** |
| Semantic column reasoning | No | No | No | Partial (perception) | Nominal, 97.9% passive | **Yes — one-shot, Stage 0** |
| LLM feature synthesis | No | No | No | Indirect | Stage 4, disabled | **Yes — evolutionary, async, gated** |
| Execution provenance | No | No | No | No | **Yes (unique)** | **Yes, hardened** |
| Leakage custody | Partial | Partial | Partial | No | **Yes (unique)** | **Yes, hardened** |
| Detection-floor accounting | No | No | No | No | **Yes (unique)** | **Yes, enforced pre-registration** |

---

## 3. Diagnostic re-read of your own benchmark

Before changing any architecture, look at what your numbers already tell you. I recomputed the ratio to AutoGluon and the coefficient of variation (fold std ÷ mean) for every resolved loss and near-loss in Table 7.

| Task | Metric | Vixana | AutoGluon | Ratio | **std/mean** | Diagnosis |
|---|---|---|---|---|---|---|
| segment | LogLoss ↓ | 0.2028 | 0.0560 | 3.62× | **67.7%** | Variance / calibration |
| house_prices_nominal | RMSE ↓ | 34826.6 | 26000 | 1.34× | **40.2%** | Variance / categorical handling |
| car | LogLoss ↓ | 0.0564 | 0.0000 | ∞ | **34.0%** | Model-selection error |
| vehicle | LogLoss ↓ | 0.4972 | 0.3420 | 1.45× | **31.6%** | Variance / calibration |
| steel-plates-fault | LogLoss ↓ | 0.6733 | 0.4630 | 1.45× | **29.2%** | Variance / calibration |
| boston | RMSE ↓ | 3.4388 | 2.7000 | 1.27× | **20.4%** | Variance (small n) |
| dna | LogLoss ↓ | 0.1435 | 0.1160 | 1.24× | **18.7%** | Variance |
| wine_quality | RMSE ↓ | 0.6718 | 0.5700 | 1.18× | **4.3%** | **Genuine capability gap** |
| bank-marketing | ROC-AUC ↑ | 0.8990 | 0.9400 | −0.041 | **2.2%** | **Genuine capability gap** |

### 3.1 Your losses split cleanly into two classes

**Class A — variance-driven (7 of 9).** High coefficient of variation, consistent with a small number of catastrophic folds dragging the mean. You already report the corroborating evidence: on `segment` your fold std is 0.1373 against AutoGluon's 0.0270 — **5.1× wider**; on `vehicle`, 0.1573 against 0.0610 — **2.6× wider**. Log loss is unbounded above, so one fold emitting a confident wrong probability can move a 10-fold mean by more than the entire gap to AutoGluon.

**Class B — genuine capability (2 of 9).** `wine_quality` and `bank-marketing` have *low* variance and a consistent gap. Those are real model-quality deficits. `bank-marketing` is your largest dataset (45,211 rows) and 11.7% positive — it is exactly where a 30% agent wall-clock tax starves the search, and exactly where AutoGluon's bagging and stacking pay off most.

This split changes the whole remediation priority. **Seven of your nine resolved losses are plausibly recoverable without touching model families at all** — by fixing calibration, selection, and fold-level stability. That is a much cheaper path to a respectable benchmark than adding foundation models.

### 3.2 The calibration hypothesis (highest-value single fix)

Four of your five worst tasks are multiclass log loss. Log loss punishes overconfidence quadratically-ish in the tail and infinitely at p=0. Three observations:

- `cmc` is the one multiclass task where you beat AutoGluon (0.9095 vs 0.9370) — and it is the one with a *high* irreducible error floor (log loss ≈ 0.9), where nobody can be confident and calibration barely matters.
- `segment` is the one with the *lowest* error floor (AutoGluon 0.056), where being well-calibrated is nearly the whole game — and it is your worst relative result at 3.62×.
- Your CV scales with how confident a good model should be.

That pattern is the signature of **missing probability calibration and missing probability clipping**, not of weak base learners. Diagnostic to run before writing any code (WP-1.4 below): dump per-fold log loss for `segment`, `vehicle`, and `steel-plates-fault` and check whether the mean is dominated by 1–3 outlier folds, and whether any fold contains predicted probabilities below ~1e-6 for the true class.

### 3.3 The `car` anomaly is a selection bug, not a modelling bug

You report that **TabPFN won finalist selection on 10/10 folds for `car`**, and `car` is your only task where AutoGluon achieves essentially zero log loss.

`car` (Car Evaluation) is a dataset generated from a **deterministic hierarchical decision rule** over six ordinal attributes. A sufficiently deep tree recovers the rule exactly — hence AutoGluon's 0.0000. An in-context transformer prior is close to the worst possible inductive bias for an exact symbolic rule. Your validation-argmax selector picked it anyway, ten times out of ten, because on a 1,728-row dataset a noisy validation split will happily rank TabPFN top.

This is a clean, citable, single-task demonstration of the winner's-curse mechanism you describe theoretically in Section 7.6 of the paper. **Write it up.** It is worth more as a documented failure case than as a fixed number.

### 3.4 What this means for the architecture

Ranked by expected benchmark improvement per unit of engineering effort:

1. **Probability calibration + clipping** (fixes up to 4 log-loss tasks) — days of work.
2. **Dispersion-aware 1-SE selection wired to all 7 argmax sites** (fixes variance and the `car` class of error) — days of work, code already exists and is unit-tested.
3. **Repeated bagged k-fold OOF + Caruana ensemble selection with replacement** (reduces fold variance directly) — ~1 week.
4. **Delete the per-fold agent tax, reclaim 30% wall clock** (fixes `bank-marketing` class) — ~1 week.
5. **Replace per-fold Optuna with a mined portfolio + successive halving** (large compute reclaim) — ~2 weeks.
6. **Guarded L2 stacking with a noise-target leak probe** — ~1 week.
7. **Async LLM feature synthesis** (the actual research contribution) — ~3 weeks.
8. Foundation models — hardware-gated, lowest priority given a 4 GB GTX 1650.

Note that items 1–6 are all deterministic-core work and contain no LLM at all. **Fix the core first.** An agent layer bolted to an unstable core produces unattributable results, which is precisely the thesis of your own paper.

---

## 4. Defect register

Severity: **S1** = invalidates results or silently corrupts measurement · **S2** = materially degrades accuracy or cost · **S3** = correctness/maintainability debt · **S4** = manuscript-level.

Status: `OPEN` · `FIXED-UNVERIFIED` (fixed but no regression test) · `FIXED-VERIFIED`.

### 4.1 Agent liveness and serving (Class: silent degradation)

| ID | Sev | Defect | Evidence | Root cause | Required fix |
|---|---|---|---|---|---|
| **V-001** | S1 | Reasoning tokens exhaust the output budget before JSON opens | Arm A 3/12 parses; observed reasoning demand 921–1,986 tokens vs 1,024 cap; `done_reason=length` | Single `num_predict` budget shared by reasoning and answer | Separate reasoning and answer budgets; enforce `answer_reserve ≥ 3072`; prefer grammar-constrained / JSON-schema-constrained decoding so the model *cannot* emit non-JSON; hard-fail (not fall back) if `done_reason=length` |
| **V-002** | S1 | `think=False` retry branch is unreachable dead code | `_is_json_text()` failure takes `continue` to next configured model, skipping the retry ladder | Control-flow bug in `ollama_brain.py` request handler | Restructure to an explicit retry ladder: `(model, think, budget)` tuples iterated in order; each attempt logged individually with its own outcome |
| **V-003** | S1 | Circuit breaker amplifies one truncation into a 120s blackout | Run A: 8 parse failures → 33 additional suppressed calls (60% of all invocations) | Breaker treats parse failure as a transport failure and trips globally | Error-class-aware breaker. **Parse/schema failures must never open the breaker** — only connection/timeout/5xx do. Add half-open probing, per-(model,endpoint) scoping, exponential backoff with jitter, and a hard cap on consecutive suppressions before the run aborts loudly |
| **V-004** | S1 | Schema-valid fallback is indistinguishable from a genuine response | `schema-valid ⇏ agent-executed`; 73.0% pooled fallback rate undetected in-band | Fallback payloads conform to the same contract as real ones | Mandatory `provenance` discriminator on every agent envelope (`MODEL` / `FALLBACK` / `CACHE` / `REPLAY`) plus `model_id`, `prompt_sha256`, `response_sha256`, `token_usage`, `done_reason`, `latency_ms`. **Any consumer that can affect a score must reject `provenance != MODEL`.** See WP-1 |
| **V-025** | S2 | 18.6% operational fallback rate persists in the *post-repair* benchmark | 494 circuit suppressions + 82 parse failures of 3,101 invocations | V-003 not yet fixed at benchmark time | Target < 2% after V-001..V-003. Add a run-level abort if fallback rate exceeds a pre-registered threshold |

### 4.2 Stage 4 code synthesis (Class: downstream execution)

| ID | Sev | Defect | Evidence | Root cause | Required fix |
|---|---|---|---|---|---|
| **V-005** | S2 | 3/8 generations syntactically invalid | Unterminated strings, unclosed parens, unmatched brackets | No pre-execution validation, no repair loop | Pre-flight `ast.parse()` + `compile()`; on failure feed the exception text back for up to 2 repairs. CAAFE's measured ~7.4% faulty-generation rate says this loop is mandatory infrastructure, not a nicety |
| **V-006** | S2 | 2/8 rejected for `numpy.finfo(...).eps` | AST attribute allowlist lacks `.eps` | Allowlist designed as a blocklist-by-omission with no feedback channel | Curated numeric-safety surface (see WP-5.3). Every allowlist rejection must be logged with the exact offending node so the allowlist evolves from data rather than guesswork |
| **V-007** | S2 | 3/8 `KeyError: 'drafted'` (lowercase vs `Drafted`) | Sandbox runtime failures | Model invents column names; prompt does not bind the real schema | Never expose raw `df[...]`. Provide a frozen, case-insensitive `ColumnRef` namespace injected into the sandbox; validate every referenced symbol against the schema *before* execution; include the exact column list with dtypes in the prompt |
| **V-032** | S2 | Promotion rate 0/8 with no intermediate telemetry | Only terminal outcome recorded | No per-stage funnel | Instrument the funnel: `generated → parsed → lint_pass → allowlist_pass → executed → finite → non_constant → non_leaking → scored → accepted`. Report counts at every arrow |

### 4.3 Selection, calibration and variance (Class: statistical)

| ID | Sev | Defect | Evidence | Root cause | Required fix |
|---|---|---|---|---|---|
| **V-009** | S1 | Naive `argmax` selection at 7 production sites | `v5_pipeline.py`, `stage2_model_council.py`; `one_se_selection.py` unit-tested with zero callers | Deliberate, disclosed debt | Wire `select_one_se` to all 7 sites behind a single `SelectionPolicy` facade. Forbid direct `argmax` on validation scores via a lint rule |
| **V-020** | S1 | Run-to-run variance elevated on 6/8 sampled tasks, up to 6.24× RF | Table 9 | Winner's curse from V-009 + no bagging + no calibration | 1-SE selection + repeated bagged OOF + calibration; re-measure the same 8 tasks as the acceptance test |
| **V-029** | S1 | **No probability calibration anywhere in the pipeline** | Inferred: 4 of 5 worst results are log-loss tasks with CV 29–68% | Not implemented | OOF-fitted temperature scaling (multiclass) / isotonic or Platt (binary), plus probability clipping to `[eps, 1-eps]` with `eps = 1e-6`. Fit on OOF predictions only, never on holdout. See WP-4 |
| **V-030** | S2 | Model-selection error on deterministic-rule datasets | TabPFN selected 10/10 on `car`, log loss 0.0564 vs AutoGluon 0.0000 | Validation argmax on a small noisy split | Fixed by V-009; additionally add a "deterministic-rule detector" heuristic (very high train accuracy achievable by a deep single tree → prefer tree family) |
| **V-031** | S2 | No post-hoc ensemble selection with replacement | Greedy OOF ensembling only, single-pass | Caruana-style selection never implemented | Implement ensemble selection with replacement over the OOF matrix, with bagged initialisation |

### 4.4 Leakage and transformation correctness

| ID | Sev | Defect | Evidence | Root cause | Required fix |
|---|---|---|---|---|---|
| **V-013** | S1 | `GroupStatTransformer` silently recomputes group statistics over the transformed frame when fitted state is absent | Caught by the Pass A/Pass B metamorphic locality test | Defensive fallback instead of fail-closed | **Fail closed.** Missing fitted state must raise. Keep the metamorphic test as a permanent CI gate and extend it to every Pass B operator |
| **V-014** | S2 | `log1p` unary-transform replay zero-padded holdout features | `data_transforms.py:1137`, Contract E | Replay path diverged from fit path | `FIXED-UNVERIFIED` → add a property test asserting fit-path and replay-path outputs are bit-identical for every unary operator |
| **V-015** | S3 | `avoid_families` blacklist applied unconditionally | Contract A, commit `f5cedb1…` | — | `FIXED-UNVERIFIED` → add regression test |
| **V-033** | S1 | **No stacked-overfitting guard on the Layer-2 path** | L2 won 8/19 tasks; Contract C pilot showed pure-noise targets reaching 0.53–0.54 AUC baseline optimism | L2 meta-features can leak fold information | Implement a noise-target leak probe *and* a DyStack-style holdout sub-fit. If the probe shows above-chance signal on shuffled targets, **disable L2 for that dataset**. See WP-6 |
| **V-023** | S3 | In-process key material is theoretically forgeable | Governance and execution share a Python process | Architectural | Document as a stated limitation (you already do). Optionally move signing to a subprocess with a restricted key handle. Do not claim it is fixed |

### 4.5 Architectural drift and dead capability

| ID | Sev | Defect | Evidence | Required fix |
|---|---|---|---|---|
| **V-008** | S2 | 21/92 root modules unreachable from production (22.8%) | Repository census | **CI reachability gate.** Build a static call graph from the production entrypoint; any module under `backend/brain/v5/` not reachable must be listed in an explicit `ALLOWED_DORMANT` file with a justification and an owner, or the build fails |
| **V-010** | S2 | `feature_operator_vocabulary.py`: 10 AST transform kinds (incl. `RATIO`, `GROUP_Z_SCORE`) with zero consumers | Census | Wire into the v6 transform engine as the **operator grammar** the LLM must emit against (see WP-5.2) |
| **V-011** | S3 | `selection_policy.py` (π_op) has zero callers | Census | Fold into the `SelectionPolicy` facade or delete |
| **V-012** | S3 | `benchmark_manifest.py` documents consumption by `select_finalist()`, which is never called | Census | Either call it or correct the comment. Comments that describe unreachable behaviour are a documented drift vector |
| **V-016** | S2 | Stage 3 neural gate `\|Δval\| < 0.001` fired 0/190 | Table/telemetry | Either make the gate reachable (use a percentile of observed Δval, e.g. plateau = Δ below the 10th percentile of this run's own improvements) or delete Stage 3 and say so |
| **V-017** | S2 | Stage 1 emitted `no_change_needed` on 186/190 folds (97.9%) | Telemetry | Structural — resolved by removing per-fold deliberation (WP-2) |
| **V-018** | S2 | Stage 2 `request_research` 100% mocked; family ordering 0% impact | Telemetry | Structural — Stage 2 deleted in v6 |
| **V-019** | S2 | Agent tax: ~15–16 calls/fold, ~5.2 min/fold, 20–47% wall clock (mean ~30%), 5.32M tokens | Telemetry | v6 target: ≤ 3 LLM calls **per dataset** on the critical path, 0 on the fold path, ≤ 5% wall-clock overhead |

### 4.6 Experimental design

| ID | Sev | Defect | Evidence | Required fix |
|---|---|---|---|---|
| **V-021** | S1 | Benchmark cannot resolve the effect it is testing | 9/10 datasets cannot resolve a 0.010 balanced-accuracy effect; 10/19 comparisons below MDE (the modal outcome) | Pre-register MDE per task; either increase repetitions (R repeats of K-fold), increase task count, or **switch to an effect size the design can actually resolve**. Report design power *before* running, not after |
| **V-022** | S1 | Baselines are published references, not paired local reruns | Stated in §14.5; only `credit-g` has a matched local pilot | Run at least one competitor locally under matched budget/hardware/folds on **every** task you intend to claim against. See WP-9. A 570-hour estimate for all four systems × 19 tasks is real, but AutoGluon alone at a 1-hour budget over 19 tasks × 10 folds is tractable if you cap it |
| **V-034** | S2 | Selection instability sampled on only 8 of 19 tasks | Table 9 | Measure run-to-run variance on all 19, with ≥3 seeds |
| **V-024** | S3 | Withdrawn-pilot defect classes have no permanent guards | §10: task identity, argmax, crash-as-zero, swallowed confirmation exceptions, accuracy-on-imbalanced, objective mismatch | Convert all six into permanent CI assertions (WP-8). A withdrawn pilot that can recur is not remediated |

### 4.7 Manuscript defects (fix before resubmission)

| ID | Sev | Defect |
|---|---|---|
| **V-040** | S4 | **Every cross-reference renders as `??`** (Section ??, Table ??, Figure ??) — the document was compiled without resolving `\ref`. Run LaTeX to convergence (`pdflatex → bibtex → pdflatex ×2`) |
| **V-041** | S4 | **Every citation renders as `[?]`** — the `.bbl` was not generated or the bibliography style is not loaded, despite a complete reference list existing at the end |
| **V-042** | S4 | Equation (3), the six-phase FSM, is truncated mid-token: `… → CONFIRM…` renders as `→ C`. Box or shrink the equation |
| **V-043** | S4 | §8: "82 were parse/timeout failures (2.6" — unterminated percentage and missing sentence close |
| **V-044** | S4 | §3.2: "the finding concerns about the interaction of…" — grammatical error |
| **V-045** | S4 | Equation (7): `remaining dataset time / (remaining folds) − 60s` is typeset without the fraction bar resolving cleanly; verify it renders as intended |
| **V-046** | S4 | The abstract states 190 folds and 19 tasks; §7.4 uses 189 folds for the Stage-2 denominator without explaining the missing fold. State the reason explicitly |

---

## 5. Target architecture — Vixana v6

### 5.0 Design principles

**P1. Authority separation (unchanged).** Agents propose; deterministic services commit. This principle is correct and is the heart of the system. Keep it verbatim.

**P2. Agents never occupy the critical path.** No LLM call may block a fold, a fit, or a metric computation. If the agent layer is removed entirely, the system must still produce a complete, scored, confirmed result with no change to the control flow. This is the structural fix for V-017/V-018/V-019 and makes the ablation in §1.4 trivially executable.

**P3. Provenance is a type, not a log line.** Every artifact that can influence a score carries a provenance discriminator. Deterministic consumers reject non-`MODEL` provenance. This turns your *finding* (schema-valid ⇏ agent-executed) into an *invariant*.

**P4. Search is offline; fit time is lookup time.** Move configuration search out of the run and into a mined portfolio, following Auto-sklearn 2.0's greedy portfolio and AutoGluon's zeroshot portfolio. Per-fold Optuna is a compute sink and a variance source.

**P5. Nothing is selected on a point estimate.** All selection is dispersion-aware. `argmax` over validation scores is banned by lint.

**P6. Every capability has a caller.** Reachability from the production entrypoint is a CI gate, not an audit finding.

**P7. Fail closed.** A missing fitted state, an absent partition digest, a `done_reason=length`, or an unreachable branch raises. Defensive fallbacks are the mechanism by which your system lied to you for two runs; they are not a safety feature.

**P8. The benchmark must be able to detect the effect before the run starts.** MDE is computed and pre-registered at intake. A task whose MDE exceeds the effect you care about is either given more repetitions or excluded with a stated reason.

### 5.1 Plane and stage layout

```
┌──────────────────────────────────────────────────────────────────────────┐
│ GOVERNANCE & CUSTODY PLANE            (unchanged, hardened)              │
│ SHA-256 partition commitments · Ed25519 receipts · six-phase FSM         │
│ one-shot terminal ledger · pre-registered confirmation + MDE             │
└──────────────────────────────────────────────────────────────────────────┘
┌──────────────────────────────────────────────────────────────────────────┐
│ TELEMETRY & LIVENESS PLANE                            ★ NEW              │
│ ProvenanceEnvelope · LivenessLedger · funnel counters · breaker state    │
│ every agent artifact tagged MODEL|FALLBACK|CACHE|REPLAY                  │
└──────────────────────────────────────────────────────────────────────────┘

                     STAGE 0 · INTAKE  (deterministic, ~seconds)
        target validation · dtype downcast · distribution profile
        3-way cryptographic split + SHA-256 seal · MDE precomputation
                                   │
                                   ▼
                     STAGE 0.5 · SEMANTIC EXTRACTION       ★ NEW
        EXACTLY ONE LLM call per dataset. Input: column names, dtypes,
        cardinalities, 5 sampled rows, task type. Output: typed
        SemanticSchema (domain, units, entity roles, plausible relations).
        Provenance-tagged. On FALLBACK → empty schema, deep path skipped,
        run continues unaffected.
                                   │
         ┌─────────────────────────┴──────────────────────────┐
         ▼                                                    ▼
  FAST PATH (deterministic, owns the deadline)      DEEP PATH (async, best-effort)
  ────────────────────────────────────────         ──────────────────────────────
  S1 Portfolio fit                                 S3 Feature Island Search
     · mined config portfolio (no live HPO)           · LLM proposes transform
     · repeated bagged k-fold → OOF matrix              PROGRAMS over the frozen
     · successive halving on the portfolio              operator grammar
     · deadline-aware early stop                     · island memory buffer,
                                                       Boltzmann k-shot sampling
  S2 Ensembling                                      · AST lint → allowlist →
     · Caruana selection with replacement               sandbox → repair ×2
     · L2 stacking ONLY if leak probe passes         · acceptance gate:
     · feature passthrough into L2                     paired OOF gain > task MDE
                                                       AND leak probe clean
  S4 Calibration            ★ NEW                    · accepted features enter the
     · OOF-fitted temperature / isotonic               candidate pool for the NEXT
     · probability clipping eps=1e-6                   fast-path refit, if and only
                                                       if the deadline permits
  S5 Selection
     · 1-SE dispersion-aware, all 7 sites            ✂ hard-killed at deadline;
                                                       partial results discarded
         └─────────────────────────┬──────────────────────────┘
                                   ▼
              STAGE 6 · AUDIT, CEILING & CONFIRM  (agent-free)
   metamorphic leakage · Pass A/B locality · noise ceiling · 1-SE dispersion
   MDE check vs pre-registration · one-shot terminal evaluation
```

**What was deleted:** Stage 1 Data Council (8 specialists), Stage 2 Model Council (5 specialists), Stage 3 Advanced Neural Lab, the per-fold GodSupervisor deliberation cycle, live Optuna TPE as the primary search.

**What was added:** Telemetry & Liveness plane, Stage 0.5 semantic extraction, portfolio registry, Caruana ensemble selection, calibration stage, leak probe, island-based feature search, reachability gate.

**Agent budget:** 1 call per dataset on the critical path (Stage 0.5), plus N asynchronous calls off the critical path (Stage 3). Compare to v5's ~15–16 calls **per fold**.

### 5.2 Module map

```
backend/brain/v6/
├── governance/
│   ├── custody.py              # partition commitments, FSM  (port from v5)
│   ├── receipts.py             # Ed25519 signing            (port from v5)
│   └── preregistration.py      # ★ MDE + confirmation boundary, frozen at S0
├── telemetry/
│   ├── envelope.py             # ★ ProvenanceEnvelope (the core new type)
│   ├── liveness.py             # ★ LivenessLedger, funnel counters
│   └── reachability.py         # ★ static call-graph gate (CI)
├── serving/
│   ├── llm_client.py           # ★ rewrite of ollama_brain.py
│   ├── retry_ladder.py         # ★ explicit (model, think, budget) ladder
│   └── breaker.py              # ★ error-class-aware circuit breaker
├── core/                       # FAST PATH — no LLM imports permitted
│   ├── portfolio.py            # ★ PortfolioRegistry: mined configs
│   ├── halving.py              # ★ successive halving over the portfolio
│   ├── bagging.py              # ★ repeated bagged k-fold, OOF matrix
│   ├── ensemble_selection.py   # ★ Caruana greedy with replacement
│   ├── stacking.py             # ★ L2 with feature passthrough
│   ├── leak_probe.py           # ★ noise-target + holdout sub-fit guard
│   ├── calibration.py          # ★ temperature / isotonic, OOF-fitted
│   └── selection_policy.py     # ★ SelectionPolicy facade (1-SE), sole selector
├── transforms/
│   ├── pass_a.py               # row-local stateless   (port)
│   ├── pass_b.py               # fitted, fail-closed   (port + V-013 fix)
│   ├── operator_grammar.py     # ★ from feature_operator_vocabulary.py (V-010)
│   └── replay.py               # ★ bit-identical fit/replay property tests
├── deep/                       # DEEP PATH — the only place LLMs live
│   ├── semantic_architect.py   # ★ Stage 0.5, one call per dataset
│   ├── island_search.py        # ★ evolutionary memory buffer, k-shot sampling
│   ├── synthesizer.py          # ★ program generation against the grammar
│   ├── critic.py               # ★ AST lint + schema bind + repair loop
│   ├── sandbox.py              # ★ isolated execution, allowlist, timeouts
│   └── acceptance.py           # ★ paired-gain gate vs task MDE
└── audit/
    ├── metamorphic.py          # Pass A/B locality tests   (port, extend)
    ├── noise_ceiling.py        # (port)
    └── mde.py                  # Nadeau–Bengio corrected variance (port)
```

**Hard rule enforced by CI:** no module under `core/`, `transforms/`, or `audit/` may import anything under `deep/` or `serving/`. The dependency arrow points one way only. This is what makes P2 mechanically true rather than aspirational, and it makes the agents-on/agents-off ablation a one-line configuration change.

### 5.3 Core contracts

```python
# telemetry/envelope.py  — the type that encodes your paper's central finding

Provenance = Literal["MODEL", "FALLBACK", "CACHE", "REPLAY"]

@dataclass(frozen=True)
class ProvenanceEnvelope(Generic[T]):
    payload: T
    provenance: Provenance          # MANDATORY. No default.
    model_id: str | None            # e.g. "qwen3:4b-q4_K_M"
    prompt_sha256: str
    response_sha256: str | None
    prompt_tokens: int | None
    completion_tokens: int | None
    reasoning_tokens: int | None    # tracked separately — this is V-001
    done_reason: str | None         # "stop" | "length" | "timeout" | None
    latency_ms: int | None
    attempt_index: int              # position in the retry ladder
    breaker_state: str              # "closed" | "half_open" | "open"
    timestamp_utc: str

    def require_live(self) -> T:
        """Deterministic consumers on the scoring path call this, never .payload."""
        if self.provenance != "MODEL":
            raise NonLiveAgentOutput(
                f"scoring path received provenance={self.provenance}"
            )
        return self.payload
```

```python
# deep/synthesizer.py — what the LLM is allowed to emit

@dataclass(frozen=True)
class FeatureProgram:
    program_id: str
    island_id: int
    source: str                     # Python, restricted grammar
    referenced_columns: tuple[str, ...]   # validated against schema BEFORE exec
    operator_kinds: tuple[OperatorKind, ...]  # from operator_grammar.py
    rationale: str                  # natural language, never executed
    parent_ids: tuple[str, ...]     # evolutionary lineage

@dataclass(frozen=True)
class AcceptanceVerdict:
    program_id: str
    stage_reached: FunnelStage      # generated|parsed|lint|allowlist|exec|
                                    # finite|nonconstant|nonleaking|scored|accepted
    paired_gain: float | None       # OOF metric delta vs baseline
    paired_gain_se: float | None
    task_mde: float
    accepted: bool                  # accepted ⇔ paired_gain > task_mde AND clean
    rejection_reason: str | None
```

### 5.4 Budget policy

Replace the v5 policy (`remaining_dataset_time / remaining_folds − 60s`, `L_max = 3`) with an explicit split:

| Slice | Share of dataset budget | Owner | Behaviour on overrun |
|---|---|---|---|
| Intake + semantic extraction | ≤ 2% | S0 / S0.5 | Semantic call has a hard 30s timeout; on timeout → empty schema, deep path disabled |
| Leak probe / DyStack sub-fit | 15% | `core/leak_probe.py` | On overrun → L2 disabled (conservative) |
| Portfolio fit + bagging | 55% | `core/` | Successive halving prunes; never exceeds |
| Ensembling + calibration + selection | 8% | `core/` | Deterministic, bounded |
| Deep path | ≤ 20%, **asynchronous** | `deep/` | Hard-killed at deadline; partial work discarded; **never extends the deadline** |

The deep path runs concurrently with the fast path. Its budget is a cap on *its own* compute, not an addition to wall clock. If the deep path produces accepted features before the fast path's final refit window opens, they are injected. If not, nothing happens and nothing is delayed.

**Target overhead:** ≤ 5% wall clock attributable to the agent layer, versus the measured 20–47% (mean ~30%) in v5.

### 5.5 What the LLM is now responsible for, and only this

1. **Semantic schema extraction** (Stage 0.5) — read column names, dtypes, cardinalities and five sample rows; return typed inferences about domain, units, entity roles, and plausible relationships. One call. Per dataset.
2. **Feature program synthesis** (Stage 3) — propose executable transform programs over the frozen operator grammar, conditioned on the semantic schema and on k-shot examples sampled from the island memory buffer.
3. **Self-repair** — given a stack trace and the exact schema, fix its own program. Maximum two attempts.

That is the complete list. The LLM does not choose model families, does not order candidates, does not decide whether to transform, does not gate neural search, and does not participate in selection. Every one of those roles was measured at 0% impact or 97.9% passivity in your own telemetry.

---

# PART II — THE IMPLEMENTATION BRIEF

*Everything below this line is written to be handed to a coding agent.*

## 6.0 Instruction block for the coding agent

> You are implementing Vixana v6, a rewrite of an execution-audited tabular AutoML system. The existing system is at `backend/brain/v5/`. You will build `backend/brain/v6/` alongside it; **do not delete v5 until WP-12 passes**, because v5 is the control arm of a paired experiment.
>
> **Ground rules, in priority order:**
> 1. **Fail closed.** Never add a fallback that returns a schema-valid object in place of a failed computation. The prior version of this system lost two production runs to exactly that pattern. If something cannot be computed, raise. If a caller wants to tolerate the failure, it must handle the exception explicitly and record it in the liveness ledger.
> 2. **Provenance before functionality.** WP-1 must land before any code that calls a language model. Any function that can influence a reported metric must call `envelope.require_live()`, never `envelope.payload`.
> 3. **The dependency arrow points one way.** `core/`, `transforms/`, and `audit/` must never import from `deep/` or `serving/`. A CI test enforces this. If you find yourself wanting to cross that line, the design is wrong.
> 4. **One work package at a time.** Each WP below has acceptance criteria. Do not begin the next WP until the current one's tests pass and you have reported the acceptance evidence.
> 5. **No `argmax` over validation scores.** Anywhere. A lint rule enforces this after WP-5.
> 6. **Every new numeric behaviour needs a test that would fail on the old behaviour.** A test that passes both before and after your change proves nothing.
> 7. **Report honestly.** If a work package does not improve the metric it was supposed to improve, say so and stop. Do not adjust the measurement to fit the expectation. The entire point of this system is measuring what actually happened.
>
> Ask for clarification before implementing if a spec is ambiguous. Do not guess at numeric thresholds that are not stated.

---

## WP-0 · Baseline, harness, and reachability gate

**Objective.** Establish the measurement substrate before anything changes.

**Fixes:** V-008, V-012, and prerequisites for everything else.

**Tasks**

1. Create `backend/brain/v6/` with the module skeleton from §5.2 (empty modules with docstrings and `NotImplementedError`).
2. Build `telemetry/reachability.py`: construct a static call graph from the production entrypoint using `ast` + module import resolution. Emit `reports/reachability.json` listing every module under `backend/brain/**` with `reachable: bool` and the shortest path from the entrypoint.
3. Create `ALLOWED_DORMANT.toml` at repo root. Seed it with the 21 currently-unreachable v5 modules, each requiring `reason` and `owner` fields.
4. CI test `test_no_new_dormant_modules`: fails if any module is unreachable and not listed in `ALLOWED_DORMANT.toml`.
5. CI test `test_plane_isolation`: parse imports; fail if any module under `v6/core|transforms|audit` imports from `v6/deep|serving`.
6. Freeze a baseline: re-run the existing 19-task benchmark under v5 with 3 seeds, storing per-fold raw predictions (not just scores) to `baselines/v5_seed{0,1,2}/`. **Per-fold predicted probabilities must be retained** — WP-4 and WP-12 need them.

**Acceptance criteria**

- `reports/reachability.json` exists and lists exactly 92 v5 root modules with 21 marked unreachable, matching the paper's census.
- Both CI tests pass and both are proven to fail when deliberately violated (include the demonstration in your report).
- `baselines/` contains 19 tasks × 10 folds × 3 seeds of per-fold predictions, with a manifest digest.

**Do not:** modify any v5 behaviour in this WP.

---

## WP-1 · Provenance envelope and liveness ledger

**Objective.** Make "did the agent actually run?" a type-level property.

**Fixes:** V-004, V-032, V-025 (measurement half).

**Tasks**

1. Implement `telemetry/envelope.py` exactly as specified in §5.3. `provenance` has **no default value**.
2. Implement `NonLiveAgentOutput(Exception)`.
3. Implement `telemetry/liveness.py`:
   - `LivenessLedger.record(envelope)` → append-only JSONL under `runs/{run_id}/liveness.jsonl`.
   - `LivenessLedger.funnel(stage_counts)` → records the Stage-4 funnel counters from §4.2/V-032.
   - `LivenessLedger.summary()` → returns counts by provenance, by `done_reason`, by breaker state, plus the operational fallback rate.
4. Add a run-level guard: if the operational fallback rate exceeds `config.max_fallback_rate` (default **0.02**), the run raises `ExcessiveFallbackError` and aborts. Do not silently continue.
5. Add `pytest` fixture `assert_all_live(ledger)` used by integration tests.

**Acceptance criteria**

- Constructing a `ProvenanceEnvelope` without `provenance` is a `TypeError` at construction time (test it).
- `require_live()` raises on `FALLBACK`, `CACHE`, and `REPLAY` (three separate tests).
- A simulated run with 3/100 fallbacks aborts with `ExcessiveFallbackError`; with 1/100 it completes.
- `liveness.jsonl` round-trips: parsing it reconstructs identical summary counts.

**Do not:** add a convenience constructor that defaults `provenance="MODEL"`. That is the bug.

---

## WP-2 · Serving layer rewrite

**Objective.** Eliminate silent degradation at the source.

**Fixes:** V-001, V-002, V-003, V-025.

**Tasks**

1. `serving/retry_ladder.py` — an explicit ordered list of attempt specs:
   ```python
   @dataclass(frozen=True)
   class AttemptSpec:
       model_id: str
       thinking: bool
       answer_reserve: int      # tokens guaranteed for the answer
       reasoning_budget: int    # tokens allowed for <think>, 0 if thinking=False
       timeout_s: float
   ```
   Default ladder: `(primary, think=False, reserve=3072)` → `(primary, think=True, reserve=3072, reasoning=4096)` → `(secondary, think=False, reserve=3072)`. Every attempt produces its own envelope and its own ledger entry. **There is no `continue` that skips an attempt.**
2. **Constrained decoding.** Where the serving stack supports it (Ollama supports a `format` JSON-schema parameter), pass the response schema so the model cannot emit non-JSON. This makes V-001 structurally impossible rather than merely budgeted around. Where unsupported, fall back to budget enforcement.
3. **Budget accounting.** Track `reasoning_tokens` separately from `completion_tokens`. If `done_reason == "length"`, the attempt is a **hard failure** — never a fallback. Record the observed reasoning demand so the budget can be tuned from data.
4. `serving/breaker.py` — error-class-aware:
   ```
   TRANSPORT  (conn refused, socket timeout, 5xx)  → counts toward breaker
   PARSE      (non-JSON, schema violation)          → does NOT count
   LENGTH     (done_reason=length)                  → does NOT count
   REFUSAL                                          → does NOT count
   ```
   Scope the breaker per `(model_id, endpoint)`. Implement half-open probing: after `cooldown_s`, allow exactly one probe; success closes, failure reopens with exponential backoff (cap 300s, ±20% jitter). Add `max_consecutive_suppressions` (default 5) — exceeding it raises `BreakerStormError` and aborts the run.
5. Delete `ollama_brain.py` from the v6 path entirely. Do not port it.

**Acceptance criteria**

- Reproduce the paper's 2×2 factorial against the new client: thinking ON / budget 1024 must now either (a) parse at 100% via constrained decoding, or (b) produce 12/12 **hard failures with `done_reason=length`** and **zero fallbacks**. Silent fallback rate must be exactly 0.
- Injecting 8 consecutive PARSE failures produces 0 breaker openings and 0 suppressed calls (this is the direct V-003 regression test — under v5 it produced 33).
- Injecting 5 consecutive TRANSPORT failures opens the breaker, then a single half-open probe is attempted after cooldown.
- Repeat the isolated Stage-4 liveness experiment: **8/8 genuine model calls, 0 fallbacks, 0 suppressions, 0 parse failures**, and the funnel counters from WP-1 are populated at every stage.

---

## WP-3 · Delete the councils; enforce plane isolation

**Objective.** Remove the 30% agent tax and the 97.9%-passive deliberation layer.

**Fixes:** V-017, V-018, V-019, V-016.

**Tasks**

1. Do **not** port Stage 1 (Data Council, 8 specialists) or Stage 2 (Model Council, 5 specialists) to v6.
2. Do **not** port Stage 3 (Advanced Neural Lab). If a tabular neural family is wanted, it enters as an ordinary member of the portfolio in WP-8, competing on merit, with no gate. The plateau gate that fired 0/190 times is deleted, not repaired.
3. Port the `GodSupervisor` only as a **deadline and phase supervisor**. Strip the deliberation cycle. It records receipts and enforces the FSM; it does not coordinate agents.
4. Add config flag `deep_path.enabled: bool`. When `False`, no module under `deep/` is imported at all (verify by import-hook assertion in tests). This flag is the ablation switch for §1.4 claim 2.
5. Verify `test_plane_isolation` from WP-0 passes against the v6 tree.

**Acceptance criteria**

- With `deep_path.enabled=False`, a full 19-task run completes end-to-end, produces confirmed results, and the liveness ledger contains **zero** LLM invocations.
- Measured wall clock per fold with `deep_path.enabled=True` is within **5%** of the same fold with it disabled (target replaces the v5 measurement of 20–47%).
- Total LLM invocations per dataset ≤ 3 on the critical path (down from ~15–16 per fold).

---

## WP-4 · Probability calibration *(highest expected benchmark impact)*

**Objective.** Fix the log-loss collapse identified in §3.2.

**Fixes:** V-029; expected to materially improve `segment`, `vehicle`, `steel-plates-fault`, `dna`.

**Tasks**

1. **Diagnostic first.** Using the WP-0 baseline predictions, produce `reports/fold_loss_distribution.md`: per-fold log loss for every multiclass task, the min predicted probability assigned to the true class per fold, and the contribution of the worst fold to the mean. **Report this before implementing anything.** If the distribution is not outlier-dominated, tell me — the hypothesis is wrong and the priority changes.
2. Implement `core/calibration.py`:
   - `TemperatureScaler` — single scalar `T` fitted by minimising NLL on **out-of-fold** predictions via L-BFGS on `logits / T`. Multiclass default.
   - `IsotonicCalibrator` and `PlattCalibrator` for binary.
   - `ProbabilityClipper` — clip to `[eps, 1-eps]`, `eps = 1e-6`, then renormalise rows to sum to 1.
3. **Fitting rule (non-negotiable):** the calibrator is fitted on OOF predictions from the search partition only. It is part of the committed evaluation recipe (§2.5 of your paper). The protected partition is transformed and scored, never fitted. Add a custody assertion that raises if a calibrator's `fit()` is reached while the FSM is not in `SEARCH`.
4. Selection of calibrator is itself a candidate decision made by the 1-SE policy from WP-5 (none / temperature / isotonic), on OOF, never on holdout.
5. Apply clipping **unconditionally**, even when calibration is skipped.

**Acceptance criteria**

- `reports/fold_loss_distribution.md` exists and states the outlier-fold contribution for each multiclass task.
- Unit test: a deliberately overconfident synthetic classifier has its NLL reduced by temperature scaling; an already-calibrated one is left near `T=1` (within 0.05).
- Custody test: calling `fit()` outside `SEARCH` raises `CustodyValidationError`.
- **Benchmark acceptance:** on `segment`, `vehicle`, and `steel-plates-fault`, both the mean log loss **and** the fold standard deviation improve versus the WP-0 baseline, at matched seeds and folds. Report the paired difference with its standard error.

---

## WP-5 · Dispersion-aware selection, everywhere

**Objective.** Eliminate the winner's curse.

**Fixes:** V-009, V-020, V-030, V-011.

**Tasks**

1. Port `one_se_selection.py` into `core/selection_policy.py` as the sole `SelectionPolicy` facade. Fold in `selection_policy.py`'s π_op if it is coherent; otherwise delete it and note the deletion.
2. The 1-SE rule: among candidates, compute the best mean validation score and its standard error across folds; select the **simplest** candidate whose mean is within one standard error of the best. Define "simplest" by an explicit, documented cost order — e.g. `(inference_time, n_parameters, n_features_used)` — not by an ad-hoc tiebreak.
3. Replace all **7** `argmax` sites in `v5_pipeline.py` and `stage2_model_council.py` with `SelectionPolicy.select(...)` in the v6 equivalents. Enumerate them in your report by file and line.
4. Add a lint rule (flake8 plugin or an AST-based CI test) banning `argmax`, `max(..., key=lambda ...score...)`, and `sorted(...)[0]` applied to validation-score collections outside `selection_policy.py`.
5. Add the deterministic-rule heuristic for V-030: if a single depth-unbounded decision tree achieves near-perfect **cross-validated** accuracy, add a prior favouring the tree family in the cost order. Keep it simple and document the threshold.

**Acceptance criteria**

- All 7 sites converted; lint rule proven to fail on a deliberately reintroduced `argmax`.
- Unit test: given a candidate set where the top scorer is within 1 SE of a simpler candidate, the simpler one is selected; given a clearly superior top scorer, it is selected.
- **Benchmark acceptance:** re-measure run-to-run variance on **all 19** tasks with ≥3 seeds (v5 sampled only 8). Report the std ratio vs the v5 baseline per task. Expectation: the 6 tasks flagged as elevated in Table 9 show reduced ratios. Report honestly if they do not.
- `car`: report which family is selected per fold after the change.

---

## WP-6 · Bagged OOF and Caruana ensemble selection

**Objective.** Reduce fold variance structurally and match the ensembling mechanism every competitor uses.

**Fixes:** V-031; supports V-020.

**Tasks**

1. `core/bagging.py` — repeated bagged k-fold. For each configuration, fit `k` models on `k` training folds and collect out-of-fold predictions into a dense OOF matrix `(n_rows, n_classes, n_configs)`. Support `n_repeats > 1`. Set `k` and `n_repeats` heuristically from row count, documented explicitly.
2. `core/ensemble_selection.py` — Caruana-style greedy ensemble selection **with replacement** over the OOF matrix:
   - start from the empty (or best-single) ensemble,
   - at each of `T` iterations add the candidate (with replacement) that most improves the OOF metric,
   - final weights are the selection counts, normalised,
   - use bagged initialisation (repeat selection on bootstrap samples of the candidate pool and average weights) to reduce selection overfitting.
3. Wire ensemble size `T` selection through `SelectionPolicy` (1-SE), not argmax.
4. Ensure calibration (WP-4) is applied **after** ensembling, fitted on the ensembled OOF predictions.

**Acceptance criteria**

- Property test: selection with replacement never produces negative weights and weights sum to 1.
- Property test: the OOF matrix contains no row whose prediction came from a model that saw that row in training. Implement this as an explicit index-tracking assertion, not a comment.
- **Benchmark acceptance:** fold standard deviation decreases versus WP-5 state on at least 5 of the 8 tasks in Table 9.

---

## WP-7 · Stacked-overfitting guard *(do this before enabling L2)*

**Objective.** Make Layer-2 stacking safe. Without this, WP-6 + stacking will increase holdout variance.

**Fixes:** V-033.

**Tasks**

1. `core/leak_probe.py`, two independent probes:
   - **Noise-target probe.** Shuffle the target within the search partition. Run the full L1 → OOF → L2 path. If L2 holdout performance on shuffled targets exceeds chance by more than a pre-registered tolerance, the stacking path is leaking fold information. (Your Contract C pilot observed 0.53–0.54 AUC under this condition — that is above chance and is a red flag you have already measured but not acted on.)
   - **Holdout sub-fit probe (DyStack-equivalent).** Refit the whole pipeline on a subset of the search partition, evaluate on a held-out slice of the search partition, and compare `score_val` to `score_holdout` for stacked models. A large positive gap indicates stacked overfitting.
2. Policy: if **either** probe trips, **disable L2 for that dataset** and record the decision in the run manifest with the probe values. Conservative by default.
3. `core/stacking.py` — L2 with **feature passthrough** (original features concatenated with L1 OOF predictions), full-strength stackers rather than a simple meta-model. Single stack level to begin with; do not add a third layer until L2 is proven stable.
4. Budget: the probe gets 15% of the dataset budget (§5.4). On probe timeout, L2 is disabled.

**Acceptance criteria**

- Synthetic test: a pipeline deliberately fed in-sample (not out-of-fold) L1 predictions is **detected** by the noise-target probe; the correct OOF path is **not** flagged. Both assertions in the same test file.
- Run both probes across all 19 tasks and publish the table of probe values and L2 enable/disable decisions.
- **Benchmark acceptance:** on the 8 tasks where L2 won finalist selection in v5, holdout performance does not degrade, and the val-to-holdout gap narrows.

---

## WP-8 · Portfolio registry and successive halving

**Objective.** Replace live per-fold Optuna with offline-mined configurations.

**Fixes:** P4; reclaims the largest remaining compute block; supports `bank-marketing`-class capability gaps.

**Tasks**

1. **Mine the portfolio offline.** Using the retained fold-level artifacts you already have plus a fresh offline sweep, build a greedy portfolio in the Auto-sklearn 2.0 style: iteratively add the configuration that most improves *average* performance across the mining tasks, assuming per-task best-of-portfolio selection. Target 20–40 configurations across LightGBM, XGBoost, CatBoost, ExtraTrees, RandomForest, a regularised linear model, and a tabular MLP. **Mine on tasks disjoint from your evaluation suite** — otherwise the portfolio is a leakage vector and your benchmark is invalid. State the mining/evaluation split explicitly in the manifest.
2. `core/portfolio.py` — `PortfolioRegistry.get(task_type, n_rows, n_features, gpu_available) -> list[Config]`. Pure lookup. No search.
3. `core/halving.py` — successive halving over the portfolio: evaluate all configs on a small budget (subsample rows and/or limit boosting rounds), keep the top `1/η`, multiply the budget by `η`, repeat. `η = 3` default.
4. Keep Optuna as an **optional refinement** stage, off by default, applied only to the surviving top-`m` configs when budget remains. It must never be the primary search.
5. **Hardware honesty:** gate any tabular foundation model on detected VRAM. On a 4 GB GTX 1650, TabPFN-class models will be unavailable for most datasets; the registry must degrade cleanly and record the reason in the manifest rather than silently omitting them.

**Acceptance criteria**

- Portfolio mining tasks and evaluation tasks are disjoint, verified by a test comparing the two OpenML ID sets.
- Time-to-first-scored-candidate drops below 60 seconds on every task (currently blocked behind council deliberation plus Optuna).
- **Benchmark acceptance:** on `bank-marketing` (your largest task and a resolved loss), report the ROC-AUC change. With ~30% of wall clock reclaimed from agents plus halving efficiency, this is the task most likely to move.

---

## WP-9 · Transform correctness and the operator grammar

**Objective.** Close the leakage and replay defects, and give the LLM a constrained target language.

**Fixes:** V-013, V-014, V-010.

**Tasks**

1. `transforms/pass_b.py` — **fail closed**. If fitted state is absent when a Pass B operator is applied, raise `MissingFittedStateError`. Delete the recompute-over-transformed-frame path in `GroupStatTransformer` entirely. Do not make it conditional; delete it.
2. Extend the metamorphic locality test to **every** Pass B operator (target encoding, imputation, scaling, resampling, group statistics), not just the one that caught the original defect. Perturb rows outside the focal row; assert the focal row's transformed value is invariant.
3. `transforms/replay.py` — property test asserting fit-path output and replay-path output are bit-identical for every unary operator, over randomised inputs including edge cases (all-zero columns, single-value columns, NaN-heavy columns, negative values into `log1p`). This is the permanent guard for V-014.
4. `transforms/operator_grammar.py` — promote `feature_operator_vocabulary.py` (currently zero consumers, V-010) into the **canonical operator grammar**. The 10 defined kinds including `RATIO` and `GROUP_Z_SCORE` become the vocabulary that (a) the deterministic transform engine executes and (b) the LLM in WP-10 must emit against. Every operator kind gets: a typed signature, a Pass A/Pass B classification, an executor, and at least one test.

**Acceptance criteria**

- `MissingFittedStateError` test for every Pass B operator.
- Metamorphic locality test covers 100% of Pass B operators; coverage asserted programmatically, not by inspection.
- Replay property test passes over ≥1,000 randomised cases per unary operator.
- Every one of the 10 operator kinds has a live executor and a live caller; `reachability.json` shows `feature_operator_vocabulary`/`operator_grammar` as reachable.

---

## WP-10 · The deep path — semantic architecture and feature synthesis

**Objective.** Build the one place where an LLM can beat gradient descent on tabular data.

**Fixes:** V-005, V-006, V-007, V-032. Delivers claim 2 from §1.4.

### 10.1 Semantic Architect (Stage 0.5)

One LLM call per dataset. Input: column names, dtypes, cardinalities, missingness, 5 sampled rows (with values redacted where high-cardinality and free-text), task type, target name. Output, as constrained JSON:

```json
{
  "domain_guess": "credit risk | vehicle telemetry | ...",
  "columns": [
    {"name": "Drafted", "semantic_type": "boolean_event",
     "unit": null, "entity_role": "outcome_proxy",
     "notes": "possible target leakage — verify"}
  ],
  "candidate_relations": [
    {"kind": "RATIO", "operands": ["debt", "income"],
     "rationale": "debt-to-income is a standard credit ratio"}
  ]
}
```

Wrapped in a `ProvenanceEnvelope`. Hard 30s timeout. On `FALLBACK` → empty schema, `deep_path` disabled for this dataset, run continues with zero impact.

Note the `notes` field: the Semantic Architect is also a **leakage detector**. A model that reads column names can flag "this column looks like a post-outcome measurement" in a way no statistical test can. That is a genuinely novel capability and it fits your audit thesis perfectly — consider making it a headline contribution.

### 10.2 Island-based program synthesis

Following LLM-FE, which is the current best-performing approach in this literature:

1. Maintain `m` islands (default `m = 3`; the LLM-FE ablation shows 1/3/5 perform comparably, so do not over-engineer).
2. Each island is initialised with one trivial feature program.
3. Each iteration: sample an island by Boltzmann weighting on mean island score (`P_i ∝ exp(s_i / τ)`), sample `k` programs from it as few-shot examples (`k = 2`), build the refinement prompt with the semantic schema plus those examples, request a new `FeatureProgram`.
4. Score, then insert into the island. Programs that exceed the execution time limit are disqualified and scored `None` — they do not pollute the buffer.
5. Periodic island reset: kill the weakest islands and reseed from the best programs of surviving islands.

**Output format:** LATTEArena's finding is that RPN-style expression output dominates on classification and raw code on regression. Implement both emitters behind one interface and select by task type. Do not default to raw code everywhere.

### 10.3 Critic and sandbox

The repair pipeline that v5 lacked entirely, in strict order:

1. **Schema bind.** Reject any referenced symbol not in the frozen column set, *before* execution. Provide a `ColumnRef` namespace (`C.Drafted`, `C.Age`) injected into the sandbox; raw `df['...']` string indexing is forbidden by the grammar. **This structurally eliminates the `KeyError: 'drafted'` class (V-007).**
2. **AST parse.** `ast.parse()` then `compile()`. Catch `SyntaxError` and report line, column, and offending text.
3. **Allowlist walk.** Walk the AST; every `Name`, `Attribute`, and `Call` must resolve against the allowlist. **Log every rejection with the exact node** so the allowlist grows from evidence rather than guesswork (V-006).
4. **Allowlist contents** — expand to the numeric-safety surface that legitimate defensive code needs:
   - `numpy`: arithmetic ufuncs, `finfo` **including `.eps`**, `clip`, `where`, `isfinite`, `nan_to_num`, `log1p`, `expm1`, `abs`, `sign`, `maximum`, `minimum`, `percentile`, `quantile`
   - `scipy.special`: `expit`, `logit`, `softmax`, `erf`
   - `sklearn.preprocessing`: `StandardScaler`, `QuantileTransformer`, `PowerTransformer` (Pass B — must declare fitted state)
   - `pandas`: `Series`/`DataFrame` arithmetic, `groupby().transform()`, `rank`, `fillna`, `astype`
   - Explicitly forbidden regardless: `eval`, `exec`, `compile`, `__import__`, `open`, `globals`, `locals`, `getattr` with non-literal arguments, anything under `os`, `sys`, `subprocess`, `socket`, `pathlib`, `importlib`.
5. **Sandboxed execution.** Separate process, no network, read-only bind of the search partition only, wall-clock timeout, memory cap. The protected partition must be **unreachable from the sandbox process**, not merely unreferenced.
6. **Repair loop.** On failure at any stage, feed back exactly: the failing stage, the exception type and message, the offending source line, and the authoritative column list with dtypes. Maximum **2** repairs. Every attempt gets its own envelope and funnel entry.

### 10.4 Acceptance gate

A generated feature is accepted only if **all** hold:

1. Executes on the search partition without exception.
2. Output is finite, non-constant, and not a near-duplicate of an existing column (`|corr| < 0.999`).
3. Does not reference the target, directly or through any derived column.
4. **Paired OOF gain exceeds the task's pre-registered MDE.** Compute the gain as a paired difference across the same folds, with Nadeau–Bengio corrected variance, and compare against the MDE computed at Stage 0. A gain below MDE is recorded as `unresolved`, **not** accepted. This is the mechanism that prevents your feature engineer from doing to features what naive argmax did to model selection.
5. The leak probe from WP-7 stays clean with the feature included.

### 10.5 Injection

Accepted features join the candidate pool for the fast path's next refit **only if** the deadline permits. They never extend the deadline. If the fast path has already committed its finalist, accepted features are recorded in the manifest as `accepted_too_late` — which is itself a useful measurement of whether your async budget split is right.

**Acceptance criteria for WP-10**

- Re-run the 8-proposal Stage-4 experiment. Required: 8/8 live calls, **0 fallbacks**, and a fully populated funnel. Target promotion rate **≥ 4/8** (v5: 0/8). CAAFE's ~7.4% faulty-generation rate is the literature baseline; a repair loop should recover most of it.
- Adversarial tests: a program attempting `import os`, one attempting to read the protected partition path, one with an infinite loop, one referencing `df['drafted']` with wrong casing. All four must be rejected at the correct stage with the correct reason, and the casing one must be caught at **schema bind**, before execution.
- End-to-end: on at least 3 tasks with semantically meaningful column names (`credit-g`, `bank-marketing`, `us_crime` are good candidates), report the paired OOF gain with its standard error and the MDE, and state whether each is accepted or unresolved.

---

## WP-11 · Permanent guards for the withdrawn-pilot defect classes

**Objective.** Make the six defects that killed the first pilot structurally unable to recur.

**Fixes:** V-024.

Implement each as a CI assertion, not documentation:

| Pilot defect | Permanent guard |
|---|---|
| Wrong OpenML task identity | At intake, assert the fetched dataset's row count, column count, target name, and feature digest against a committed per-task fingerprint file. Mismatch aborts the run |
| Selection by maximum validation score | The WP-5 lint rule |
| Crashed seed encoded as numeric zero | Fold results are a sum type: `Scored(value) \| Crashed(traceback) \| TimedOut`. There is no numeric representation of failure. Aggregation over a set containing `Crashed` raises unless the caller explicitly passes `allow_partial=True`, which is then recorded in the manifest |
| Confirmation exception caught and discarded | Ban bare `except:` and `except Exception:` without re-raise inside `audit/` and `governance/` via lint. Confirmation failures propagate |
| Accuracy used on an 11.7%-positive task | At intake, if minority class rate < 0.25, assert the search objective is not plain accuracy. Abort otherwise |
| Objective / reported metric mismatch | The objective and the reported metric are one committed field in the preregistration artifact, read by both the optimiser and the reporter. They cannot diverge because there is only one value |

**Acceptance criteria:** six tests, each demonstrating that the defect is now caught. Each test must be shown failing against the v5 code path and passing against v6.

---

## WP-12 · Benchmark protocol redesign

**Objective.** Produce results that are actually interpretable.

**Fixes:** V-021, V-022, V-034.

**Tasks**

1. **Pre-registration at intake.** For every task, compute and freeze: MDE at α=0.05 and 80% power using the Nadeau–Bengio corrected variance, the target effect size, the objective, the reported metric, and the confirmation boundary. Write it to `runs/{run_id}/preregistration.json` and sign it. Any task whose MDE exceeds the target effect is either given more repetitions or **excluded with a stated reason** — it is not run and then reported as "below MDE".
2. **Fix the resolution problem.** Ten of nineteen comparisons being unresolved is a design failure, not a result. Options, in order of cost:
   - increase `R` (repeats of K-fold) — corrected variance improves with `R` but asymptotes at `σ²_d/(K−1)`, so this has a ceiling;
   - increase `K` — but note your own finding that for balanced accuracy under imbalance this *reduces* minority support per fold and can hurt resolution;
   - increase the number of **tasks** and aggregate — the most effective lever. Consider moving to the TabArena 51-dataset protocol (10-repeat 3-fold, fixed splits published in advance), which is the current community standard and would make your results directly comparable to published leaderboard entries;
   - accept a larger target effect and say so.
3. **Paired local baselines.** Run AutoGluon locally on identical partitions, identical folds, identical hardware, identical wall-clock budget, for every task you intend to claim against. Report the preset and version explicitly (`1.6.x`, `best_quality` at 1h is the honest comparison for a CPU/4GB-GPU box; also report `medium_quality` as a cost-matched reference). Do **not** compare against `extreme_quality` unless you have the GPU for it — and if you do compare, say what hardware it needed.
4. **The ablation that is your actual contribution.** For all 19 tasks × ≥3 seeds, run v6 with `deep_path.enabled` ∈ {False, True}, paired on identical partitions and seeds. Report the per-task paired difference, its standard error, and whether it exceeds the pre-registered MDE. **Publish the result whichever direction it goes.** A rigorous null result here is more valuable to the field than another leaderboard claim, and you are uniquely positioned to produce it because your liveness telemetry proves the agents actually ran.
5. **Stability on all 19 tasks**, ≥3 seeds, reporting std ratios against the v5 baseline.

**Acceptance criteria**

- `preregistration.json` exists per run, is signed, and is written **before** any protected-partition access.
- Every claimed comparison has a paired local baseline; no contextual reference values appear in a superiority claim.
- The agents-on/agents-off ablation table is complete for 19 tasks × 3 seeds with paired differences, SEs, and MDEs.

---

## 7. Acceptance gate for the whole rewrite

v6 is done when all of the following hold simultaneously:

| # | Criterion | v5 measured | v6 target |
|---|---|---|---|
| 1 | Operational fallback rate | 18.6% | **< 2%** |
| 2 | Silent fallbacks (unlabelled provenance) | 73.0% in discovery | **0, structurally impossible** |
| 3 | Agent wall-clock overhead | 20–47%, mean ~30% | **≤ 5%** |
| 4 | LLM calls per fold | ~15–16 | **0** |
| 5 | LLM calls per dataset, critical path | ~2,900 | **≤ 3** |
| 6 | Unreachable modules | 21/92 (22.8%) | **0 unjustified** |
| 7 | `argmax` selection sites | 7 | **0** |
| 8 | Stage-4 promotion rate | 0/8 | **≥ 4/8** |
| 9 | Fold std ratio vs RF, worst task | 6.24× | **< 2×** |
| 10 | Resolved losses vs AutoGluon (paired local, matched budget) | 8/19 | **≤ 3/19** |
| 11 | Comparisons below MDE | 10/19 | **≤ 3/19** (by design, not by luck) |
| 12 | Metamorphic Pass B coverage | 1 operator | **100% of operators** |

Criteria 1–8 and 12 are within your control and should all be achievable. Criteria 9–11 are empirical and may not all land; report them honestly either way.

---

## 8. What not to do

- **Do not add more agent roles.** Thirteen produced four decisions across 190 folds. The problem was never insufficient deliberation.
- **Do not put an LLM inside a fold loop**, for any reason, under any budget.
- **Do not enable L2 stacking before WP-7 lands.** You will amplify the variance that is already your largest single problem.
- **Do not mine the portfolio on your evaluation tasks.** It invalidates everything downstream and it is the easiest mistake in this entire document to make by accident.
- **Do not claim superiority over AutoGluon without a paired local rerun** at matched budget and hardware, naming the version and preset.
- **Do not delete v5 before WP-12.** It is the control arm.
- **Do not reintroduce a defensive fallback** because a run crashed at 3am. That instinct is the origin of every S1 defect in Section 4.
- **Do not chase tabular foundation models on a 4 GB GTX 1650.** The frontier presets want 32+ GB. Compete on the axes where your hardware is not the binding constraint: audit rigour, semantic feature synthesis, and attribution.

---

## 9. Suggested publication framing for v6

Your v5 paper's honest scope discipline is a strength — keep it. For v6, the three-paper structure that this work actually supports:

1. **`vixana-audit` (tools/systems venue).** The standalone auditing toolkit: partition custody, one-shot terminal ledger, Ed25519 receipts, Pass A/B metamorphic verification, provenance envelopes, liveness telemetry, detection-floor accounting. This is ready now and nobody else has it.
2. **"Does the agent layer actually help?" (empirical/AutoML venue).** The paired agents-on/agents-off ablation from WP-12.4, with liveness receipts proving execution, MDE-gated verdicts, and honest reporting of unresolved comparisons. The field is full of agentic AutoML claims with no attribution evidence. You have the instrument to settle it.
3. **"Semantic leakage detection" (if 10.1 works out).** Using an LLM's reading of column names to flag post-outcome and proxy-target columns that no statistical test can catch, validated against known-leaky datasets. This is a small, clean, novel contribution and it sits naturally inside your existing leakage-custody thesis.

The silent-degradation finding stays where it is: a well-scoped diagnostic about one serving configuration, reported reproducibly. That framing is correct and you should not let anyone talk you into inflating it.
