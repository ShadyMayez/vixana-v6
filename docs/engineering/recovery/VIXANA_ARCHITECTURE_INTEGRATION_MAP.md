# VIXANA V6 — Architecture Integration Map

**Author:** Antigravity (Independent Engineering Recovery Investigator)
**Date:** 2026-10-18
**Target Repository:** `/home/shady/Vixana-V6-automl`

---

## Target Architectural Layout

All recovered engineering components map directly into VIXANA's established repository structure without creating competing or parallel subsystem architectures:

```
/home/shady/Vixana-V6-automl/
├── backend/
│   └── automl/
│       └── v6/                                 # [Core Engine]
│           ├── contracts.py                    # Scientific contracts (HEAD)
│           ├── metric_contract.py              # Mathematical metric specifications (HEAD)
│           ├── metric_registry.py              # Metric catalog (HEAD)
│           ├── scientific_admission.py         # Admission boundary gate (HEAD)
│           ├── trial_authority.py              # Injected trial authority (HEAD)
│           ├── bounded_improvement_controller.py # Bounded search controller (HEAD)
│           ├── deterministic_coordinator.py    # Search coordinator (HEAD)
│           ├── policies.py                     # Split & search policies (HEAD)
│           ├── activation.py                   # [RECOVER P0] Canonical activation redesign
│           └── transaction/                    # [RECOVER P0] State transaction engine
│               └── step2_transaction_manager.py
├── tests/
│   └── v6/                                     # [Regression & Engineering Tests]
│       ├── test_r29_scientific_admission.py   # R29 admission suite (HEAD)
│       ├── test_candidate_contracts.py         # [RECOVER P0] R28 candidate contract tests
│       ├── test_r28_static.py                  # [RECOVER P1] R28 boundary checks
│       ├── test_r27_static.py                  # [RECOVER P1] R27 controller static tests
│       ├── test_controller_boundary_r26.py     # [RECOVER P1] R26 boundary suite
│       ├── test_r25_static_gate.py             # [RECOVER P1] R25 static gate test
│       ├── test_r24_nonfitting_closure.py      # [RECOVER P1] R24 non-fitting test
│       ├── test_r20_ubuntu_core_abi.py         # [RECOVER P1] R20 Ubuntu ABI test
│       ├── test_r19_container_integration.py   # [RECOVER P1] R19 container test
│       ├── test_r18_host_preflight.py          # [RECOVER P1] R18 preflight test
│       ├── test_r17_runtime_qualification.py   # [RECOVER P1] R17 runtime test
│       ├── test_r16_custody_engineering.py     # [RECOVER P1] R16 custody test
│       ├── test_release_engine.py              # [RECOVER P1] R16 release engine test
│       ├── test_r15_delivery_packaging.py      # [RECOVER P1] R15 delivery packaging test
│       ├── test_r14_approval_workflow.py       # [RECOVER P1] R14 workflow test
│       ├── test_r13_owner_custody.py           # [RECOVER P1] R13 custody test
│       ├── test_step2_transactions.py          # [RECOVER P0] Step 2 transaction tests
│       ├── stage1_operational/                 # Stage 1 test suites (HEAD)
│       └── stage2_governance/                  # Stage 2 test suites (HEAD)
├── deploy/
│   └── stage2/                                 # [Build & Container Infrastructure]
│       ├── Dockerfile.synthetic-ubuntu         # Ubuntu container recipe (HEAD)
│       ├── Dockerfile.r21-os-snapshot          # Snapshot container recipe (HEAD)
│       ├── Dockerfile.ubuntu-candidate         # [RECOVER P1] R19 candidate Dockerfile
│       ├── r22_first_import_launcher.py        # Import launcher (HEAD)
│       ├── seccomp_exec_guard.py               # Seccomp filter (HEAD)
│       └── wheel_manifest.json                 # Dependency manifest (HEAD)
├── tools/                                      # [Engineering & Verification Tools]
│   ├── analyze_candidate_boundary.py           # [RECOVER P2] R28 boundary analyzer
│   ├── r28_eight_module_launcher.py            # [RECOVER P2] Isolated module launcher
│   ├── r27_boundary_probe.py                   # [RECOVER P2] R27 eager boundary probe
│   ├── r26_integrated_probe.py                 # [RECOVER P2] R26 controller probe
│   ├── run_container_selftest.py               # [RECOVER P2] Container qualification runner
│   ├── accepted_contract_probe.py              # [RECOVER P2] Contract signature probe
│   ├── approval_document_validator.py          # [RECOVER P2] Approval doc validator
│   └── independent_readback.py                 # [RECOVER P2] Blob readback validator
├── scripts/                                    # [Repository Operational Scripts]
│   ├── verify_pilot_candidate_manifest.py      # [TRACK P1] Untracked workspace tool
│   └── corpus_metadata_reconcile_5_10b.py      # [TRACK P1] Untracked workspace tool
└── docs/
    └── engineering/
        └── recovery/                           # [R30 Audit & Migration Documentation]
            ├── VIXANA_ENGINEERING_MASTER_CATALOG.md
            ├── REPOSITORY_INTEGRATION_RECONCILIATION.csv
            ├── STRANDED_AND_MISSING_ENGINEERING.md
            ├── DUPLICATE_AND_SUPERSEDED_ARTIFACTS.md
            ├── VIXANA_ARCHITECTURE_INTEGRATION_MAP.md
            ├── R30_CODEX_EXECUTION_HANDOFF.md
            ├── AUDIT_COVERAGE_AND_LIMITATIONS.md
            └── FINAL_INDEPENDENT_ENGINEERING_VERDICT.md
```

---

## Dependency & Integration Order

1. **Stage 0 (No Code Impact):** Track existing untracked workspace scripts in `scripts/`.
2. **Stage 1 (Purely Additive Tests):** Copy reusable tests from R13–R28 into `tests/v6/`. These test against already-committed HEAD modules without altering source.
3. **Stage 2 (Additive Tools):** Copy diagnostic and boundary probes into `tools/`.
4. **Stage 3 (Additive Engine Extensions):** Integrate `activation.py` and `step2_transaction_manager.py` into `backend/automl/v6/`.
5. **Stage 4 (Regression Gate):** Run `pytest tests/v6/` from repository root using existing Python environment.