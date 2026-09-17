# V-4 — exact capability map for the 15 governed tools

Derived by AST/grep against the worktree at recon. **No approximation.** Every tool is classified
into exactly one of four dispositions. Full surface, minimum depth — for existing capability the
tool is a **thin typed adapter through one canonical gateway**, not a new subsystem.

| # | governed tool | disposition | backing capability |
|---|---|---|---|
| 1 | `profile_dataset` | **existing canonical** | `dataset_fingerprint.py:67` `def profile_dataset` |
| 2 | `validate_task_and_metric` | **thin adapter** | `stage2_hpo.py:56` `class MetricPolicy` (`.for_target().primary`) |
| 3 | `detect_identity_group_time_risks` | **NEW** | nothing detects identity/group/time split risk. `stage5_mismatch_audit.py:165 audit_target_leakage` is target-leakage only and is a different proposition. |
| 4 | `propose_split` | **thin adapter** | `split_policy.py:240` `generate_three_way_split`. ⛔ propose only — **custody alone commits** |
| 5 | `validate_feature_candidate` | **thin adapter** | `context_packet.py:470` `class FeatureProposal` + allowlist check |
| 6 | `fit_transform_oof` | **thin adapter** | `data_transforms.py:710/798` `fit`/`transform` — the T-051 committed-recipe path |
| 7 | `model_capability_query` | **thin adapter** | `model_registry.py:25` `class ModelRegistryRecord` |
| 8 | `validate_experiment_plan` | **thin adapter** | `plan_schema.py:31` `class PlanSchemaV2` (pydantic) |
| 9 | `run_oof_experiment` | **thin adapter** | `stage2_model_council.py` OOF prediction path |
| 10 | `score_oof` | **thin adapter** | `MetricPolicy` + sklearn scorer. ⚠ the only `score_*` hit in the tree is `browser_use_research_provider.py:76 score_relevance`, which is **unrelated** — a name collision, not a backing capability |
| 11 | `residual_and_slice_report` | **thin adapter** | `error_analyzer.py:19` `class ErrorAnalyzer.analyze_errors` |
| 12 | `leakage_probe` | **thin adapter** | `data_transforms.py:354` `remove_leakage` + `stage5_mismatch_audit.py:165` |
| 13 | `budget_query` | **NEW** | no budget accounting service. `agent_kernel.py:30 ReasoningBudget` is a dataclass; `agent_loop.py:90 _AttemptBudget` is V-3-internal; `workflow_supervisor.py:30 BudgetLedger` is bound to `target_metric` and is not a governed tool |
| 14 | `freeze_development_candidate` | **NEW** | no deterministic development-freeze exists |
| 15 | `build_development_bundle` | **NEW** | no `DevelopmentBundle` type, builder or offline verifier exists |

## Totals

| disposition | count | tools |
|---|---|---|
| existing canonical | **1** | 1 |
| thin adapter over named V5 capability | **10** | 2, 4, 5, 6, 7, 8, 9, 10, 11, 12 |
| genuinely new | **4** | 3, 13, 14, 15 |
| unresolved blocker | **0** | — |

**The earlier "~7" was wrong in both directions** and is replaced. Ten tools have backing capability,
not seven; and `score_oof`'s only textual match was an unrelated web-relevance scorer — the kind of
name collision that a grep-shaped count silently absorbs.

## Adjacent, also required by the V-4 scope

| item | disposition | evidence |
|---|---|---|
| model/GPU lease | **NEW** | zero hits for `gpu_lock`, `inference_lock`, `model_lock`, `torch.cuda.empty_cache` |
| six role profiles | **NEW** | `AgentProfile` built at V-1 with `authority_scope`; still **never constructed** in production |
| `target_metric` classification | **21 sites** | to be classified **semantically**, per site. ⛔ A comparison-only count reported 14 at T-018 and a correct authority count was **also** 14 — six guards wrongly included offset six threshold calls missed. **Two errors cancelling is not a derivation.** |
| local model adapter seam | **existing** | `ollama_brain.py:139` `class OllamaBrain`, the seam V-3's mock already substitutes for |

## Standing constraint carried into the tool contracts

Each tool declares canonical name, schema version, typed request/response, backing capability and
version, authority and role allowlist, side effects, timeout/cancellation, resource accounting,
typed errors/refusals, and emitted `Observation`. **One registry, one gateway, one policy, one
observation path** — not one architecture per tool.

**An unauthorised call returns a typed refusal observation and a verifier finding. It must not
disappear as a generic exception.**
