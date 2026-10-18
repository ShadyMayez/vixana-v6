# VIXANA V6 — R30 Codex Execution Handoff Plan

**Author:** Antigravity (Independent Engineering Recovery Investigator)
**Recipient:** Codex (Lead Engineering Integrator)
**Date:** 2026-10-18
**Directive Authority:** Permanent Owner Directive (Shady Mayez)
**Working Repository:** `/home/shady/Vixana-V6-automl`

---

## Objective

Execute the mandatory integration of all qualified, non-conflicting, reusable historical engineering identified by the Antigravity audit into the authoritative VIXANA repository. **Perform this integration directly within the repository checkout—do not create another external `.codex` workspace.**

---

## Execution Sequence

### Phase 1: Track Existing Workspace Files (45 Files)
Several essential scripts and D3 reports are already physically located inside `/home/shady/Vixana-V6-automl` but uncommitted.

```bash
cd /home/shady/Vixana-V6-automl
git add scripts/verify_pilot_candidate_manifest.py
git add scripts/corpus_metadata_reconcile_5_10b.py
git add scripts/successor_preparation/
git commit -m 'chore(recovery): track existing repository workspace utilities'
```

### Phase 2: Integrate Core Candidate Test Suites (P0 & P1)
Recover the contract and static regression tests from milestone archives into `tests/v6/`:

1. **`test_candidate_contracts.py`** (from `VIXANA_V6_R28_SOURCE_CORRECTION_EVIDENCE.zip` -> `tests/v6/test_candidate_contracts.py`)
2. **`test_r28_static.py`** (from `VIXANA_V6_R28_SOURCE_CORRECTION_EVIDENCE.zip` -> `tests/v6/test_r28_static.py`)
3. **`test_r27_static.py`** (from `VIXANA_V6_R27_CONTROLLER_INTEGRATION_EVIDENCE.zip` -> `tests/v6/test_r27_static.py`)
4. **`test_boundary.py`** (from `VIXANA_V6_R26_CONTROLLER_READINESS_EVIDENCE.zip` -> `tests/v6/test_controller_boundary_r26.py`)
5. **`test_r25_static_gate.py`** (from `VIXANA_V6_R25_CONDITIONAL_EXECUTION_EVIDENCE.zip` -> `tests/v6/test_r25_static_gate.py`)
6. **`test_r24.py`** (from `VIXANA_V6_R24_NON_FITTING_AND_CANONICAL_CLOSURE_EVIDENCE.zip` -> `tests/v6/test_r24_nonfitting_closure.py`)
7. **`test_r20.py`** (from `VIXANA_V6_R20_UBUNTU_AND_CORE_ABI_QUALIFICATION_EVIDENCE.zip` -> `tests/v6/test_r20_ubuntu_core_abi.py`)
8. **`test_r19.py`** (from `VIXANA_V6_R19_INTEGRATION_CONTAINER_EVIDENCE.zip` -> `tests/v6/test_r19_container_integration.py`)
9. **`test_r18.py`** (from `vixana-r18-host-preparation-20261017/` -> `tests/v6/test_r18_host_preflight.py`)
10. **`test_r17.py`** (from `VIXANA_V6_R17_RUNTIME_QUALIFICATION_EVIDENCE_20261017.zip` -> `tests/v6/test_r17_runtime_qualification.py`)
11. **`test_r16.py` & `test_release_engine.py`** (from `VIXANA_V6_R16_SCIENCE_CORRECTION_EVIDENCE_20261017.zip` -> `tests/v6/`)
12. **`test_r15.py`** (from `VIXANA_V6_R15_CONSOLIDATED_RELEASE_ENGINEERING_EVIDENCE_20261017.zip` -> `tests/v6/test_r15_delivery_packaging.py`)
13. **`test_r14_*.py`** (from `VIXANA_V6_R14_APPROVAL_WORKFLOW_CORRECTION_20261017.zip` -> `tests/v6/`)
14. **`test_r13_*.py`** (from `VIXANA_V6_R13_RELEASE_CUSTODY_OWNER_AUTHORIZATION_PROTOCOL_20261017.zip` -> `tests/v6/`)

Commit after integration:
```bash
git add tests/v6/
git commit -m 'feat(tests): integrate R13-R28 regression and contract test harnesses'
```

### Phase 3: Integrate Verification Probes & Tools (P2)
Recover standalone deterministic analysis tools into `tools/`:
- `analyze_candidate_boundary.py`
- `r28_eight_module_launcher.py`
- `r27_boundary_probe.py`
- `r26_integrated_probe.py`
- `run_container_selftest.py`
- `accepted_contract_probe.py`
- `approval_document_validator.py`
- `independent_readback.py`

Commit after integration:
```bash
git add tools/
git commit -m 'feat(tools): integrate recovered deterministic verification tools'
```

### Phase 4: Integrate Additive Engine Extensions (P0)
Recover additive modules that do not conflict with HEAD scientific contracts:
1. **`activation.py`**: Extract from `VIXANA_V6_CANONICAL_ACTIVATION_REDESIGN1_EVIDENCE_20261017.zip` to `backend/automl/v6/activation.py`.
2. **`step2_transaction_manager.py`**: Extract from `VIXANA_V6_STAGE2_STEP2_TRANSACTION_DESIGN_EVIDENCE_20261016.zip` to `backend/automl/v6/transaction/transaction_manager.py`.
3. **`test_step2_transactions.py`**: Extract to `tests/v6/test_step2_transactions.py`.

Commit after integration:
```bash
git add backend/automl/v6/ tests/v6/test_step2_transactions.py
git commit -m 'feat(automl): integrate canonical activation and Stage 2 transaction engine'
```

### Phase 5: Verification Gate
Run the test gate from repository source:
```bash
pytest tests/v6/test_r29_scientific_admission.py tests/v6/test_candidate_contracts.py tests/v6/test_step2_transactions.py
```

---

## Governance & Safety Boundaries
- **Do NOT overwrite or alter existing files in `backend/automl/v6/`** without explicit Science review.
- **Do NOT commit `.tar`, `.zip`, or OCI binary images** into Git.
- **Do NOT access signing keys or issue genuine tokens**.