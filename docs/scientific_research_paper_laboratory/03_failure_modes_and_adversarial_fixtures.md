# Vixana Baseline 2.1 — Adversarial Threat Model, Failure Modes & Test Suite

**Controlling Source Plan Digest:** `71f58e1a7c3a820b46bb061b4988a4340bbe69221612b87afbe4308cce3f5eb4`  
**Document Series:** `Scientific Paper Laboratory — Part 3`  
**Classification:** `ADVERSARIAL THREAT MODEL & FAILURE ANALYSIS`  

---

## 1. Adversarial Threat Model & Process Isolation Security

The Vixana Baseline 2.1 security architecture models three primary adversarial vectors:

1. **Malicious / Over-Optimizing Agent Vector:** LLM agents attempting to bypass stability gates, manipulate search loop transitions, inject prompt hacks, or read holdout label data.
2. **Pipeline Runner Tampering Vector:** Pipeline code attempting to forge confirmation/terminal receipts, reuse reservations across studies, or alter recipe parameters post-selection.
3. **Hardware / Resource Hijacking Vector:** Unapproved processes attempting to consume NVIDIA GPU devices or bypass cgroup resource caps.

```mermaid
graph LR
    A["LLM Agent Slice (vixana-agent.slice)"] --"eBPF Blocked"--> B["/dev/nvidia* GPU Nodes"]
    C["Pipeline Runner (vixana-pipeline)"] --"SO_PEERCRED Checked"--> D["Unix Socket (/run/vixana/evaluator.sock)"]
    D --"UID 1001 Accepted"--> E["Protected Evaluator (vixana-evaluator)"]
    D --"UID != 1001 Rejected"--> F["Access Denied Connection Drop"]
```

---

## 2. Comprehensive 17 Executable Negative Fixture Tests

The machine-checkable validator (`validate_wp0_pack.py`) implements 17 executable negative fixture tests to verify fail-closed enforcement across all governance boundaries:

| Test ID | Adversarial Test Scenario | Expected Defensive Behavior | Machine Verification Status |
| :--- | :--- | :--- | :--- |
| **Negative Test 1** | Unexpected additional property on closed JSON schema (`MALICIOUS_EXTRA_PROPERTY`). | Draft-07 validator cleanly rejects object (`additionalProperties: false`). | `PASSED` |
| **Negative Test 2** | Ingestion of non-finite JSON constants (`NaN`, `Infinity`, `-Infinity`). | Strict JSON parser (`strict_json_loads`) raises `ValueError` cleanly. | `PASSED` |
| **Negative Test 3** | Invalid outcome enum value (`INVALID_OUTCOME_ENUM`). | Schema validator rejects invalid enum value cleanly. | `PASSED` |
| **Negative Test 4** | Stale protocol version string (`1.0.0` instead of `2.1.0`). | Schema validator rejects version mismatch. | `PASSED` |
| **Negative Test 5** | Incorrect predecessor state for `ConfirmationRequest` / `TerminalRequest`. | Schema validator rejects invalid predecessor state strings. | `PASSED` |
| **Negative Test 6** | Request payload mutation under existing transaction key (`artifact_digest` altered). | Transaction ledger detects payload divergence and rejects request. | `PASSED` |
| **Negative Test 7** | Genuine asymmetric Ed25519 signature forgery & key tampering. | `cryptography.exceptions.InvalidSignature` raised on altered payload or wrong key. | `PASSED` |
| **Negative Test 8** | Invalid state transition attempt (`S_SEARCH -> S_CONFIRMATION`). | Transition checked against `state_transition_table.md` matrix and rejected. | `PASSED` |
| **Negative Test 9** | Unresolvable `$ref` JSON schema target URL. | Referencing registry raises `_WrappedReferencingError` cleanly. | `PASSED` |
| **Negative Test 10** | Illegal partition reservation state transition (`UNUSED -> CONSUMED_PROTECTED`). | Semantic validator rejects illegal transition pair. | `PASSED` |
| **Negative Test 11** | Duplicate partition reservation ID collision across partitions. | Semantic validator rejects duplicate `reservation_id`. | `PASSED` |
| **Negative Test 12** | AcceptanceBundle lineage mismatch (`study_digest` divergence). | Semantic validator detects study digest mismatch across components. | `PASSED` |
| **Negative Test 13** | Forged terminal evaluation entitlement (`TerminalRequest` on `FAIL` confirmation). | Semantic validator rejects terminal access without `PASS` outcome. | `PASSED` |
| **Negative Test 14** | Simultaneous active reservations for same study (multiple `RESERVED` states). | Semantic validator enforces Single Active Reservation Rule and rejects. | `PASSED` |
| **Negative Test 15** | RFC 8785 / JCS 18-Field Mutation Sweep across top-level fields & counter sub-fields. | Signature verification fails cleanly on all 18 top-level and counter mutations. | `PASSED` |
| **Negative Test 16** | End-to-End Integrated Terminal Entitlement Pipeline Failure Sweep (8 modes). | Integrated pipeline rejects unsigned, mutated, unknown-key, or unledgered requests. | `PASSED` |
| **Negative Test 17** | I-JSON Duplicate Property Name Ingestion (top-level and nested duplicate keys). | `strict_json_loads` raises `ValueError` on duplicate JSON property names. | `PASSED` |

---

## 3. Normative RFC 8785 (JCS) Test Vector Suite

To guarantee 100% byte-for-byte differential parity with ECMAScript V8 native implementations, the validator executes six normative test vectors:

1. **Test Vector 1 (UTF-16 Code Unit Key Sorting):**
   - *Input:* `{"\uFB33": "shin", "\U0001F600": "emoji"}`
   - *Expected JCS String:* `{"😀":"emoji","דּ":"shin"}` (Emoji `U+1F600` `[0xD83D, 0xDE00]` sorted before Hebrew Shin `U+FB33` `[0xFB33]`).
   - *Status:* `PASSED`.

2. **Test Vector 2a (ECMAScript Float Representation 1.2345678901234568e20):**
   - *Input:* `{"val": 1.2345678901234568e20}`
   - *Expected JCS String:* `{"val":123456789012345680000}` (NOT `123456789012345683968`).
   - *Status:* `PASSED`.

3. **Test Vector 2b (ECMAScript Integer Precision 9007199254740993):**
   - *Input:* `{"val": 9007199254740993}`
   - *Expected JCS String:* `{"val":9007199254740992}` (IEEE-754 double precision limit).
   - *Status:* `PASSED`.

4. **Test Vector 3 (Standard ECMAScript IEEE-754 Number Formatting Bounds):**
   - *Input:* `{"n0": -0.0, "n1": 1e-6, "n2": 1e20, "n3": 1e21, "n4": 10.0}`
   - *Expected JCS String:* `{"n0":0,"n1":0.000001,"n2":100000000000000000000,"n3":1e+21,"n4":10}`.
   - *Status:* `PASSED`.

5. **Test Vector 4 (String Control Character Escaping):**
   - *Input:* `{"ctrl": "line1\nline2\ttab"}`
   - *Expected JCS String:* `{"ctrl":"line1\nline2\ttab"}`.
   - *Status:* `PASSED`.

6. **Test Vector 5 (Non-Finite Number Rejection):**
   - *Input:* `{"bad": float("nan")}`
   - *Expected Result:* Immediate exception raised.
   - *Status:* `PASSED`.
