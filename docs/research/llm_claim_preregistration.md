# LLM / semantic claim — pre-registration (RESEARCH_ONLY)

Registered 2026-10-29, before any semantic-arm result was computed.

## Claim under test (sourced)

`VIXANA_V6_SPEC.md` §1.4 states the target claim: *an execution-audited AutoML
system whose deterministic core is competitive, and whose LLM layer buys
measurable, attributable accuracy specifically on datasets with semantically
meaningful schemas.* The attribution form is a paired ablation — same core,
agents on vs off, same seeds and folds — reported as a delta with a confidence
interval, publishable whether positive or null.

## Intervention (spec Stage 0.5)

- One local LLM call per dataset (`qwen3.5:4b` via Ollama, temperature 0,
  prompt `vixana-stage0.5-feature-proposals/1`), over **schema metadata only**:
  column names, numeric/categorical type, up to 8 category levels, non-negativity.
  No rows, no target values, no held-out data. Runs in the parent process; the
  model-fitting child has no network.
- Output restricted to the grammar `ratio/product/diff/sum(a,b)`, `log1p(a)`,
  `group_mean(a,g)`; invalid terms are discarded and counted.
- Every proposal passes the same greedy CV gate on outer-train only
  (fixed fast HGB scorer, `gate_min_gain` = 0.002 AUC or 0.2% relative loss).

## Arms (identical Core V2 config, folds, seeds, resources)

| Arm | Proposals |
|---|---|
| A0 `none` | none (Core V2 alone) |
| A1 `random` | random terms from the same grammar, count matched to A2's valid count |
| A2 `llm` | LLM with real column names, dataset name and target name |
| A3 `llm_obfuscated` | same LLM, columns renamed `f1..fn`, levels `L1..Lk`, names withheld |

## Hypotheses and decision rule

- H1 (LLM adds value): A2 better than A0.
- H2 (value is semantic, not "more features"): A2 better than A1.
- H3 (value comes from meaningful names): A2 better than A3.

Primary metric per task as in B0. Per dataset: paired fold deltas, mean, 95% t-CI,
Wilcoxon signed-rank p. The claim is **supported** for a dataset only if H1 and H2
both hold with the CI excluding zero; "semantic attribution" additionally needs H3.
Across datasets we report the count of supported datasets — no pooled p-value fishing.
Datasets: the three B0 tasks (official 10 folds) plus the development suite (5 folds)
to check generality; development and B0 results are reported separately.

## Cost accounting

LLM latency, prompt/completion tokens and the extra gate fits are reported per arm.
Spec target (`V-019`): ≤ 3 LLM calls per dataset, ≤ 5% wall-clock overhead.

## Things that would invalidate a positive result

Any use of held-out labels by the LLM or gate; choosing prompts/thresholds after
seeing B0 held-out results (prompt and threshold are frozen by this file);
dropping failed cells.

## Amendment 1 (2026-10-30, before any arm result)

- Covertype is excluded from the four-arm study: 4 arms × 10 folds × ~1 h per Core V2 cell
  is ~40 h of exclusive compute on this workstation. The study runs on credit-g and California
  housing (official 10 folds) and the full development suite (5 folds).
- LLM calls run with `num_thread=1` and are blocked while any time-budgeted benchmark cell
  (FLAML/AutoGluon) runs, because the Ollama service cannot be CPU-pinned (an earlier unpinned
  run caused contention; affected cells were quarantined and rerun).
