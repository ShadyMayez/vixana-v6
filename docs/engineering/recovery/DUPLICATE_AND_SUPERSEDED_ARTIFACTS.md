# VIXANA V6 — Duplicate & Superseded Artifact Analysis

**Author:** Antigravity (Independent Engineering Recovery Investigator)
**Date:** 2026-10-18
**Scope:** Content-Hash Derived Deduplication and Version Evolution

---

## De-duplication Results

Previous milestone evidence ZIPs frequently re-bundled entire directory trees, creating an illusion of hundreds of thousands of independent files. Forensic content-hash deduplication reveals:

- **Total archive member paths indexed:** 39,117
- **Total filesystem entries in `.codex`:** 1,321,765
- **Total true unique first-party code/test/tool files:** 2,605
- **Duplicate copies collapsed:** 36,512 redundant member occurrences across milestone packages.

---

## Version Evolution of Key Subsystems

### 1. `bounded_improvement_controller.py`
- **Origin:** Milestone D3 (Early October 2026) as `backend/automl/v6/bounded_improvement_controller.py`.
- **Revision 1 (Stage 2 Candidate, Commit `185f2ad`):** Initial full implementation (2,631 lines). Embedded eager global trial authority instantiation.
- **Revision 2 (Milestones R26–R27):** Refactored to eliminate top-level side effects and eager imports.
- **Revision 3 (Milestone R28):** Injected authority pattern; metric contract integration.
- **Latest Verified Version (HEAD, Commit `f624a5a`):** Canonical version with formal scientific admission, metric registry lookup, and split policy compatibility.
- **Verdict:** All intermediate versions in R26–R28 are **SUPERSEDED**. Retain only HEAD.

### 2. `metric_contract.py` & `metric_registry.py`
- **Origin:** Stage 2 initial candidate (`backend/automl/v6/metric_contract.py`).
- **Problem Discovered in R28:** Hardcoded metric registry within the contract module violated single-responsibility and caused circular import dependencies.
- **Resolution in R29 (Commit `f624a5a`):** Split into `metric_contract.py` (abstract mathematical definitions) and `metric_registry.py` (pluggable metric catalog).
- **Verdict:** Older un-split files in `.codex` are **SUPERSEDED**.

### 3. `trial_authority.py`
- **Origin:** D3 Milestone (`backend/automl/v6/trial_authority.py`).
- **Evolution:** Early versions created global singleton authority on import, triggering file-system access. R29 refactored to require explicit authority context injection.
- **Verdict:** Current version in HEAD is authoritative; earlier versions are **SUPERSEDED**.

### 4. `deploy/stage2/` Infrastructure
- **Origin:** R20–R22 development directories (`vixana-r20-...`, `vixana-r21-...`, `vixana-r22-...`).
- **Integration:** Commit `6aa5827` integrated 40 files including `Dockerfile.synthetic-ubuntu`, `Dockerfile.r21-os-snapshot`, `r22_first_import_launcher.py`, `seccomp_exec_guard.py`, etc.
- **Verdict:** 40 deploy scripts are **EXACTLY INTEGRATED**. Intermediate draft variants in `.codex` are **SUPERSEDED**.

---

## Superseded Artifacts Summary Table

The audit identified **339 older revisions** of files that already exist in improved form in Git HEAD. These must NOT be restored over current repository source.

| Filename | Earliest Milestone | Superseding Path in Git | Reason Superseded |
|---|---|---|---|
| `bounded_improvement_controller.py` | R27 / R28 | `backend/automl/v6/bounded_improvement_controller.py` | Replaced by R29 injected authority version |
| `metric_contract.py` | R28 | `backend/automl/v6/metric_contract.py` | Replaced by R29 decoupled contract & registry |
| `policies.py` | R28 | `backend/automl/v6/policies.py` | Replaced by R29 split-policy compatibility revision |
| `trial_authority.py` | R27 | `backend/automl/v6/trial_authority.py` | Replaced by R29 non-eager authority model |
| `deterministic_coordinator.py` | R28 | `backend/automl/v6/deterministic_coordinator.py` | Replaced by R29 admission-integrated coordinator |