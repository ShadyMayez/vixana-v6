# G6-SUCCESSOR-PRE2-R4-TS1: External Preregistration Timestamp Execution & Proof Receipt

**Step Identifier**: `G6-SUCCESSOR-PRE2-R4-TS1`  
**Step Title**: External Preregistration Timestamp — Exact H_PREREG_R4 Commitment, Detached Public Proof, Independent Digest Verification, and Mandatory Stop Before PRE3  
**Execution Mode**: `TIMESTAMP-ONLY / ZERO-SCIENTIFIC-MUTATION`  
**Candidate Hash Committed**: `H_PREREG_R4 = 37aa76d9d61f8fa6efd18727df3ce3b5d2850ea68dedb571cec87dc3cee77720`  
**Subordinate Manifest Merkle Root**: `84c1bdf43a7bd92095798e56328a0156ab0bc178ea946fca6ac71818e25f4ef7`  
**Preimage Sidecar File**: `backend/outputs/successor_preparation/successor_pre2_r4_timestamp/h_prereg_r4_preimage.json`  
**Preimage Size**: `4,822 bytes`  
**Preimage SHA-256**: `37aa76d9d61f8fa6efd18727df3ce3b5d2850ea68dedb571cec87dc3cee77720`  
**Detached Proof File**: `backend/outputs/successor_preparation/successor_pre2_r4_timestamp/h_prereg_r4_preimage.json.ots`  
**Detached Proof Size**: `770 bytes`  
**Detached Proof SHA-256**: `6ec8d01f918e0840933ce69877d8fb9fa4b56ac7921ece9ce00e120954a1923f`  
**Receipt Artifact**: `backend/outputs/successor_preparation/successor_pre2_r4_timestamp/successor_prereg_timestamp_r4.json`  
**Execution Timestamp**: `2026-09-28T20:56:10+03:00`  
**Step Status**: `PASS_PENDING_EXTERNAL_CONFIRMATION`  
**Final Classification**: `EXTERNAL_PREREG_TIMESTAMP_SUBMITTED_PENDING_CONFIRMATION`  
**H_PREREG_R4 Unchanged**: `YES`  
**External Timestamp Submitted**: `YES`  
**External Timestamp Verified (Bitcoin Anchored)**: `NO (PENDING CONFIRMATION IN BITCOIN BLOCKCHAIN)`  
**PRE3 Allowed**: `NO`  
**Next Step Started**: `NO`  
**Stop Marker**: `WAITING_FOR_TIMESTAMP_CONFIRMATION`  

---

## 1. Executive Summary

This forensic step successfully executed the public OpenTimestamps attestation for candidate pre-registration commitment `H_PREREG_R4` (`37aa76d9d61f8fa6efd18727df3ce3b5d2850ea68dedb571cec87dc3cee77720`) using the designated isolated OTS client `~/.local/share/vixana-ots/bin/ots`.

### Key Outcomes:
1. **Preimage Integrity Verified Pre-Stamp**:
   - Reconstructed exact RFC 8785 canonical bytes of `preregistration_commit_payload_r4` (4,822 bytes).
   - `sha256sum`: `37aa76d9d61f8fa6efd18727df3ce3b5d2850ea68dedb571cec87dc3cee77720` (100% bit-exact).
2. **Designated Tooling Execution**:
   - Client path: `/home/shady/.local/share/vixana-ots/bin/ots` (v0.7.2).
   - Executable SHA-256: `4fe7a495663969c1b200df269cc49afe3897e49dddebf2b178c89ce0823a35d6`.
   - Tooling isolation: zero changes to system packages, zero changes to production repository dependencies.
3. **Public Timestamp Creation & Remote Calendar Attestation**:
   - Executed `ots stamp` at `2026-09-28T17:56:07.673552+00:00`.
   - Successfully submitted to 4 independent remote calendar servers:
     - `https://a.pool.opentimestamps.org`
     - `https://b.pool.opentimestamps.org`
     - `https://a.pool.eternitywall.com`
     - `https://ots.btc.catallaxy.com`
   - Generated detached proof file `h_prereg_r4_preimage.json.ots` (770 bytes, SHA-256: `6ec8d01f918e0840933ce69877d8fb9fa4b56ac7921ece9ce00e120954a1923f`).
4. **Detached Proof Digest Verification (`ots info`)**:
   - `ots info` confirms the proof commits **directly and exclusively** to file SHA-256:
     ```text
     File sha256 hash: 37aa76d9d61f8fa6efd18727df3ce3b5d2850ea68dedb571cec87dc3cee77720
     ```
   - Pending attestations confirmed across 4 calendar chains:
     - `https://finney.calendar.eternitywall.com`
     - `https://bob.btc.calendar.opentimestamps.org`
     - `https://btc.calendar.catallaxy.com`
     - `https://alice.btc.calendar.opentimestamps.org`
5. **Initial Verification Status (`ots verify`)**:
   - `ots verify` returned pending status awaiting next Bitcoin block confirmation.
   - Case Classification: **CASE B** (`EXTERNAL_PREREG_TIMESTAMP_SUBMITTED_PENDING_CONFIRMATION`).
6. **Receipt Artifact Recorded**:
   - Documented in [`backend/outputs/successor_preparation/successor_pre2_r4_timestamp/successor_prereg_timestamp_r4.json`](file:///home/shady/Vixana-V6-science/backend/outputs/successor_preparation/successor_pre2_r4_timestamp/successor_prereg_timestamp_r4.json).
7. **Zero Scientific Mutation & DAG Invariance**:
   - Manifest root `84c1bdf43a7bd92095798e56328a0156ab0bc178ea946fca6ac71818e25f4ef7` unchanged.
   - `H_PREREG_R4` `37aa76d9d61f8fa6efd18727df3ce3b5d2850ea68dedb571cec87dc3cee77720` unchanged.
   - All 14 conformance tests pass cleanly. 0 production source modifications.

---

## 2. Forensic Tooling and Command Evidence

### Command Execution Log
```bash
# Pre-stamp verify
sha256sum backend/outputs/successor_preparation/successor_pre2_r4_timestamp/h_prereg_r4_preimage.json
# 37aa76d9d61f8fa6efd18727df3ce3b5d2850ea68dedb571cec87dc3cee77720

# OTS Stamp Execution
/home/shady/.local/share/vixana-ots/bin/ots stamp backend/outputs/successor_preparation/successor_pre2_r4_timestamp/h_prereg_r4_preimage.json
# Start UTC: 2026-09-28T17:56:07.673552+00:00
# End UTC:   2026-09-28T17:56:10.614181+00:00
# Submitting to remote calendar https://a.pool.opentimestamps.org
# Submitting to remote calendar https://b.pool.opentimestamps.org
# Submitting to remote calendar https://a.pool.eternitywall.com
# Submitting to remote calendar https://ots.btc.catallaxy.com
# Exit code: 0

# OTS Info Inspection
/home/shady/.local/share/vixana-ots/bin/ots info backend/outputs/successor_preparation/successor_pre2_r4_timestamp/h_prereg_r4_preimage.json.ots
# File sha256 hash: 37aa76d9d61f8fa6efd18727df3ce3b5d2850ea68dedb571cec87dc3cee77720
```

---

## 3. Side Effects and Invariant Verification

- `production source modifications = 0`
- `scientific R4 artifact modifications = 0`
- `task recapture = 0`
- `dataset recapture = 0`
- `real graph construction = 0`
- `candidate survival count = 0`
- `MODEL_ADMISSIBLE population count = 0`
- `final roster = NONE`
- `custody = 0`
- `successor experiment ID = UNASSIGNED`
- `model sends = 0`
- `learner fits = 0`
- `root attestation = 0`
- `PRE3 started = NO`

Rejected historical candidates remain completely untimestamped:
- PRE2 v1 (`1e98486951394f4393727d8ce8fcd181ab84e2739ab1570316216a35260f51e2`): UNTIMESTAMPED
- PRE2-R1 (`60079b3df80f196359796f3e2e2bd2ccbfab9866c554d5386846090afd1bb651`): UNTIMESTAMPED
- PRE2-R2 (`444723b73ad3a8966f7a672eaef0aea9f779e660339847f357317464f4f074fc`): UNTIMESTAMPED
- PRE2-R3 (`d6f8a91147d7633d141c0ec2f7c8eb59d330e8d13596334d273f16c83c79b0a4`): UNTIMESTAMPED
