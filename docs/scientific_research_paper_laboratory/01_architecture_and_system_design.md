# Vixana Baseline 2.1 — System Architecture, Governance Topology & Process Isolation

**Controlling Source Plan Digest:** `71f58e1a7c3a820b46bb061b4988a4340bbe69221612b87afbe4308cce3f5eb4`  
**Document Series:** `Scientific Paper Laboratory — Part 1`  
**Classification:** `NORMATIVE RESEARCH SPECIFICATION`  

---

## Executive Summary

Vixana Baseline 2.1 is an autonomous, self-governing machine learning architecture designed to eliminate statistical data leakage, prevent ungrounded agent over-optimization, and guarantee mathematical reproducibility across automated hyperparameter exploration and feature engineering.

This document provides a comprehensive scientific exposition of the system architecture, process boundary topology, cryptographic receipt pipelines, RFC 8785 JSON Canonicalization Scheme (JCS) serialization rules, and hardware-level isolation mechanisms.

---

## 1. Architectural Domain Topology

The architecture is partitioned into eight normative domains, establishing strict separation of concerns among autonomous LLM agents, data ingestion pipelines, model refitting routines, and statistical evaluation engines:

```mermaid
graph TD
    A["System Authority"] -->|BL21-CLAUSE-01: Issue Signed StudyAuthorization| B["RunStateMachine"]
    B -->|BL21-CLAUSE-08: S_INTAKE -> S_SEARCH| C["CPU SEARCH_ONLY First Slice"]
    C -->|Candidate Proposals| D["ClosedTrialPoolRecord"]
    D -->|BL21-CLAUSE-11 & 12: Pure TOP_K_V1| E["select_finalist() Gate"]
    E -->|BL21-CLAUSE-13: Finalist / NO_PROMOTION| F["S_FINALIST_FROZEN"]
    F -->|BL21-CLAUSE-16: ConfirmationRequest| G["Protected Evaluator Socket"]
    G -->|BL21-CLAUSE-20: Unix Socket SO_PEERCRED| H["vixana-evaluator Service"]
    H -->|BL21-CLAUSE-22: RFC 8785 JCS + Ed25519| I["ConfirmationReceipt (PASS/FAIL)"]
    I -->|PASS + Entitlement| J["TerminalRequest -> TerminalReceipt"]
    I -->|FAIL / INCONCLUSIVE| K["ConfirmationFailedError -> S_END"]
```

### Domain 1: Authority, Authorization & Benchmark Custody
- **Cryptographic Study Authorization (`StudyAuthorization`):** Every study requires an authority-signed token specifying partition commitments (1,780 search, 445 confirmation, 556 terminal rows), benchmark protocol digest, permitted protected events (`CONFIRMATION_EVAL`, `TERMINAL_EVAL`), immutable lineage digest, protocol version (`2.1.0`), and contingent terminal entitlement.
- **Benchmark Manifest Custody (`BenchmarkManifest`):** Manifests are frozen with atomic `x`-mode creation to prevent tampering. Any parameter modification produces a distinct `manifest_id` and SHA-256 digest.
- **Partition Reservation State Machine (`PartitionReservation`):** State transitions follow:
  $$\text{UNUSED} \longrightarrow \text{RESERVED}(\text{study\_digest}, \text{event\_type}) \longrightarrow \text{CONSUMED\_PROTECTED}$$
  *Single Active Reservation Rule:* Across a study universe, there SHALL NEVER be more than one reservation in state `RESERVED` for the same `study_digest` at any given time.

### Domain 2: Dataset Partitioning & Content Commitments
- **Canonical Row-Content Commitments:** Benchmark data splits freeze exactly 1,780 search, 445 confirmation, and 556 terminal rows. Partition identity binds dataset snapshot, row index, role, and SHA-256 row value digest (`SHA256(row_values)`).
- **Pairwise Overlap Audit:** Pairwise hash checks across search, confirmation, and holdout partitions ensure zero row overlap. Any overlap triggers `PartitionOverlapViolation` and aborts run intake.
- **Separate Partition-Use Ledgers:** Access to confirmation and terminal holdout rows is recorded in separate, append-only ledgers (`ConfirmationAccessLedger` and `TerminalAccessLedger`).

### Domain 3: State Machine Topology & Deterministic Gate
- **Legal State Pipeline:** Enforces 11 typed states:
  $$\text{S\_INTAKE} \to \text{S\_SEARCH} \to \text{S\_STABILITY\_CHECK} \to \text{S\_FINALIST\_SELECT} \to \text{S\_FINALIST\_FROZEN} \to \text{S\_CONFIRMATION} \to \text{S\_TERMINAL\_ELIGIBLE} \to \text{S\_TERMINAL\_EVAL} \to \text{S\_REPORT\_FROZEN} \to \text{S\_END}$$
- **SEARCH_ONLY CPU First Slice:** Transition `S_INTAKE -> S_SEARCH` executes a deterministic CPU-only baseline before enabling LLM agent proposals.
- **Removal of Agent Authority:** Autonomous agents (`GodSupervisor`, `Stage1DataCouncil`, `Stage2ModelCouncil`) have zero authority over loop stopping, state transitions, or finalist selection. Outputs are strictly unverified proposals.
- **Deterministic Finalist Selection (`select_finalist`):** Shortlist selection executes the multi-criteria `TOP_K_V1` algorithm (practical-tie banding, fold standard deviation, complexity proxy, candidate hash). If zero candidates satisfy all gates, `select_finalist()` returns `NO_PROMOTION`.

### Domain 4: Stability Metric & Standard Deviation Estimator
- **Sample Standard Deviation Estimator:** Fold sensitivity is evaluated across three fold ledgers using sample standard deviation with `ddof=1`:
  $$s = \sqrt{\frac{1}{N-1}\sum_{i=1}^N (x_i - \bar{x})^2}$$
- **Preregistered Stability Threshold:** Production stability checks consume metric-specific thresholds from `PreregisteredStabilityCatalog`.

### Domain 5: Confirmation & Evaluation Boundary
- **Single Confirmation Event:** Authorized studies receive exactly ONE statistical confirmation event (`CONFIRMATION_EVAL`).
- **Preregistered Absolute-Floor Predicate:** Evaluated against `PASS`, `FAIL`, or `INCONCLUSIVE`.
- **Terminal Outcome on Confirmation Failure:** `FAIL` or `INCONCLUSIVE` triggers immediate termination via `ConfirmationFailedError` / `ConfirmationFailureReceipt` directly to `S_END`.

### Domain 6: Protected Evaluator & Process Isolation
- **Process & Socket Isolation:** Executes under restricted OS user `vixana-evaluator`. Socket path at `/run/vixana/evaluator/evaluator.sock` with `RuntimeDirectoryMode=0710`, `SocketMode=0660`, `SocketUser=vixana-evaluator`, and `SocketGroup=vixana-pipeline-group`. Linux kernel `SO_PEERCRED` verifies caller UID (`1001` for `vixana-pipeline`).
- **RFC 8785 (JCS) Canonical JSON Serialization:** Excludes `evaluator_signature`, sorts keys by UTF-16 code units, formats ECMAScript IEEE-754 numbers, strips whitespace, and escapes control characters.
- **Ed25519 Asymmetric Signatures & Hash-Chain Lineage:** Signs domain-separated payload `vixana_evaluator_v2.1_receipt:<JCS_bytes>` using Ed25519. Computes `receipt_hash = SHA256(canonical_bytes_without_sig_and_hash)` and binds `prior_receipt_hash`.

### Domain 7: Hardware & Resource Management
- **Dynamic eBPF Device Isolation (`BPF_CGROUP_DEVICE`):** Linux cgroup v2 eBPF rules deny NVIDIA device node access to pipeline and agent cgroups (`vixana-pipeline.slice`, `vixana-agent.slice`).
- **Exclusive GPU Lease Broker (`ExclusiveGPULeaseBroker`):** Launches GPU workers in `vixana-gpu-worker.slice` after confirming NVML >90% VRAM headroom.

### Domain 8: Scientific Ablation & Governance Experiments
- **Fixed-Budget Descriptive Pilot:** Paired pilot comparing `DETERMINISTIC_SEARCH` vs `GOVERNED_AGENT_POLICY` across fixed corpora, paired seeds, counterbalanced arm order, and zero holdout usage.

---

## 2. Process Boundary & Security Architecture

| Boundary Layer | OS Identity / Cgroup | Access Restrictions & Protocols | Enforced Security Primitives |
| :--- | :--- | :--- | :--- |
| **Pipeline Runner** | `vixana-pipeline` (`UID 1001`) | Read/Write workspace, Unix socket client | `SO_PEERCRED` caller UID verification |
| **Protected Evaluator** | `vixana-evaluator` (`UID 1002`) | Holdout label custody, Unix socket host | Ed25519 key pair, RFC 8785 JCS, socket `0660` |
| **LLM Agents** | `vixana-agent.slice` | Zero pipeline state authority, eBPF GPU blocked | Proposal-only output scoping, eBPF device deny |
| **GPU Workers** | `vixana-gpu-worker.slice` | Exclusive GPU node access | NVML >90% VRAM headroom, exclusive process lease |

---

## 3. Cryptographic Receipt Canonicalization Protocol (RFC 8785 / JCS)

All governance receipts (`ConfirmationReceipt`, `TerminalReceipt`) follow a strict four-step cryptographic verification standard:

1. **Strict I-JSON Ingestion:** Input payload parsed using a strict JSON parser enforcing duplicate key rejection for both top-level and nested property keys.
2. **RFC 8785 (JCS) Canonicalization:**
   - Property keys sorted by UTF-16 code units (`key.encode('utf-16be')`).
   - ECMAScript IEEE-754 double precision `ToString` formatting (`-0.0` -> `0`, `1e-6` -> `0.000001`, `1.2345678901234568e20` -> `123456789012345680000`, `9007199254740993` -> `9007199254740992`).
   - Control characters escaped (`\u0000..\u001f`), lone surrogates (`U+D800..U+DFFF`) rejected.
3. **Domain Separation & Ed25519 Asymmetric Signature:**
   $$\text{Signature} = \text{Ed25519\_Sign}\Big(K_{\text{private}}, \text{"vixana\_evaluator\_v2.1\_receipt:"} \parallel \text{JCS\_Payload}\Big)$$
4. **Hash Chain Linkage:**
   $$\text{receipt\_hash} = \text{SHA256}\Big(\text{JCS\_Payload\_Without\_Sig\_And\_Hash}\Big)$$
   $$\text{TerminalReceipt.prior\_receipt\_hash} == \text{ConfirmationReceipt.receipt\_hash}$$
