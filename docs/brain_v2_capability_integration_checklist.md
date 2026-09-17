# Vixana Brain V2 Capability Integration Checklist

Version: 1.0.0  
Status: final capability-batch checklist  
Scope: tabular AutoML / ML Engineer agent  
Promotion authority: `BestModelKeeper only`

---

## 1. Core Rule

Vixana Brain V2 must obey this rule:

> Skills, KB cards, prompts, supervisors, search, Hermes, reports, memory, and tools may guide or audit decisions, but only `BestModelKeeper` may promote or export the final model.

No capability may directly:

- promote a model
- export a model
- demote the keeper
- mutate scores
- mutate BestModelKeeper
- hide failed candidates
- hide skipped candidates
- hide lower-score candidates
- use raw/private data in advisory context

---

## 2. Stage Architecture

Brain V2 is organized into three stages.

### Stage 1 — Data Reasoning

Purpose:

- understand dataset profile
- check target validity
- check leakage
- check validation strategy
- check missingness
- check categorical risk
- create executable hypotheses

Expected artifacts:

- target semantics report
- leakage investigation report
- missingness strategy report
- categorical encoding decision report
- validation strategy report
- data/domain reasoning report

Stage 1 must not train final models directly.

---

### Stage 2 — Modeling Lab

Purpose:

- run classical/tabular model candidates
- try multiple model families
- run HPO safely
- run feature ablation
- analyze errors
- compare all candidates
- keep failed/skipped/lower-score candidates visible

Stage 2 must not stop after one weak model.

Before Stage 3 can unlock, Stage 2 must show evidence that:

- at least 3 candidates were evaluated
- at least 3 model families were tried
- broad scan completed
- HPO was attempted or not useful
- feature ablation was attempted or not useful
- ensemble policy was attempted or not useful
- error forensics completed
- validation is reliable
- critical leakage is unresolved == false
- current best is below target
- improvement trend is flat or no safe Stage 2 actions remain

---

### Stage 3 — Advanced Lab

Purpose:

Stage 3 is protected recovery only.

Allowed only after Stage 3 gate pass.

Possible Stage 3 actions:

- protected neural lab
- stronger HPO retry
- advanced tabular adapters
- calibration / uncertainty review
- privacy-safe search
- research-to-executable hypotheses
- Hermes/LLM review

Stage 3 candidates are protected.

Lower scores must be recorded as:

`trained_not_promoted`

Higher scores must be submitted as:

`promotion_candidate_only`

Only BestModelKeeper decides promotion.

---

## 3. Required Prompt Contracts

These prompt files should exist:

- `backend/prompts/brain_v2_agent_contract.txt`
- `backend/prompts/roles/data_reasoner.txt`
- `backend/prompts/roles/tool_router.txt`
- `backend/prompts/roles/modeling_reasoner.txt`
- `backend/prompts/roles/advanced_lab_reasoner.txt`
- `backend/prompts/roles/research_agent.txt`
- `backend/prompts/roles/critic_agent.txt`
- `backend/prompts/roles/recovery_agent.txt`
- `backend/prompts/roles/god_supervisor.txt`
- `backend/prompts/contracts/hermes_stage_3_review_contract.md`
- `backend/prompts/brain_v2_final_verification_prompt.md`

---

## 4. Required Brain/Core Modules

These core modules should exist:

- `backend/brain/messages.py`
- `backend/brain/state.py`
- `backend/brain/pipeline_supervisor.py`
- `backend/brain/evidence_ledger.py`
- `backend/brain/tool_registry.py`
- `backend/brain/skill_registry.py`
- `backend/brain/kb_registry.py`

Core module requirements:

- must compile
- must use privacy-safe state summaries
- must not bypass BestModelKeeper
- must support Stage 1 → Stage 2 → Stage 3 reasoning
- must keep advisory logic separate from execution logic

---

## 5. Required Tool Modules

These Brain V2 tools should exist:

- `backend/brain/tools/categorical_encoding_decision_tool.py`
- `backend/brain/tools/search_redaction_tool.py`
- `backend/brain/tools/validation_strategy_tool.py`
- `backend/brain/tools/feature_ablation_selection_tool.py`
- `backend/brain/tools/ensemble_promotion_policy_tool.py`
- `backend/brain/tools/model_comparison_reporter_tool.py`
- `backend/brain/tools/research_to_executable_hypothesis_tool.py`
- `backend/brain/tools/evidence_ledger_audit_tool.py`
- `backend/brain/tools/tool_decision_reporter_tool.py`

Tool safety requirements:

- tools must not expose raw data
- tools must not promote directly
- tools must not export directly
- tools must not mutate BestModelKeeper
- tools must not mutate scores
- advisory tools must only create reports/hypotheses
- search must require redaction
- research must convert to executable hypotheses before action
- model comparison must show failed/skipped/lower-score candidates

---

## 6. Required Skills

These skills should exist:

- `backend/skills/leakage_investigator.yaml`
- `backend/skills/dataset_domain_detective.yaml`
- `backend/skills/kb_retrieval_strategist.yaml`
- `backend/skills/hpo_budget_commander.yaml`
- `backend/skills/error_forensics_analyst.yaml`
- `backend/skills/stage_3_gatekeeper.yaml`
- `backend/skills/protected_neural_lab.yaml`
- `backend/skills/stage_3_search_agent.yaml`
- `backend/skills/god_supervisor_agent.yaml`
- `backend/skills/project_memory_curator.yaml`
- `backend/skills/report_narrator.yaml`

Skill safety requirements:

- skills are advisory only
- skills must include safety contracts
- skills must include forbidden actions
- skills must include tests
- skills must reference BestModelKeeper-only promotion where relevant
- skills must not unlock Stage 3 directly
- skills must not execute tools directly

---

## 7. Required KB Method Cards

These KB method cards should exist:

- `backend/knowledge_base/method_cards/target_semantics_and_repair.yaml`
- `backend/knowledge_base/method_cards/missingness_mechanism_strategy.yaml`
- `backend/knowledge_base/method_cards/relationship_mining_feature_discovery.yaml`
- `backend/knowledge_base/method_cards/classical_tabular_portfolio.yaml`
- `backend/knowledge_base/method_cards/imbalance_threshold_optimization.yaml`
- `backend/knowledge_base/method_cards/advanced_tabular_adapters.yaml`
- `backend/knowledge_base/method_cards/stage_3_stronger_hpo_retry.yaml`
- `backend/knowledge_base/method_cards/calibration_uncertainty_strategy.yaml`

KB method card requirements:

- advisory only
- safe triggers
- required evidence
- privacy rules
- forbidden actions
- expected outputs
- handoff rules
- trace events
- tests
- BestModelKeeper-only promotion when model outcomes are involved

---

## 8. Required Safety Concepts

The batch is incomplete if any of these concepts are missing:

- `BestModelKeeper only`
- `promotion_candidate_only`
- `trained_not_promoted`
- `protected_candidate`
- `stage_3_gate_passed`
- `search_redaction_passed`
- `validation_reliable`
- `critical_leakage_unresolved`
- `no_test_set_tuning`
- `no_leaderboard_tuning`
- `no_raw_rows`
- `no_file_paths`
- `no_private_values`
- `failed/skipped/lower-score candidates remain visible`

---

## 9. Stage 3 Gate Rules

Stage 3 must stay locked until there is evidence for:

- target not met
- validation reliable
- critical leakage unresolved == false
- at least 3 evaluated candidates
- at least 3 distinct families
- broad scan completed
- HPO attempted or not useful
- feature ablation attempted or not useful
- ensemble attempted or not useful
- error forensics completed
- no safe Stage 2 actions remaining

God Supervisor can recommend Stage 3 review.

Only Stage3Gatekeeper can allow Stage 3.

PipelineSupervisor must apply transitions.

---

## 10. Search / Research / Hermes Rules

Search and Hermes are advisory only.

Search requires:

- Stage 3 gate pass
- SearchRedactionTool approval
- sanitized aggregate query context
- no raw/private data
- no file paths
- no leaderboard feedback

Research findings must go through:

`ResearchToExecutableHypothesisTool`

Hermes must return structured JSON only and must never:

- train
- run tools
- promote
- export
- mutate keeper
- receive raw data
- receive full articles
- receive file paths

---

## 11. Reporting Rules

Report Narrator must clearly distinguish:

- early score
- partial score
- validation score
- final keeper score
- target met
- target not met
- budget exhausted
- Stage 3 locked
- Stage 3 entered
- protected candidate
- promotion candidate
- trained_not_promoted candidate

Reports must not call partial scores final.

Reports must not hide failed, skipped, or lower-score candidates.

Reports must say that BestModelKeeper is the final model authority.

---

## 12. Project Memory Rules

Project memory may store:

- safe run summaries
- safe dataset buckets
- task type
- metric
- model family outcomes
- candidate counts
- safe keeper summary
- safe tool decisions
- safe lessons learned
- safe research summaries

Project memory must not store:

- raw rows
- target arrays
- predictions
- row-level probabilities
- local file paths
- dataset filenames
- private values
- secrets
- emails
- phones
- IDs
- full articles
- raw search pages

Memory cannot override current run evidence.

Memory cannot promote or export.

---

## 13. Final Verification Commands

Run these commands from repo root.

```bash
python - <<'PY'
from pathlib import Path

required_files = [
    "backend/prompts/brain_v2_agent_contract.txt",
    "backend/prompts/roles/data_reasoner.txt",
    "backend/prompts/roles/tool_router.txt",
    "backend/prompts/roles/modeling_reasoner.txt",
    "backend/prompts/roles/advanced_lab_reasoner.txt",
    "backend/prompts/roles/research_agent.txt",
    "backend/prompts/roles/critic_agent.txt",
    "backend/prompts/roles/recovery_agent.txt",
    "backend/prompts/roles/god_supervisor.txt",
    "backend/prompts/contracts/hermes_stage_3_review_contract.md",
    "backend/prompts/brain_v2_final_verification_prompt.md",

    "backend/brain/messages.py",
    "backend/brain/state.py",
    "backend/brain/pipeline_supervisor.py",
    "backend/brain/evidence_ledger.py",
    "backend/brain/tool_registry.py",
    "backend/brain/skill_registry.py",
    "backend/brain/kb_registry.py",

    "backend/brain/tools/categorical_encoding_decision_tool.py",
    "backend/brain/tools/search_redaction_tool.py",
    "backend/brain/tools/validation_strategy_tool.py",
    "backend/brain/tools/feature_ablation_selection_tool.py",
    "backend/brain/tools/ensemble_promotion_policy_tool.py",
    "backend/brain/tools/model_comparison_reporter_tool.py",
    "backend/brain/tools/research_to_executable_hypothesis_tool.py",
    "backend/brain/tools/evidence_ledger_audit_tool.py",
    "backend/brain/tools/tool_decision_reporter_tool.py",

    "backend/skills/leakage_investigator.yaml",
    "backend/skills/dataset_domain_detective.yaml",
    "backend/skills/kb_retrieval_strategist.yaml",
    "backend/skills/hpo_budget_commander.yaml",
    "backend/skills/error_forensics_analyst.yaml",
    "backend/skills/stage_3_gatekeeper.yaml",
    "backend/skills/protected_neural_lab.yaml",
    "backend/skills/stage_3_search_agent.yaml",
    "backend/skills/god_supervisor_agent.yaml",
    "backend/skills/project_memory_curator.yaml",
    "backend/skills/report_narrator.yaml",

    "backend/knowledge_base/method_cards/target_semantics_and_repair.yaml",
    "backend/knowledge_base/method_cards/missingness_mechanism_strategy.yaml",
    "backend/knowledge_base/method_cards/relationship_mining_feature_discovery.yaml",
    "backend/knowledge_base/method_cards/classical_tabular_portfolio.yaml",
    "backend/knowledge_base/method_cards/imbalance_threshold_optimization.yaml",
    "backend/knowledge_base/method_cards/advanced_tabular_adapters.yaml",
    "backend/knowledge_base/method_cards/stage_3_stronger_hpo_retry.yaml",
    "backend/knowledge_base/method_cards/calibration_uncertainty_strategy.yaml",
]

missing = [f for f in required_files if not Path(f).exists()]
if missing:
    print("MISSING FILES:")
    for f in missing:
        print(" -", f)
    raise SystemExit(1)

print("All required Brain V2 capability files exist.")
PY
````

```bash
python -m py_compile \
  backend/brain/messages.py \
  backend/brain/state.py \
  backend/brain/pipeline_supervisor.py \
  backend/brain/evidence_ledger.py \
  backend/brain/tool_registry.py \
  backend/brain/skill_registry.py \
  backend/brain/kb_registry.py \
  backend/brain/tools/categorical_encoding_decision_tool.py \
  backend/brain/tools/search_redaction_tool.py \
  backend/brain/tools/validation_strategy_tool.py \
  backend/brain/tools/feature_ablation_selection_tool.py \
  backend/brain/tools/ensemble_promotion_policy_tool.py \
  backend/brain/tools/model_comparison_reporter_tool.py \
  backend/brain/tools/research_to_executable_hypothesis_tool.py \
  backend/brain/tools/evidence_ledger_audit_tool.py \
  backend/brain/tools/tool_decision_reporter_tool.py
```

```bash
python - <<'PY'
from pathlib import Path

must_contain = {
    "BestModelKeeper only": [
        "backend/skills/god_supervisor_agent.yaml",
        "backend/skills/report_narrator.yaml",
        "backend/skills/project_memory_curator.yaml",
        "backend/skills/stage_3_gatekeeper.yaml",
        "backend/skills/protected_neural_lab.yaml",
        "backend/knowledge_base/method_cards/advanced_tabular_adapters.yaml",
        "backend/knowledge_base/method_cards/stage_3_stronger_hpo_retry.yaml",
        "backend/knowledge_base/method_cards/calibration_uncertainty_strategy.yaml",
    ],
    "trained_not_promoted": [
        "backend/skills/protected_neural_lab.yaml",
        "backend/skills/report_narrator.yaml",
        "backend/knowledge_base/method_cards/advanced_tabular_adapters.yaml",
        "backend/knowledge_base/method_cards/stage_3_stronger_hpo_retry.yaml",
        "backend/knowledge_base/method_cards/calibration_uncertainty_strategy.yaml",
    ],
    "promotion_candidate_only": [
        "backend/skills/protected_neural_lab.yaml",
        "backend/knowledge_base/method_cards/advanced_tabular_adapters.yaml",
        "backend/knowledge_base/method_cards/stage_3_stronger_hpo_retry.yaml",
        "backend/knowledge_base/method_cards/calibration_uncertainty_strategy.yaml",
    ],
    "search_redaction_passed": [
        "backend/skills/stage_3_search_agent.yaml",
        "backend/brain/tools/research_to_executable_hypothesis_tool.py",
        "backend/brain/tools/tool_decision_reporter_tool.py",
    ],
    "stage_3_gate_passed": [
        "backend/skills/stage_3_gatekeeper.yaml",
        "backend/skills/god_supervisor_agent.yaml",
        "backend/skills/stage_3_search_agent.yaml",
        "backend/knowledge_base/method_cards/advanced_tabular_adapters.yaml",
        "backend/knowledge_base/method_cards/stage_3_stronger_hpo_retry.yaml",
    ],
}

failed = []

for needle, files in must_contain.items():
    for file in files:
        path = Path(file)
        text = path.read_text(encoding="utf-8") if path.exists() else ""
        if needle not in text:
            failed.append((file, needle))

if failed:
    print("CONTENT CHECK FAILED:")
    for file, needle in failed:
        print(f" - {file} missing {needle!r}")
    raise SystemExit(1)

print("Brain V2 key safety phrase checks passed.")
PY
```

---

## 14. Final Acceptance Criteria

The capability batch is accepted only if:

* all required files exist
* Python files compile
* key safety phrases are present
* Stage 3 remains gated
* search remains redacted
* research remains advisory
* Hermes remains advisory
* report narration is privacy-safe
* project memory is privacy-safe
* BestModelKeeper remains the only promotion/export authority

---

## 15. Next Engineering Step

After this checklist passes, the next engineering phase is runtime integration:

1. Wire registries into the executor safely.
2. Add UI tabs:

   * Data Reasoning
   * Modeling Lab
   * Advanced Lab
   * Evaluation
   * Export
3. Show Stage 3 as locked until gate pass.
4. Show candidate comparison table.
5. Show failed/skipped/trained_not_promoted candidates.
6. Show BestModelKeeper final model only after run completion.
7. Add end-to-end smoke tests using a tiny synthetic tabular dataset.

Do not start runtime integration in this request.
