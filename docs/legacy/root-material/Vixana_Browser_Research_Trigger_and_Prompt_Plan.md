Vixana Browser Research: Trigger, Workflow, and Prompt Plan

1. Diagnosis
The browser agent is not being ignored by Chromium; the current architecture has no reachable Stage 2 request path.
This plan adds the missing contract and wiring without making research a mandatory upload preflight or changing the V5 scientific/evaluation rules.

2. Non-negotiable boundaries
Research is on demand. It starts only after an agent presents a concrete, evidence-backed research need.
The browser is a real, isolated Chromium session. Read-only access only.
Redacted development-only schema profile sent to browser; no raw rows, target values, local paths, secrets, or holdout data.
Deterministic Vixana code remains authoritative for schemas, feature derivability, fold safety, HPO validity, scoring, budgets, promotion, and installs.

3. Trigger policy: when an agent may call research
Stage 1 — Data Council: Unknown semantics, missing representation, domain formula question, missingness/process question, feature-coverage gap.
Stage 2 — Model Council / HPO: HPO-schema uncertainty, model-family suitability, repeated plateau with evidence, fold instability, candidate disagreement, unsupported capability.
Stage 3 — Advanced Lab: Specific unresolved feature family, external benchmark standard.
Supervisor: Route or deny requests, enforce budgets.

4. Evidence thresholds and decision contract
Trigger: unknown_semantics, missing_representation, hpo_schema_uncertainty, model_family_gap, plateau, fold_instability, external_standard.

5. Data contract sent to the browser
RedactedSchemaProfile from development data only. Task type, row/col counts, class support, redacted column IDs, dtypes, role, installed versions, HPO schema.

6. Request and response schemas
ResearchRequest: request_id, run_id, manifest_id, requester, reason_code, question, decision_to_change, blocking, evidence_refs, schema_profile.
ResearchBrief: request_id, status, provider_status, question, sources, findings, feature_suggestions, hpo_recommendations, capability_proposals, warnings.

7. Workflow wiring
ResearchBroker/ResearchGate behind V5 orchestrator. Validates reason code, evidence references, privacy profile, budget.
Terminal statuses: complete, blocked, timed_out, failed, skipped.

8. Prompts & Agent Integration
Browser Agent prompt, Stage 2 Strategist prompt addition, HPO Review prompt addition, Feature Validation prompt addition, Supervisor prompt addition.

9. UI and event contract
Left Browser Agent panel driven by persisted events: research_requested, research_queued, research_started, research_navigated, research_completed, research_fallback.

10. Installation approval flow
Vetted registry lookup; pending_user_approval in UI; explicit user command required before installation.

11. Implementation sequence & acceptance criteria
Phase 0 — Prove current skip
Phase 1 — Contracts and broker
Phase 2 — Stage 2 integration
Phase 3 — Real browser worker and UI
Phase 4 — Stage 1/3 callers and feature experiments
Phase 5 — Security and regression gates
