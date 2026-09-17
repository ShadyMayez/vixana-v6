# Vixana Three-Stage Capability Creation Prompts

Use these prompts one at a time in ChatGPT to generate new Vixana KB cards, skills, or tool specs. Each prompt is separated so the generated capability stays focused and easy to integrate.

Do not let generated capabilities mutate scores, model objects, registry records, exports, or `BestModelKeeper` directly. Skills and KB are advisory. Tools must produce bounded hypotheses, artifacts, trace evidence, or safe transformations only.

## Shared Context To Paste With Any Prompt

```text
You are helping build Vixana, a local-first three-stage tabular AutoML system.

Runtime shape:
- Stage 1 Data Reasoning: profile, target/data quality, leakage checks, KB/skills, tool decisions, executable hypotheses.
- Stage 2 Modeling Lab: classical/tabular candidates only, validation, HPO, feature ablations, monotonic promotion through BestModelKeeper.
- Stage 3 Advanced Lab: activates only after real below-target/stuck evidence. Owns protected NN, stronger HPO, ensemble, privacy-safe search, optional LLM/Hermes review, and optional advanced tabular adapters.

Safety rules:
- BestModelKeeper is the only promotion/export authority.
- Lower-scoring candidates must be recorded as trained/rejected, never hidden.
- Search/LLM/Hermes never sees raw rows, raw target values, file paths, secrets, or unique identifiers.
- Stage 3 cannot trigger before at least 3 evaluated candidates and below-target evidence.
- Text/image/multimodal/time-series remain disabled unless there is a tested executor.

Existing repository formats:
- Skills live in backend/skills/*.yaml.
- KB method cards live in backend/knowledge_base/method_cards/*.yaml.
- Source cards live in backend/knowledge_base/source_cards/*.yaml.
- Tool specs should map to backend/brain/tools/registry.py style: decision, reason, confidence, expected_gain, warnings, artifacts, new_hypotheses, trace.

Output only the requested artifact. Make it concise, machine-readable where possible, and include trigger conditions, inputs, outputs, guardrails, trace events, and tests.
```

---

## Stage 1 Prompt 01 — Target Semantics And Repair KB

```text
Create a Vixana KB method card named target_semantics_and_repair.yaml.

Purpose:
Teach Stage 1 when a target column is classification, regression, ordinal, ID-like, corrupted, nullable, label-encoded, or semantically invalid. It must prevent silent large-row drops and make target repair visible.

Include:
- id, name, stage: stage_1_data_reasoning
- problem_patterns
- trigger_conditions
- required_evidence
- recommended_checks
- repair_strategies
- row_drop_warning_rules
- forbidden_repairs
- executable_hypotheses it may create
- trace_events
- status/report fields
- tests

Important:
- It must warn if more than 5% of rows are dropped.
- It must detect row-ID/index leakage signs.
- It must not invent target values.
- It must produce target_repair_report.json guidance.
```

## Stage 1 Prompt 02 — Leakage Investigator Skill

```text
Create a Vixana skill YAML named leakage_investigator.yaml.

Purpose:
Give Stage 1 a sharper leakage investigator that checks target leakage, temporal leakage, duplicate leakage, ID leakage, post-outcome columns, suspicious near-perfect correlations, and split leakage.

Output YAML compatible with backend/skills/*.yaml.

Include:
- name, description
- trigger_conditions
- capabilities
- priority and confidence_boost
- outputs
- rules
- examples of leakage clues
- handoff decisions for Stage 2
- trace events
- tests

Guardrails:
- Never recommend dropping columns blindly; recommend ablation and validation proof.
- For suspected leakage, create executable hypotheses that compare with/without suspicious columns.
- Never allow leakage fixes to lower validation integrity.
```

## Stage 1 Prompt 03 — Dataset Domain Detective Skill

```text
Create a Vixana skill YAML named dataset_domain_detective.yaml.

Purpose:
Help Stage 1 infer likely domain and domain-specific feature opportunities from column names, dtypes, measurement units, and target semantics without using raw row values.

Domains:
- sports/combine
- finance/risk
- health/clinical
- manufacturing/sensors
- customer/churn
- pricing/regression
- education/admission
- generic tabular

Include:
- trigger_conditions
- capabilities
- domain signal scoring
- outputs: domain_hypotheses, domain_confidence, domain_feature_candidates, domain_kb_queries
- rules for uncertainty
- privacy rules
- tests

Guardrails:
- Do not overfit to one keyword.
- Require multiple column clues for a strong domain claim.
- If uncertain, output generic tabular and ask KB for validation/feature strategy.
```

## Stage 1 Prompt 04 — Missingness Mechanism KB

```text
Create a Vixana KB method card named missingness_mechanism_strategy.yaml.

Purpose:
Teach Stage 1/Stage 2 to distinguish MCAR/MAR/MNAR-like missingness patterns and convert them into bounded executable hypotheses.

Include:
- trigger_conditions: missing_pct, missing_by_column, missing_by_target_risk
- evidence_fields
- strategies: simple impute, null indicators, model-aware impute, drop-only-if-safe, missing category
- ablation design
- forbidden actions
- expected hypothesis payloads
- trace events
- tests

Guardrails:
- Dropping rows/columns must be justified and reported.
- Missingness indicators must be compared against baseline.
- Do not use target to impute features outside training folds.
```

## Stage 1 Prompt 05 — Categorical Encoding Decision Tool

```text
Create a Vixana tool spec named CategoricalEncodingDecisionTool.

Purpose:
Convert Stage 1 categorical profile evidence into model-aware executable hypotheses for Stage 2.

Include:
- input schema
- output ToolDecision and ToolResult fields
- strategies: native categorical, ordinal, one-hot, hashing, frequency, cross-fold target encoding only if leakage-safe
- triggers for high-cardinality and low-cardinality columns
- model-family compatibility table
- trace events
- artifact: categorical_encoding_decisions.json
- tests

Guardrails:
- Target encoding must be fold-safe only.
- Do not apply sparse one-hot explosion on high cardinality.
- Preserve raw baseline comparison.
```

## Stage 1 Prompt 06 — Relationship Mining KB

```text
Create a Vixana KB method card named relationship_mining_feature_discovery.yaml.

Purpose:
Teach Vixana how to discover deeper relationships in tabular data through mutual information, interaction terms, association rules, SHAP interactions, ReliefF, mRMR, symbolic regression, clustering features, and Featuretools-style synthesis.

Include:
- when_to_use
- when_not_to_use
- feature discovery methods
- bounded executable hypotheses
- computational budget guidance
- validation/ablation rules
- artifact paths
- trace events
- tests

Guardrails:
- Every generated feature family must be ablated against the raw baseline.
- Avoid high-cardinality leakage.
- Do not generate thousands of features without selection/budget.
```

## Stage 1 Prompt 07 — Privacy-Safe Search Redaction Tool

```text
Create a Vixana tool spec named SearchRedactionTool.

Purpose:
Before Apify or any search provider is used, convert profile/run evidence into a privacy-safe search context.

Include:
- input schema: profile, target_type, score_gap, tried_families, failure_pattern, domain_hypotheses
- output schema: safe_task_description, allowed_clues, blocked_fields, redaction_report
- forbidden data
- examples of safe vs unsafe queries
- trace events: search_redaction_passed, search_redaction_blocked
- tests

Guardrails:
- Never include raw rows, raw target values, filenames, paths, secrets, emails, IDs, or unique entity names.
- If uncertain, block search and explain why.
```

## Stage 1 Prompt 08 — KB Retrieval Strategist Skill

```text
Create a Vixana skill YAML named kb_retrieval_strategist.yaml.

Purpose:
Make Stage 1 query the KB at the right checkpoints with the right context shape, then convert matched cards into tool decisions and executable hypotheses.

Include:
- checkpoints: after profile, before planning, after target miss, before physics, before NN, before export
- context schema
- ranking rules
- stale/low-quality KB filtering
- outputs: kb_query_plan, kb_guidance, kb_hypothesis_candidates
- trace events
- tests

Guardrails:
- Low-performing old memories must not be ranked above current evidence.
- KB is advisory; it never promotes models.
```

---

## Stage 2 Prompt 09 — Validation Strategy Tool

```text
Create a Vixana tool spec named ValidationStrategyTool.

Purpose:
Choose and audit validation strategy before Stage 2 modeling starts.

Include:
- input schema: task_type, n_rows, class_counts, groups, temporal_profile, target_type, duplicate_risk
- output: validation_strategy, splitter, cv_folds, holdout_policy, leakage_warnings
- handling for tiny datasets, imbalance, time ordering, grouped entities, regression
- trace events
- artifact: validation_strategy_report.json
- tests

Guardrails:
- Never random-split temporal data.
- Never allow CV folds with missing minority classes.
- Report when validation score is unreliable.
```

## Stage 2 Prompt 10 — Classical Model Portfolio KB

```text
Create a Vixana KB method card named classical_tabular_portfolio.yaml.

Purpose:
Teach Stage 2 how to select a diverse classical/tabular model portfolio before Stage 3.

Include:
- model families: LightGBM, XGBoost, CatBoost, HistGradientBoosting, RandomForest, ExtraTrees, Logistic/Ridge/ElasticNet, SVM only when appropriate
- family diversity rules
- per-family budget caps
- dataset-size/model compatibility
- default warm-start configs
- skip reasons
- trace events
- tests

Guardrails:
- No single model family may monopolize the run.
- Stage 2 must not stop after 1-2 weak below-target candidates unless target/budget says so.
```

## Stage 2 Prompt 11 — HPO Budget Commander Skill

```text
Create a Vixana skill YAML named hpo_budget_commander.yaml.

Purpose:
Guide Stage 2 HPO so it is stronger but bounded: warm-start trial 0, log-scale parameters, pruning, per-family budgets, and escalation rules.

Include:
- trigger_conditions
- capabilities
- model-specific HPO priorities
- warm-start rules
- when to widen/narrow search
- outputs
- trace events
- tests

Guardrails:
- HPO must never demote keeper.
- Bad invalid parameter combos must be filtered before training.
- Budget must leave room for diverse families.
```

## Stage 2 Prompt 12 — Imbalance And Threshold KB

```text
Create a Vixana KB method card named imbalance_threshold_optimization.yaml.

Purpose:
Teach Stage 2 how to handle class imbalance beyond simple class weights.

Include:
- evidence triggers: class_counts, imbalance_ratio, metric, minority support
- strategies: class_weight, scale_pos_weight, balanced subsampling, threshold tuning, PR-AUC review, calibration
- when not to use SMOTE
- validation requirements
- executable hypotheses
- artifacts
- tests

Guardrails:
- Do not optimize threshold on validation and then report the same validation as unbiased.
- Avoid synthetic sampling on tiny/noisy minority classes unless guarded.
```

## Stage 2 Prompt 13 — Feature Ablation And Selection Tool

```text
Create a Vixana tool spec named FeatureAblationSelectionTool.

Purpose:
Run bounded feature selection and ablation decisions in Stage 2.

Include:
- input schema
- outputs: selected_features, dropped_features, ablation_results, hypotheses
- strategies: permutation importance, tree importance, mutual information, variance/correlation pruning, suspicious-column ablation
- artifact: feature_ablation_report.json
- trace events
- tests

Guardrails:
- Feature selection must be fit inside folds or on train split only.
- Suspicious features require compare-with/without evidence.
- Keep raw baseline.
```

## Stage 2 Prompt 14 — Error Forensics Skill

```text
Create a Vixana skill YAML named error_forensics_analyst.yaml.

Purpose:
After each scored Stage 2 candidate, explain what kind of errors remain and what the next best bounded hypothesis should be.

Include:
- trigger_conditions: candidate_scored
- capabilities: residual analysis, confusion matrix patterns, subgroup error clues, calibration issues, high-error feature segments
- outputs: error_forensics_report, next_hypothesis_hints, stop_or_continue_signal
- trace events
- tests

Guardrails:
- Use aggregate/statistical evidence only.
- Do not leak raw rows into reports.
- Suggested follow-ups must be bounded and testable.
```

## Stage 2 Prompt 15 — Ensemble Promotion Policy Tool

```text
Create a Vixana tool spec named EnsemblePromotionPolicyTool.

Purpose:
Decide when Stage 2 or Stage 3 has compatible trained payloads for safe ensemble evaluation.

Include:
- input schema: candidate payloads, scores, validation predictions, task_type, metric
- output: should_try_ensemble, ensemble_type, required_payloads, skip_reason
- compatible ensembles: weighted average, soft voting, stacking only if validation-safe
- trace events
- artifact: ensemble_policy_report.json
- tests

Guardrails:
- Ensemble can promote only through BestModelKeeper.
- If ensemble scores lower, record trained_not_promoted.
- No stacking leakage.
```

## Stage 2 Prompt 16 — Model Comparison Reporter Tool

```text
Create a Vixana tool spec named ModelComparisonReporterTool.

Purpose:
Standardize comparison artifacts so every trained, skipped, rejected, promoted, or failed candidate is visible.

Include:
- schema for brain_v2_model_comparison.json
- fields: hypothesis_id, stage, model_name, family, feature_strategy, score, accepted_by_keeper, reason, artifact_paths
- sorting rules
- UI summary fields
- trace events
- tests

Guardrails:
- Never hide lower-scoring NN/physics/ensemble/search retries.
- Make “trained but not promoted because score was lower” the standard wording.
```

---

## Stage 3 Prompt 17 — Stage 3 Gatekeeper Skill

```text
Create a Vixana skill YAML named stage_3_gatekeeper.yaml.

Purpose:
Make Stage 3 activation evidence-gated and auditable.

Include:
- trigger_conditions
- required evidence: at least 3 evaluated candidates, below target, plateau/stuck/family-diversity/supervisor escalation
- forbidden triggers
- outputs: stage_3_gate_decision, transition_reason, locked_reason
- trace events
- tests

Guardrails:
- Stage 3 must not trigger at startup or after only 1-2 weak candidates.
- Stage 3 is advanced lab, not a replacement for Stage 2.
```

## Stage 3 Prompt 18 — Protected Neural Lab Skill

```text
Create a Vixana skill YAML named protected_neural_lab.yaml.

Purpose:
Guide Stage 3 protected neural fallback using VixanaTabularNNClassifier/Regressor.

Include:
- trigger_conditions
- required metadata: force_neural, protected_candidate, must_train, source=plateau_stuck_override
- architecture search knobs
- preprocessing requirements
- training budget
- comparison against Stage 2 best
- outputs
- trace events
- tests

Guardrails:
- NN trains only in Stage 3.
- NN cannot demote keeper.
- If score is lower, report trained_not_promoted, not failed.
```

## Stage 3 Prompt 19 — Advanced Tabular Adapter KB

```text
Create a Vixana KB method card named advanced_tabular_adapters.yaml.

Purpose:
Teach Stage 3 when optional advanced adapters may help and how to report availability honestly.

Adapters:
- VixanaTabularNN: always available baseline
- pytorch-tabular: optional
- pytorch-tabnet: optional
- TabPFN: optional, small data only
- AutoGluon Tabular: optional

Include:
- availability checks
- dataset compatibility
- budget rules
- skip reasons
- executable hypotheses
- artifacts: stage_3_adapter_status.json, stage_3_neural_portfolio.json
- tests

Guardrails:
- Missing dependency must not fail run.
- Do not install packages automatically during a run.
- Promote only through keeper.
```

## Stage 3 Prompt 20 — Research-To-Hypothesis Tool

```text
Create a Vixana tool spec named ResearchToExecutableHypothesisTool.

Purpose:
Convert Apify/search results into bounded Stage 3 executable hypotheses.

Include:
- input schema: search leads, search synthesis, score_gap, tried_families, profile, stage_2_results
- output schema: executable_hypotheses, rejected_research_items, safety_report
- mapping examples: mutual information, SHAP interactions, featuretools, TabPFN, TabNet, calibration, threshold tuning
- ranking and cap rules
- trace events
- tests

Guardrails:
- Search suggestions are advisory.
- Top retries: safe mode max 2, aggressive/debug max 4.
- Never execute code from the internet.
- Never mutate keeper directly.
```

## Stage 3 Prompt 21 — Stage 3 Search Agent Skill

```text
Create a Vixana skill YAML named stage_3_search_agent.yaml.

Purpose:
When Stage 3 is active and search is enabled, guide privacy-safe Apify-first research for missing accuracy.

Include:
- trigger_conditions
- query planning workflow
- use cases: data mining relationships, domain features, model family escape, calibration, imbalance, feature synthesis
- outputs: search_query_plan, search_recommendations, search_executable_hypotheses
- provider preference: Apify primary, built-in fallback
- trace events
- tests

Guardrails:
- No raw rows/targets/paths/secrets.
- Search can only suggest bounded experiments.
- Search disabled must be explicit and visible.
```

## Stage 3 Prompt 22 — LLM/Hermes Review Contract

```text
Create a Vixana prompt/skill spec named hermes_stage_3_review_contract.md.

Purpose:
Define exactly what Hermes/LLM review-only guidance may do in Stage 3.

Include:
- allowed inputs: compact profile, tool decisions, score history, model comparison, search synthesis
- forbidden inputs
- output JSON schema: warnings, suggestions, skill_ideas, should_try_nn, should_try_search, should_try_physics, confidence, raw_response
- trace events
- tests

Guardrails:
- Hermes cannot mutate hypotheses, scores, model objects, registry, export, or keeper.
- If unavailable/invalid JSON/timed out, continue normally.
```

## Stage 3 Prompt 23 — Stronger HPO Retry KB

```text
Create a Vixana KB method card named stage_3_stronger_hpo_retry.yaml.

Purpose:
Teach Stage 3 when to spend extra HPO on promising Stage 2 families instead of blindly trying new models.

Include:
- trigger evidence: close-to-target, high variance, promising family, plateau by shallow budget
- retry budget rules
- model-specific HPO expansions
- pruning rules
- expected artifacts
- tests

Guardrails:
- Do not retry every family.
- Do not starve NN/search/ensemble if Stage 3 budget is small.
- Promote only through keeper.
```

## Stage 3 Prompt 24 — Calibration And Uncertainty KB

```text
Create a Vixana KB method card named calibration_uncertainty_strategy.yaml.

Purpose:
Teach Stage 3 when probability calibration, threshold optimization, uncertainty review, or abstention-style diagnostics can improve classification metrics or trust.

Include:
- triggers
- methods: Platt, isotonic, calibrated classifier, threshold sweep, reliability curve
- metric compatibility
- artifacts
- tests

Guardrails:
- Calibration must be validation-safe.
- Do not claim accuracy gain without held-out proof.
- Calibration cannot replace model selection.
```

---

## Cross-Stage Prompt 25 — God Supervisor Agent Skill

```text
Create a Vixana skill YAML named god_supervisor_agent.yaml.

Purpose:
Give the pipeline supervisor a god-view decision policy over Stage 1, Stage 2, and Stage 3.

Include:
- trigger_conditions: every loop boundary, target miss, plateau, budget boundary
- decisions: continue_stage_2, loop_to_stage_1, enter_stage_3, run_search, request_more_hpo, stop_target_met, stop_budget_exhausted
- evidence inputs
- output schema
- trace events
- artifact: god_supervisor_decisions.json
- tests

Guardrails:
- Advisory only.
- Never mutates keeper, models, scores, exports, or registry.
- Decisions must include evidence and reason.
```

## Cross-Stage Prompt 26 — Evidence Ledger Tool

```text
Create a Vixana tool spec named EvidenceLedgerAuditTool.

Purpose:
Make trace.jsonl and stage artifacts prove every important decision in the pipeline.

Include:
- required trace event taxonomy
- JSON-safe serialization rules
- stage-specific events
- candidate events
- search/memory/KB/tool events
- artifact cross-reference rules
- tests

Guardrails:
- Never raw json.dumps numpy/pandas scalars without safe conversion.
- Never log secrets or raw rows.
- Missing trace evidence should be a test failure for important paths.
```

## Cross-Stage Prompt 27 — Project Memory Curator Skill

```text
Create a Vixana skill YAML named project_memory_curator.yaml.

Purpose:
Manage project-scoped memory so agents reuse useful run evidence without inheriting stale/low-performing loops.

Include:
- trigger_conditions
- what to write to SQLite memory
- what to write to Obsidian-style notes
- retrieval ranking rules
- stale memory filters
- low-score memory filters
- outputs
- trace events
- tests

Guardrails:
- Project memory must stay isolated in session container mode.
- Do not rank old low-performing loops above current evidence.
- Do not store secrets or raw rows.
```

## Cross-Stage Prompt 28 — Tool Decision Reporter Tool

```text
Create a Vixana tool spec named ToolDecisionReporterTool.

Purpose:
Write one clear report showing why each skill, KB card, and tool was used or skipped.

Include:
- schema for brain_v2_tool_decisions.json
- fields: capability_name, type, stage, decision, confidence, evidence, expected_gain, skip_reason, artifact_path
- UI summary fields
- trace events
- tests

Guardrails:
- Do not fake usage.
- If a branch/tool is a skeleton, say unsupported_not_trained.
- Keep disabled search explicit.
```

## Cross-Stage Prompt 29 — Report Narrator Skill

```text
Create a Vixana skill YAML named report_narrator.yaml.

Purpose:
Make final reports explain the three-stage reasoning clearly for a user who wants to understand what happened.

Include:
- trigger_conditions: before report/export
- sections: data reasoning, modeling lab, advanced lab, best keeper model, rejected lower candidates, target miss summary, artifacts
- wording rules
- outputs
- tests

Guardrails:
- Do not say a model failed when it trained but was not promoted.
- Do not imply Stage 3 ran if locked.
- Do not hide target repair warnings.
```

## Cross-Stage Prompt 30 — Capability Integration Checklist

```text
Create a Vixana integration checklist for a newly generated skill, KB card, or tool.

Include:
- where the artifact file should live
- how it is discovered by audit_skills/audit_kb/ToolRegistry
- how it maps to executable hypotheses
- which stage can use it
- required trace events
- required tests
- status/results fields if needed
- rollback plan

Guardrails:
- No capability is considered integrated just because the file exists.
- It must be loaded, matched, used/skipped with evidence, traced, and tested.
```
