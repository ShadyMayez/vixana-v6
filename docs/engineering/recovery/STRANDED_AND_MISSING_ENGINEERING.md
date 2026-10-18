# VIXANA V6 — Stranded & Missing Engineering Analysis

**Author:** Antigravity (Independent Engineering Recovery Investigator)
**Date:** 2026-10-18
**Scope:** Identification of High-Value Reusable Engineering Stranded Outside Git

---

## Critical Findings: What Exists Outside Git and Why

The audit identified **807 unique, non-integrated engineering artifacts** and **45 workspace-untracked files**. Crucially, the core AutoML engine algorithms (contracts, coordinator, controller, admission, authority) **are already integrated in Git HEAD** (`f624a5a`), but substantial **validation, testing, container deployment, and diagnostic infrastructure** remains external under `/home/shady/.codex/`.

### Root Cause Analysis: Why Did Work Accumulate in `.codex`?
1. **Strict Disposable Isolation Protocols:** Prior milestone workflows mandated creating isolated scratch branches and external staging directories under `.codex/` for running non-fitting probes, OCI builds, and qualification runs.
2. **Approval Choke Points:** Engineering agents repeatedly produced candidate patches and verification test suites inside milestone ZIPs (e.g. `VIXANA_V6_R28_SOURCE_CORRECTION_EVIDENCE.zip`), but only committed the minimal targeted patch to Git without carrying forward the supporting test harness.
3. **Worktree Directory Path Confusion:** Historical worktrees pointed to `/home/shady/Vixana V6/.git/worktrees/...` while the actual repo was at `/home/shady/Vixana-V6-automl`, causing agents to avoid modifying files directly in the repository.
4. **Premature Milestone Closure:** When milestone criteria were met via disposable script runs, the session concluded with an evidence ZIP handoff rather than promoting the reusable harness into the repository.

---

## Priority Classification of Stranded Work

### Priority 0 (P0) — Critical Recovery: Core Candidate Tests & Engine Modules
These artifacts are essential for verifying the mathematical contracts and state transitions of the V6 engine.

| Component | Milestone | Surviving Location | Intended Repo Path | Rationale |
|---|---|---|---|---|
| `test_candidate_contracts.py` | R28 | `VIXANA_V6_R28_SOURCE_CORRECTION_EVIDENCE.zip` | `tests/v6/test_candidate_contracts.py` | Tests candidate validation contracts, metric registries, and non-fitting evaluation. |
| `activation.py` | Early-V6 | `VIXANA_V6_CANONICAL_ACTIVATION_REDESIGN1_EVIDENCE_20261017.zip` | `backend/automl/v6/activation.py` | Canonical activation redesign and negative probe validation. |
| `step2_transaction_manager.py` | Stage2 | `VIXANA_V6_STAGE2_STEP2_TRANSACTION_DESIGN_EVIDENCE_20261016.zip` | `backend/automl/v6/transaction/transaction_manager.py` | Stage 2 deterministic transaction manager and state transitions. |
| `test_step2_transactions.py` | Stage2 | `VIXANA_V6_STAGE2_STEP2_TRANSACTION_DESIGN_EVIDENCE_20261016.zip` | `tests/v6/test_step2_transactions.py` | Verifies atomic state transitions and journal rollback. |

### Priority 1 (P1) — High-Value Integration: Reusable Test Suites & Untracked Files

#### 1. Repository Workspace Untracked Files (45 Files)
These files are already physically present on disk inside `/home/shady/Vixana-V6-automl` but were never tracked in Git:
- `scripts/verify_pilot_candidate_manifest.py`
- `scripts/corpus_metadata_reconcile_5_10b.py`
- `scripts/successor_preparation/foundation_5_10b_empirical_label_pilot1/scope_keeper.sh`
- `scripts/successor_preparation/foundation_5_10b_type_b_ordering1/scope_keeper.sh`
- `scripts/successor_preparation/update_d3_catalogs.py`
- Stage 1 and D3 operational deliverables in `docs/architecture/v6/`
- **Action for Codex:** Execute `git add` and commit these files locally.

#### 2. Reusable Regression Test Harnesses (R13–R28)
| Test Suite | Milestone | Surviving Location | Intended Path | Focus Area |
|---|---|---|---|---|
| `test_r28_static.py` | R28 | `VIXANA_V6_R28_SOURCE_CORRECTION_EVIDENCE.zip` | `tests/v6/test_r28_static.py` | Static AST and boundary check for split policies and metrics. |
| `test_r27_static.py` | R27 | `VIXANA_V6_R27_CONTROLLER_INTEGRATION_EVIDENCE.zip` | `tests/v6/test_r27_static.py` | Verifies controller isolation and non-eager execution. |
| `test_boundary.py` | R26 | `VIXANA_V6_R26_CONTROLLER_READINESS_EVIDENCE.zip` | `tests/v6/test_controller_boundary_r26.py` | Validates controller import fences and mock runner isolation. |
| `test_r25_static_gate.py` | R25 | `VIXANA_V6_R25_CONDITIONAL_EXECUTION_EVIDENCE.zip` | `tests/v6/test_r25_static_gate.py` | Static verification gate for conditional source execution. |
| `test_r24.py` | R24 | `VIXANA_V6_R24_NON_FITTING_AND_CANONICAL_CLOSURE_EVIDENCE.zip` | `tests/v6/test_r24_nonfitting_closure.py` | Non-fitting canonical closure and read-only preflight. |
| `test_r20.py` | R20 | `VIXANA_V6_R20_UBUNTU_AND_CORE_ABI_QUALIFICATION_EVIDENCE.zip` | `tests/v6/test_r20_ubuntu_core_abi.py` | Ubuntu Python 3.12 ABI compatibility and wheelhouse check. |
| `test_r19.py` | R19 | `VIXANA_V6_R19_INTEGRATION_CONTAINER_EVIDENCE.zip` | `tests/v6/test_r19_container_integration.py` | Multi-environment container execution and workspace check. |
| `test_r18.py` | R18 | `vixana-r18-host-preparation-20261017/` | `tests/v6/test_r18_host_preflight.py` | Host preflight, import dependency review, and closure checks. |
| `test_r17.py` | R17 | `VIXANA_V6_R17_RUNTIME_QUALIFICATION_EVIDENCE_20261017.zip` | `tests/v6/test_r17_runtime_qualification.py` | Runtime qualification and import matrix validation. |
| `test_r16.py` | R16 | `VIXANA_V6_R16_SCIENCE_CORRECTION_EVIDENCE_20261017.zip` | `tests/v6/test_r16_custody_engineering.py` | Controlled custody installation engineering and release tests. |
| `test_release_engine.py` | R16 | `VIXANA_V6_R16_SCIENCE_CORRECTION_EVIDENCE_20261017.zip` | `tests/v6/test_release_engine.py` | Release engine verification and checksum custody. |
| `test_r15.py` | R15 | `VIXANA_V6_R15_CONSOLIDATED_RELEASE_ENGINEERING_EVIDENCE_20261017.zip` | `tests/v6/test_r15_delivery_packaging.py` | Delivery packaging and manifest enforcement. |
| `test_r14_*.py` | R14 | `VIXANA_V6_R14_APPROVAL_WORKFLOW_CORRECTION_20261017.zip` | `tests/v6/test_r14_approval_workflow.py` | Owner approval workflow schema strictness and verification. |
| `test_r13_*.py` | R13 | `VIXANA_V6_R13_RELEASE_CUSTODY_OWNER_AUTHORIZATION_PROTOCOL_20261017.zip` | `tests/v6/test_r13_owner_custody.py` | Owner custody protocol and authorization token structure. |

### Priority 2 (P2) — Engineering Tools & Diagnostic Probes
| Tool Script | Milestone | Purpose | Intended Path |
|---|---|---|---|
| `analyze_candidate_boundary.py` | R28 | AST inspection of boundary imports | `tools/analyze_candidate_boundary.py` |
| `r28_eight_module_launcher.py` | R28 | Deterministic isolated module launcher | `tools/r28_eight_module_launcher.py` |
| `r27_boundary_probe.py` | R27 | Probes eager vs lazy module loading | `tools/r27_boundary_probe.py` |
| `r26_integrated_probe.py` | R26 | Probes controller native interfaces | `tools/r26_integrated_probe.py` |
| `run_container_selftest.py` | R26 | Automated container self-test verification | `tools/run_container_selftest.py` |
| `accepted_contract_probe.py` | R25 | Validates contract signatures without fitting | `tools/accepted_contract_probe.py` |
| `approval_document_validator.py` | R24 | Validates markdown approval manifests | `tools/approval_document_validator.py` |
| `independent_readback.py` | R24 | Validates byte integrity of committed blobs | `tools/independent_readback.py` |

### Priority 3 (P3) — Historical Preservation & Evidence Archives
- Historical patch files (`R28_CANDIDATE.patch`, `FINAL_PATCH.diff`, `ACCEPTED_*.patch`).
- Milestone packaging scripts (`package_r*.py`).
- All 148 milestone evidence ZIPs, OCI image tarballs, and logs remain preserved under `/home/shady/.codex/` and must NOT be committed into Git.