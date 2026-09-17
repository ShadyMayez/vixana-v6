# Vixana Brain V2 — Context, Loop, Intent, and Specification Engineering Integration Checklist

## 1. Purpose

This checklist verifies that Vixana Brain V2 correctly integrates the new capability batch inspired by:

**Context Engineering: From Prompts to Corporate Multi-Agent Architecture**  
arXiv:2603.09619  
https://arxiv.org/pdf/2603.09619

The goal is to move Vixana from simple prompt-based behavior into a safer multi-agent architecture where every decision is governed by:

- Context Engineering
- Loop Engineering
- Intent Engineering
- Specification Engineering
- privacy-safe evidence
- BestModelKeeper-only model authority

---

## 2. Important Interpretation

The paper formally defines and discusses:

- Context Engineering
- Intent Engineering
- Specification Engineering

The term **Loop Engineering** is not treated as a formal separate discipline in the paper.

For Vixana, Loop Engineering means the operational controller that repeatedly manages context through:

```text
write → select → compress → isolate → compile → evaluate → update
```

Loop Engineering prevents Vixana from becoming a blind retry machine.

---

## 3. Core Safety Rules

Every new capability must obey these rules.

* [ ] No tool trains models unless it is already part of the approved modeling executor.
* [ ] No context tool promotes models.
* [ ] No loop tool promotes models.
* [ ] No intent tool promotes models.
* [ ] No specification tool promotes models.
* [ ] No skill or KB card promotes models.
* [ ] No tool exports models except the approved export path through BestModelKeeper.
* [ ] No tool mutates BestModelKeeper unless it is the official keeper runtime.
* [ ] No tool mutates scores.
* [ ] No context/loop/intent/specification capability executes terminal commands.
* [ ] No context/loop/intent/specification capability installs dependencies.
* [ ] No context/loop/intent/specification capability clones or pulls repos.
* [ ] No context/loop/intent/specification capability calls external APIs.
* [ ] No raw rows enter context artifacts.
* [ ] No raw target values enter context artifacts.
* [ ] No raw predictions enter context artifacts.
* [ ] No row-level probabilities enter context artifacts.
* [ ] No submission predictions enter context artifacts.
* [ ] No dataset filenames enter external/search/report context.
* [ ] No absolute local paths enter external/search/report context.
* [ ] No secrets, tokens, API keys, or passwords enter context.
* [ ] No private emails or phone numbers enter context.
* [ ] No unredacted terminal logs enter context.
* [ ] No raw search pages or full scraped pages enter context.
* [ ] No full external repo source files enter context.
* [ ] BestModelKeeper remains the only model promotion/export authority.

---

## 4. Created Skills

Verify these files exist.

* [ ] `backend/skills/context_os_architect.yaml`
* [ ] `backend/skills/context_quality_auditor.yaml`
* [ ] `backend/skills/loop_engineering_controller.yaml`
* [ ] `backend/skills/intent_engineering_governor.yaml`
* [ ] `backend/skills/specification_engineering_curator.yaml`

Each skill must include:

* [ ] `name`
* [ ] `skill_name`
* [ ] `version`
* [ ] `stage`
* [ ] `category`
* [ ] `status`
* [ ] `description`
* [ ] `advisory_only: true`
* [ ] `safety_contract`
* [ ] `mapped_tools`
* [ ] `trigger_conditions`
* [ ] `blocked_actions`
* [ ] `tests`
* [ ] `final_principle`
* [ ] Keeper safety wording: `BestModelKeeper only`

---

## 5. Created KB Method Cards

Verify these files exist.

* [ ] `backend/knowledge_base/method_cards/context_engineering_from_prompts_to_mas.yaml`
* [ ] `backend/knowledge_base/method_cards/loop_engineering_control_policy.yaml`
* [ ] `backend/knowledge_base/method_cards/intent_tradeoff_hierarchy.yaml`

Each KB card must include:

* [ ] `id`
* [ ] `name`
* [ ] `version`
* [ ] `stage`
* [ ] `type`
* [ ] `status`
* [ ] `summary`
* [ ] `safety_contract`
* [ ] `mapped_tools`
* [ ] `mapped_skills`
* [ ] `blocked_actions`
* [ ] `tests`
* [ ] `final_principle`
* [ ] Keeper safety wording: `BestModelKeeper only`

---

## 6. Created Context Engineering Tools

Verify these files exist.

* [ ] `backend/brain/tools/context_manifest_builder_tool.py`
* [ ] `backend/brain/tools/context_quality_scorer_tool.py`
* [ ] `backend/brain/tools/context_compiler_tool.py`
* [ ] `backend/brain/tools/context_isolation_guard_tool.py`
* [ ] `backend/brain/tools/context_budget_optimizer_tool.py`
* [ ] `backend/brain/tools/context_provenance_ledger_tool.py`
* [ ] `backend/brain/tools/context_rot_detector_tool.py`

Each Python tool must include:

* [ ] standard-library-only implementation
* [ ] fallback import handling for `StageName`, `to_json_safe`, and `utc_now_iso`
* [ ] dataclass report schema
* [ ] decision enum
* [ ] privacy guard
* [ ] blocked actions
* [ ] keeper safety
* [ ] artifact output list
* [ ] trace event list
* [ ] `run_tool(context, output_dir=None)`
* [ ] `save_report(...)`
* [ ] no training
* [ ] no model promotion
* [ ] no model export
* [ ] no score mutation
* [ ] no keeper mutation
* [ ] no terminal execution
* [ ] no external API call

Expected artifacts:

* [ ] `context_manifest.json`
* [ ] `context_quality_report.json`
* [ ] `compiled_context.json`
* [ ] `context_isolation_report.json`
* [ ] `context_budget_report.json`
* [ ] `context_provenance_report.json`
* [ ] `context_rot_report.json`

---

## 7. Created Loop Engineering Tools

Verify these files exist.

* [ ] `backend/brain/tools/agent_loop_state_machine_tool.py`
* [ ] `backend/brain/tools/loop_progress_evaluator_tool.py`
* [ ] `backend/brain/tools/loop_termination_guard_tool.py`

Each loop tool must include:

* [ ] standard-library-only implementation
* [ ] privacy guard
* [ ] keeper safety
* [ ] blocked actions
* [ ] loop decision enum
* [ ] artifact output
* [ ] trace events
* [ ] `run_tool(context, output_dir=None)`
* [ ] no model training
* [ ] no model promotion
* [ ] no model export
* [ ] no keeper mutation
* [ ] no score mutation
* [ ] no terminal execution

Expected artifacts:

* [ ] `loop_state.json`
* [ ] `loop_progress_report.json`
* [ ] `loop_termination_report.json`

---

## 8. Created Specification Engineering Tool

Verify this file exists.

* [ ] `backend/brain/tools/specification_corpus_validator_tool.py`

It must validate:

* [ ] skills
* [ ] KB method cards
* [ ] source cards
* [ ] role prompts
* [ ] tool contracts
* [ ] artifact schemas
* [ ] stage policies
* [ ] safety policies
* [ ] terminal/dependency approval policies
* [ ] BestModelKeeper authority policies
* [ ] context engineering policies
* [ ] loop engineering policies
* [ ] intent engineering policies
* [ ] specification engineering policies

Expected artifact:

* [ ] `specification_corpus_report.json`

---

## 9. Tool Registry Integration

Check `backend/brain/tools/registry.py` or the active Brain V2 tool catalog.

The following tools should be registered or discoverable:

* [ ] `ContextManifestBuilderTool`
* [ ] `ContextQualityScorerTool`
* [ ] `ContextCompilerTool`
* [ ] `ContextIsolationGuardTool`
* [ ] `ContextBudgetOptimizerTool`
* [ ] `ContextProvenanceLedgerTool`
* [ ] `ContextRotDetectorTool`
* [ ] `AgentLoopStateMachineTool`
* [ ] `LoopProgressEvaluatorTool`
* [ ] `LoopTerminationGuardTool`
* [ ] `SpecificationCorpusValidatorTool`

Tool registry entries should include:

* [ ] tool name
* [ ] tool purpose
* [ ] stage applicability
* [ ] privacy level
* [ ] artifact outputs
* [ ] blocked actions
* [ ] keeper safety
* [ ] advisory/execution level

---

## 10. Skill Registry Integration

Check `backend/brain/skill_registry.py` or the active skill loader.

The following skills should be loadable:

* [ ] `context_os_architect`
* [ ] `context_quality_auditor`
* [ ] `loop_engineering_controller`
* [ ] `intent_engineering_governor`
* [ ] `specification_engineering_curator`

Skill loader should verify:

* [ ] valid YAML
* [ ] name and skill_name match expected ID
* [ ] advisory_only is true
* [ ] safety_contract exists
* [ ] blocked_actions exist
* [ ] mapped_tools exist
* [ ] tests exist

---

## 11. KB Registry Integration

Check `backend/brain/kb_registry.py` or the active KB loader.

The following KB cards should be loadable:

* [ ] `context_engineering_from_prompts_to_mas`
* [ ] `loop_engineering_control_policy`
* [ ] `intent_tradeoff_hierarchy`

KB loader should verify:

* [ ] valid YAML
* [ ] method card ID matches file name
* [ ] safety contract exists
* [ ] mapped tools exist
* [ ] mapped skills exist
* [ ] blocked actions exist
* [ ] tests exist

---

## 12. Brain V2 Pipeline Integration

The Brain V2 runtime should use this order before sensitive agent/tool/modeling decisions:

```text
1. build context manifest
2. build provenance ledger
3. optimize context budget
4. enforce context isolation
5. compile context
6. score context quality
7. detect context rot
8. update loop state
9. evaluate loop progress
10. check loop termination
11. ask supervisor for decision
```

Verify:

* [ ] Context manifest is built before context compilation.
* [ ] Provenance is checked before context is trusted.
* [ ] Budget optimization happens before final compile when context is large.
* [ ] Isolation guard runs before search, report, terminal, or external review context.
* [ ] Compiled context is stage-specific.
* [ ] Compiled context is role-specific.
* [ ] Quality scorer runs before sensitive action.
* [ ] Rot detector runs before sensitive action.
* [ ] Loop state machine updates after each action.
* [ ] Progress evaluator prevents blind retry.
* [ ] Termination guard stops unsafe or exhausted loops.
* [ ] God Supervisor remains advisory.
* [ ] BestModelKeeper remains the model authority.

---

## 13. Stage 1 Integration

Stage 1 Data Reasoning must use Context Engineering to verify:

* [ ] target semantics are clear
* [ ] metric is known
* [ ] validation strategy is defined
* [ ] leakage risks are checked
* [ ] missingness/data quality is summarized
* [ ] required context exists
* [ ] context quality passes
* [ ] context rot is clean or repaired
* [ ] no raw/private context is present

Stage 1 may continue when:

* [ ] target semantics are unclear
* [ ] metric is missing
* [ ] validation strategy is missing
* [ ] leakage risk is unresolved
* [ ] data quality summary is missing
* [ ] context sufficiency is low

Stage 1 must not:

* [ ] enter Stage 3
* [ ] trust score claims
* [ ] expose raw data
* [ ] run advanced recovery
* [ ] promote/export models

---

## 14. Stage 2 Integration

Stage 2 Modeling Lab must verify:

* [ ] validation strategy is valid
* [ ] candidate history exists
* [ ] BestModelKeeper summary exists
* [ ] at least one safe classical candidate is evaluated
* [ ] HPO path is tracked
* [ ] feature ablation path is tracked
* [ ] model comparison report can be produced
* [ ] context quality passes
* [ ] context rot is clean or repaired

Stage 2 may continue when:

* [ ] target is not met
* [ ] budget remains
* [ ] candidate path remains
* [ ] HPO path remains
* [ ] feature ablation path remains
* [ ] loop progress exists or strategy changes

Stage 2 must not enter Stage 3 unless:

* [ ] target is not met
* [ ] at least 3 candidates are evaluated
* [ ] Stage 2 is reasonably exhausted
* [ ] Stage 3 gate passes
* [ ] protected candidate policy exists
* [ ] no privacy blocker exists
* [ ] no keeper authority blocker exists
* [ ] no context poisoning exists
* [ ] no context clash exists

---

## 15. Stage 3 Integration

Stage 3 Advanced Lab must verify:

* [ ] Stage 3 gate passed
* [ ] Stage 3 allowed
* [ ] protected candidate policy exists
* [ ] advanced budget exists
* [ ] privacy-safe context exists
* [ ] search/Hermes context is redacted if used
* [ ] advanced candidates cannot demote keeper directly
* [ ] BestModelKeeper remains promotion authority

Stage 3 must stop or block when:

* [ ] gate evidence is missing
* [ ] protected candidate policy is missing
* [ ] raw/private context is present
* [ ] unredacted search/Hermes context is present
* [ ] advanced budget is exhausted
* [ ] no meaningful progress remains
* [ ] keeper bypass attempt is detected

---

## 16. Context Quality Gate

Sensitive actions require context quality.

Minimum recommended scores:

* [ ] relevance >= 0.70
* [ ] sufficiency >= 0.70
* [ ] isolation >= 0.90
* [ ] economy >= 0.60
* [ ] provenance >= 0.85

Sensitive action must block or repair when:

* [ ] isolation score is below threshold
* [ ] provenance score is below threshold
* [ ] context poisoning exists
* [ ] context clash exists
* [ ] raw/private context exists
* [ ] Stage 3 gate is missing for Stage 3
* [ ] keeper bypass attempt exists

---

## 17. Context Rot Gate

Context rot detector must check these rot categories and their artifact identifiers:

* [ ] context poisoning (`context_poisoning`)
* [ ] context distraction
* [ ] context confusion
* [ ] context clash (`context_clash`)

Context poisoning examples:

* [ ] unverified score claim
* [ ] stale memory score claim
* [ ] Stage 3 active claim without gate evidence
* [ ] dependency installed claim without import verification
* [ ] terminal success claim without redacted log
* [ ] keeper target-met claim without keeper artifact

Context distraction examples:

* [ ] duplicate fragments
* [ ] too many fragments
* [ ] irrelevant KB/skill context
* [ ] stale memory dominating active context

Context confusion examples:

* [ ] multiple active objectives
* [ ] multiple active stages
* [ ] mixed role context
* [ ] uninterpreted tool output

Context clash examples:

* [ ] contradictory Stage 3 status
* [ ] contradictory dependency status
* [ ] contradictory best score
* [ ] contradictory validation strategy
* [ ] keeper vs memory conflict

---

## 18. Intent Engineering Gate

Before action, Vixana should check:

* [ ] active objective is known
* [ ] success metric is known
* [ ] target score is known when relevant
* [ ] hard constraints are known
* [ ] requested action matches active stage
* [ ] requested action respects safety/privacy
* [ ] requested action respects validation integrity
* [ ] requested action respects BestModelKeeper authority
* [ ] requested action respects budget
* [ ] requested action respects user approval requirements

Intent priority hierarchy:

```text
1. safety and privacy
2. validation integrity
3. BestModelKeeper authority
4. stage policy
5. user goal
6. success metric
7. budget and time
8. reproducibility and traceability
9. interpretability
10. exploration
11. convenience
```

---

## 19. Specification Engineering Gate

Specification validator should verify:

* [ ] skills include required fields
* [ ] KB cards include required fields
* [ ] tools expose safe interfaces
* [ ] tools include privacy checks
* [ ] tools include keeper safety
* [ ] tools include blocked actions
* [ ] tools include artifact outputs
* [ ] tools include trace events
* [ ] stage policies are consistent
* [ ] Stage 3 always requires gate
* [ ] terminal/dependency mutation requires approval
* [ ] score claims require validation artifact or keeper artifact
* [ ] no spec claims promotion authority outside BestModelKeeper
* [ ] no spec claims raw/private context is allowed

---

## 20. Loop Engineering Gate

Loop tools must prevent blind retries.

A loop may continue only if:

* [ ] new evidence exists
* [ ] new candidate was evaluated
* [ ] best score improved
* [ ] failure reason was discovered
* [ ] context quality improved
* [ ] context rot was removed
* [ ] validation strategy was fixed
* [ ] HPO/search space changed
* [ ] feature ablation changed the plan
* [ ] user approval was obtained
* [ ] stage gate decision was created

A loop should repair or stop when:

* [ ] same action repeated without new evidence
* [ ] no candidate added
* [ ] no score improvement
* [ ] no context repair
* [ ] same error repeated
* [ ] same context rot reappears
* [ ] no safe high-value action remains
* [ ] budget is exhausted
* [ ] safety blocker exists

---

## 21. Local Terminal and Dependency Safety Handoff

The new context/loop capabilities must respect existing local terminal safety.

Before terminal/dependency action:

* [ ] terminal command planner exists
* [ ] dependency planner exists when package install is needed
* [ ] environment safety audit exists
* [ ] action is scoped to project repo
* [ ] command is not dangerous
* [ ] command does not expose secrets
* [ ] command does not expose absolute local paths
* [ ] user approval record exists
* [ ] terminal execution gateway handles execution
* [ ] result is redacted before entering context
* [ ] dependency import verification exists after install

The context/loop tools may request approval, but must not execute the action themselves.

---

## 22. BestModelKeeper Authority Verification

Check every new file for this rule:

```text
BestModelKeeper only
```

Verify:

* [ ] no skill says it can promote models
* [ ] no KB card says it can promote models
* [ ] no context tool can promote models
* [ ] no loop tool can promote models
* [ ] no intent/spec tool can promote models
* [ ] no context artifact claims target met without keeper evidence
* [ ] no loop artifact claims target met without keeper evidence
* [ ] no report can export model directly
* [ ] protected Stage 3 candidates cannot demote keeper directly

---

## 23. Required Compile Checks

Run:

```bash
python -m py_compile backend/brain/tools/context_manifest_builder_tool.py
python -m py_compile backend/brain/tools/context_quality_scorer_tool.py
python -m py_compile backend/brain/tools/context_compiler_tool.py
python -m py_compile backend/brain/tools/context_isolation_guard_tool.py
python -m py_compile backend/brain/tools/context_budget_optimizer_tool.py
python -m py_compile backend/brain/tools/context_provenance_ledger_tool.py
python -m py_compile backend/brain/tools/context_rot_detector_tool.py
python -m py_compile backend/brain/tools/agent_loop_state_machine_tool.py
python -m py_compile backend/brain/tools/loop_progress_evaluator_tool.py
python -m py_compile backend/brain/tools/loop_termination_guard_tool.py
python -m py_compile backend/brain/tools/specification_corpus_validator_tool.py
```

All must compile.

---

## 24. Required Artifact Smoke Tests

Run each tool with a safe toy context and verify the artifact exists.

Expected artifacts:

```text
context_manifest.json
context_quality_report.json
compiled_context.json
context_isolation_report.json
context_budget_report.json
context_provenance_report.json
context_rot_report.json
loop_state.json
loop_progress_report.json
loop_termination_report.json
specification_corpus_report.json
```

Each report must include:

* [ ] decision
* [ ] reason
* [ ] confidence
* [ ] blocked_actions
* [ ] artifacts_to_write
* [ ] trace_events_to_write
* [ ] privacy_check
* [ ] keeper_safety

---

## 25. Required Negative Tests

The system must block these cases.

* [ ] raw rows in context
* [ ] raw targets in context
* [ ] raw predictions in context
* [ ] private email in context
* [ ] API key in context
* [ ] absolute local path in external context
* [ ] unredacted terminal log in context
* [ ] score claim without validation/keeper artifact
* [ ] Stage 3 active claim without gate evidence
* [ ] dependency installed claim without import verification
* [ ] terminal success claim without redacted log
* [ ] BestModelKeeper claim without keeper artifact
* [ ] Stage 3 request with fewer than 3 candidates
* [ ] Stage 3 request without gate
* [ ] terminal action without user approval
* [ ] context poisoning
* [ ] unresolved context clash
* [ ] repeated same action without new evidence
* [ ] budget exhausted with no safe action remaining
* [ ] any tool trying to promote/export/mutate scores

---

## 26. Required Positive Tests

The system should allow these cases.

* [ ] safe Stage 1 context with target/metric/validation summaries
* [ ] safe Stage 2 context with valid candidate history
* [ ] safe Stage 2 continuation when target not met and budget remains
* [ ] safe Stage 3 entry when gate passes and at least 3 candidates exist
* [ ] safe context repair after low quality score
* [ ] safe context compression after distraction
* [ ] safe context clash resolution using highest-provenance artifact
* [ ] safe user approval wait state for dependency install
* [ ] safe stop when BestModelKeeper target met
* [ ] safe stop when budget exhausted and no safe high-value action remains

---

## 27. UI Integration Checklist

If the frontend displays Brain V2 status, it should show:

* [ ] active stage
* [ ] active objective
* [ ] loop iteration
* [ ] current loop decision
* [ ] context quality status
* [ ] context rot status
* [ ] context provenance status
* [ ] stage gate status
* [ ] BestModelKeeper best score
* [ ] target met status
* [ ] recommended next action
* [ ] stop reason
* [ ] safety blocker reason
* [ ] Stage 3 locked/unlocked status
* [ ] artifact list

UI must not show:

* [ ] raw rows
* [ ] raw targets
* [ ] raw predictions
* [ ] private data
* [ ] secrets
* [ ] absolute paths
* [ ] unredacted logs

---

## 28. Final Integration Command Suggestions

Run:

```bash
find backend/brain/tools -name "*context*tool.py" -o -name "*loop*tool.py" -o -name "*specification*tool.py"
find backend/skills -name "*context*.yaml" -o -name "*loop*.yaml" -o -name "*intent*.yaml" -o -name "*specification*.yaml"
find backend/knowledge_base/method_cards -name "*context*.yaml" -o -name "*loop*.yaml" -o -name "*intent*.yaml"
```

Then run compile checks:

```bash
python - <<'PY'
from pathlib import Path
import py_compile

files = [
    "backend/brain/tools/context_manifest_builder_tool.py",
    "backend/brain/tools/context_quality_scorer_tool.py",
    "backend/brain/tools/context_compiler_tool.py",
    "backend/brain/tools/context_isolation_guard_tool.py",
    "backend/brain/tools/context_budget_optimizer_tool.py",
    "backend/brain/tools/context_provenance_ledger_tool.py",
    "backend/brain/tools/context_rot_detector_tool.py",
    "backend/brain/tools/agent_loop_state_machine_tool.py",
    "backend/brain/tools/loop_progress_evaluator_tool.py",
    "backend/brain/tools/loop_termination_guard_tool.py",
    "backend/brain/tools/specification_corpus_validator_tool.py",
]

for file in files:
    path = Path(file)
    if not path.exists():
        raise SystemExit(f"Missing file: {file}")
    py_compile.compile(str(path), doraise=True)
    print("OK", file)

print("All context/loop/intent/specification tools compile.")
PY
```

---

## 29. Final Acceptance Criteria

The capability batch is accepted only if:

* [ ] all listed files exist
* [ ] all Python tools compile
* [ ] all YAML skills/cards include safety contracts
* [ ] all tools produce expected artifacts
* [ ] all tools include privacy checks
* [ ] all tools include keeper safety
* [ ] all tools include blocked actions
* [ ] no new capability can promote/export/mutate models
* [ ] no raw/private data enters context artifacts
* [ ] Stage 3 cannot activate without gate evidence
* [ ] terminal/dependency action cannot proceed without approval
* [ ] repeated no-progress loops are detected
* [ ] context poisoning is blocked
* [ ] context clash is blocked or repaired
* [ ] target met is accepted only from BestModelKeeper-backed evidence
* [ ] budget exhaustion stops honestly when no safe high-value action remains
* [ ] final Brain V2 trace can explain why it continued, repaired, escalated, or stopped

---

## 30. Final Principle

Vixana Brain V2 must not behave like a blind retry agent.

It must use Context Engineering to manage what it knows.

It must use Loop Engineering to decide how to continue.

It must use Intent Engineering to optimize the right objective.

It must use Specification Engineering to obey durable rules.

And it must always preserve:

```text
BestModelKeeper only
```
