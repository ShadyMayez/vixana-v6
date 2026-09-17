# Vixana Baseline 2.1 — Comprehensive Normative Schema & Enum Registry

**Controlling Plan Digest:** `71f58e1a7c3a820b46bb061b4988a4340bbe69221612b87afbe4308cce3f5eb4`  

---

## 1. Master Plan Canonical Schema Crosswalk Table

| Master Plan Canonical Schema | Normative Spec Schema Name | Primary Purpose / Role | Composition / Equivalence |
|---|---|---|---|
| `BenchmarkSnapshot` | `BenchmarkSnapshot` | Dataset identity, snapshot digest, target & metric freeze. | Composes `BenchmarkManifest` + `DatasetSnapshot` via `$ref`. (Section 3.3) |
| `StudyAuthorization` | `StudyAuthorization` | Authority token binding study, protocol, and entitlements. | Section 3.1 |
| `PartitionReservation` | `PartitionReservation` | Atomic reservation lifecycle (`UNUSED -> RESERVED -> CONSUMED`). | Section 3.5 |
| `StateEvent` | `StateEvent` | Immutable pipeline run state transition log. | Canonical schema / alias for `StateTransitionRecord` (Section 3.6). |
| `CandidateRecord` | `CandidateRecord` | Trial universe candidate metrics across ALL closed trials. | Super-schema of `FinalistCandidate` (Section 3.7). |
| `FinalistCandidate` | `FinalistCandidate` | Shortlisted candidate selected via `TOP_K_V1`. | Sub-schema of `CandidateRecord` with Stage 5a status (Section 3.8). |
| `FinalistRecipe` | `FinalistRecipe` | Immutable model recipe & hyperparameters. | Section 3.9 |
| `ArtifactBuildReceipt` | `ArtifactBuildReceipt` | Builder-attested refit model artifact receipt. | Section 3.10 |
| `ConfirmationRequest` | `ConfirmationRequest` | Evaluator request for statistical confirmation scoring. | Section 3.11 |
| `ConfirmationReceipt` | `ConfirmationReceipt` | Evaluator-signed confirmation outcome receipt. | Section 3.12 |
| `TerminalRequest` | `TerminalRequest` | Protected evaluator request for touchless holdout scoring. | Canonical schema / alias for `TerminalEvalRequest` (Section 3.13). |
| `TerminalReceipt` | `TerminalReceipt` | Signed terminal holdout evaluation receipt. | Canonical schema / alias for `TerminalEvaluationReceipt` (Section 3.14). |
| `RunModelBinding` | `RunModelBinding` | Binding between study digest, finalist recipe, & build artifact. | Section 3.15 |
| `ResearchObservation` | `ResearchObservation` | Raw research observation data from agent search. | Section 3.16 |
| `ResearchValidationReceipt` | `ResearchValidationReceipt` | Audit log of validated research requests & privacy checks. | Canonical schema / alias for `ResearchGateAuditLog` (Section 3.17). |
| `AcceptanceBundle` | `AcceptanceBundle` | Complete signed multi-stage receipt lineage bundle. | Composes all upstream receipts via `$ref` (Section 3.18). |
| `StabilityCatalog` | `PreregisteredStabilityCatalog` | Preregistered metric-specific stability threshold catalog. | Section 3.19 |

---

## 2. Enum & Protocol Registry

```json
{
  "ProtocolRegistry": {
    "protocol_version": "2.1.0",
    "supported_baseline": "Vixana Baseline 2.1",
    "controlling_plan_digest": "71f58e1a7c3a820b46bb061b4988a4340bbe69221612b87afbe4308cce3f5eb4"
  },
  "RunState": ["S_INTAKE", "S_SEARCH", "S_STABILITY_CHECK", "S_FINALIST_SELECT", "S_FINALIST_FROZEN", "S_CONFIRMATION", "S_TERMINAL_ELIGIBLE", "S_TERMINAL_EVAL", "S_REPORT_FROZEN", "S_END", "S_STOP_BUDGET", "S_FAILED", "S_CANCELLED", "S_BLOCKED", "S_PAUSED_FOR_REVIEW", "S_END_UNGOVERNED"],
  "ConfirmationOutcome": ["PASS", "FAIL", "INCONCLUSIVE"],
  "Stage5GateOutcome": ["PASS", "DRIFT_DETECTED", "LEAKAGE_SUSPECTED", "BOUNDARY_VIOLATION", "MISMATCH_UNEXPLAINED", "INVALID_COMPARISON"],
  "SplitStrategy": ["stratified", "time_aware", "group_aware", "SPLIT_POLICY_UNRESOLVED"],
  "ReasonCode": ["unknown_semantics", "missing_representation", "domain_formula", "missingness_process", "feature_coverage_gap", "hpo_schema_uncertainty", "model_family_gap", "plateau", "fold_instability", "candidate_disagreement", "unsupported_capability", "external_standard"],
  "TerminalStatus": ["complete", "blocked", "timed_out", "failed", "skipped"],
  "LeakageQuarantineState": ["SAFE", "INVESTIGATE", "QUARANTINED", "CONFIRMED_LEAKAGE"],
  "ReservationLifecycleState": ["UNUSED", "RESERVED", "CONSUMED_PROTECTED", "RELEASED_UNTOUCHED", "RECLASSIFIED_TO_DEVELOPMENT"]
}
```

---

## 3. Normative JSON Schemas

## WP1 Amendment Record — `WP1-RUNTIME-IDENTITY-001`

This v13-labelled pack is deliberately amended from the frozen archive
`fd00a97aa58161b6d4562b1b7fb1a90357345a8fb2a4085d87aed01a1d8aee48` to
make runtime identity validation enforceable before RFC 8785 canonicalization
and Ed25519 signing. This is not a silent WP0 revision.

- Every `*_id` property now has a namespace pattern. The format is
  `prefix_suffix`, where `prefix` is the established identifier kind
  (`auth`, `key`, `ds`/`bs`, `man`, `res`, `tr`, `cand`, `rec`, `bld`, `req`,
  `term_rec`, `bind`, `obs`, `aud`, `bndl`, or `cat`) and `suffix` is 1–128
  URL-safe alphanumeric/underscore/hyphen characters beginning with an
  alphanumeric character. This preserves existing conforming identifiers,
  separates identifier universes, and makes the `(study_digest, event_type)`
  key's digest complement unambiguous. `study_digest` and every other
  digest-shaped identifier retain the existing strict `^[a-f0-9]{64}$`
  pattern.
- All ten Unix-millisecond timestamp fields now have minimum
  `946684800000` (2000-01-01 UTC). The prior minimum of zero admitted both
  integer seconds and milliseconds; the new floor makes the 1000x unit error
  structurally invalid while retaining the existing upper bound.

### 3.1 `StudyAuthorization`
```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "$id": "https://vixana.org/schemas/v2.1/StudyAuthorization.json",
  "title": "StudyAuthorization",
  "version": "2.1.0",
  "type": "object",
  "additionalProperties": false,
  "required": ["authorization_id", "study_digest", "dataset_snapshot_digest", "partition_commitments", "benchmark_protocol_digest", "permitted_events", "caller_identity", "caller_permissions", "immutable_lineage_digest", "protocol_version", "contingent_terminal_entitlement", "issued_timestamp", "expires_timestamp", "authority_signature", "authority_key_id"],
  "properties": {
    "authorization_id": { "type": "string", "pattern": "^auth_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$" },
    "study_digest": { "type": "string", "pattern": "^[a-f0-9]{64}$" },
    "dataset_snapshot_digest": { "type": "string", "pattern": "^[a-f0-9]{64}$" },
    "partition_commitments": {
      "type": "object",
      "additionalProperties": false,
      "required": ["search_partition_digest", "confirmation_partition_digest", "terminal_partition_digest", "search_rows", "confirmation_rows", "terminal_rows"],
      "properties": {
        "search_partition_digest": { "type": "string", "pattern": "^[a-f0-9]{64}$" },
        "confirmation_partition_digest": { "type": "string", "pattern": "^[a-f0-9]{64}$" },
        "terminal_partition_digest": { "type": "string", "pattern": "^[a-f0-9]{64}$" },
        "search_rows": { "type": "integer", "enum": [1780] },
        "confirmation_rows": { "type": "integer", "enum": [445] },
        "terminal_rows": { "type": "integer", "enum": [556] }
      }
    },
    "benchmark_protocol_digest": { "type": "string", "pattern": "^[a-f0-9]{64}$" },
    "permitted_events": {
      "type": "array",
      "minItems": 2,
      "maxItems": 2,
      "uniqueItems": true,
      "items": { "type": "string", "enum": ["CONFIRMATION_EVAL", "TERMINAL_EVAL"] }
    },
    "caller_identity": { "type": "string" },
    "caller_permissions": { "type": "array", "items": { "type": "string" } },
    "immutable_lineage_digest": { "type": "string", "pattern": "^[a-f0-9]{64}$" },
    "protocol_version": { "type": "string", "enum": ["2.1.0"] },
    "contingent_terminal_entitlement": { "type": "boolean", "enum": [true] },
    "issued_timestamp": { "type": "integer", "minimum": 946684800000, "maximum": 253402300799999, "description": "Unix epoch milliseconds; e.g. 1700000000000." },
    "expires_timestamp": { "type": "integer", "minimum": 946684800000, "maximum": 253402300799999, "description": "Unix epoch milliseconds; e.g. 1700003600000." },
    "authority_signature": { "type": "string" },
    "authority_key_id": { "type": "string", "pattern": "^key_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$" }
  }
}
```

### 3.2 `DatasetSnapshot`
```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "$id": "https://vixana.org/schemas/v2.1/DatasetSnapshot.json",
  "title": "DatasetSnapshot",
  "version": "2.1.0",
  "type": "object",
  "additionalProperties": false,
  "required": ["snapshot_id", "dataset_name", "dataset_snapshot_digest", "row_count", "column_count", "checksum"],
  "properties": {
    "snapshot_id": { "type": "string", "pattern": "^(?:ds|bs)_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$" },
    "dataset_name": { "type": "string" },
    "dataset_snapshot_digest": { "type": "string", "pattern": "^[a-f0-9]{64}$" },
    "row_count": { "type": "integer", "enum": [2781] },
    "column_count": { "type": "integer", "minimum": 1, "maximum": 9007199254740991 },
    "checksum": { "type": "string", "pattern": "^[a-f0-9]{64}$" }
  }
}
```

### 3.3 `BenchmarkSnapshot`
```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "$id": "https://vixana.org/schemas/v2.1/BenchmarkSnapshot.json",
  "title": "BenchmarkSnapshot",
  "version": "2.1.0",
  "type": "object",
  "additionalProperties": false,
  "required": ["snapshot_id", "manifest_id", "dataset_snapshot_digest", "manifest_digest", "search_row_count", "confirmation_row_count", "terminal_row_count", "row_content_commitments_digest", "split_ledger_digest", "manifest_ref", "dataset_ref", "authority_signature", "timestamp"],
  "properties": {
    "snapshot_id": { "type": "string", "pattern": "^(?:ds|bs)_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$" },
    "manifest_id": { "type": "string", "pattern": "^man_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$" },
    "dataset_snapshot_digest": { "type": "string", "pattern": "^[a-f0-9]{64}$" },
    "manifest_digest": { "type": "string", "pattern": "^[a-f0-9]{64}$" },
    "search_row_count": { "type": "integer", "enum": [1780] },
    "confirmation_row_count": { "type": "integer", "enum": [445] },
    "terminal_row_count": { "type": "integer", "enum": [556] },
    "row_content_commitments_digest": { "type": "string", "pattern": "^[a-f0-9]{64}$" },
    "split_ledger_digest": { "type": "string", "pattern": "^[a-f0-9]{64}$" },
    "manifest_ref": { "$ref": "https://vixana.org/schemas/v2.1/BenchmarkManifest.json" },
    "dataset_ref": { "$ref": "https://vixana.org/schemas/v2.1/DatasetSnapshot.json" },
    "authority_signature": { "type": "string" },
    "timestamp": { "type": "integer", "minimum": 946684800000, "maximum": 253402300799999, "description": "Unix epoch milliseconds; e.g. 1700000000000." }
  }
}
```

### 3.4 `BenchmarkManifest`
```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "$id": "https://vixana.org/schemas/v2.1/BenchmarkManifest.json",
  "title": "BenchmarkManifest",
  "version": "2.1.0",
  "type": "object",
  "additionalProperties": false,
  "required": ["manifest_id", "dataset_name", "target_col", "task_type", "primary_metric", "development_data_hash", "search_fold_protocol", "split_mode_identity", "governance_thresholds"],
  "properties": {
    "manifest_id": { "type": "string", "pattern": "^man_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$" },
    "dataset_name": { "type": "string" },
    "target_col": { "type": "string" },
    "task_type": { "type": "string", "enum": ["binary", "multiclass", "regression"] },
    "primary_metric": { "type": "string" },
    "development_data_hash": { "type": "string", "pattern": "^[a-f0-9]{64}$" },
    "search_fold_protocol": { "type": "object", "additionalProperties": { "$ref": "#/definitions/CanonicalJSONValue" } },
    "split_mode_identity": { "type": "string" },
    "governance_thresholds": {
      "type": "object",
      "additionalProperties": false,
      "required": ["min_practical_delta", "criterion_ref", "resource_budget"],
      "properties": {
        "min_practical_delta": { "type": "number" },
        "criterion_ref": { "type": ["object", "null"], "additionalProperties": { "$ref": "#/definitions/CanonicalJSONValue" } },
        "resource_budget": { "type": "object", "additionalProperties": false, "required": ["max_wall_seconds", "max_vram_mb"], "properties": { "max_wall_seconds": { "type": "number" }, "max_vram_mb": { "type": "number" } } }
      }
    }
  },
  "definitions": {
    "CanonicalJSONValue": {
      "anyOf": [
        { "type": "null" },
        { "type": "boolean" },
        { "type": "string" },
        { "type": "number", "minimum": -9007199254740991, "maximum": 9007199254740991 },
        { "type": "array", "items": { "$ref": "#/definitions/CanonicalJSONValue" } },
        { "type": "object", "additionalProperties": { "$ref": "#/definitions/CanonicalJSONValue" } }
      ]
    }
  }
}
```

### 3.5 `PartitionReservation`
```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "$id": "https://vixana.org/schemas/v2.1/PartitionReservation.json",
  "title": "PartitionReservation",
  "version": "2.1.0",
  "type": "object",
  "additionalProperties": false,
  "required": ["reservation_id", "partition_hash", "study_digest", "event_type", "lifecycle_state", "predecessor_state", "successor_state", "authority_identity", "authority_signature", "reserved_timestamp"],
  "properties": {
    "reservation_id": { "type": "string", "pattern": "^res_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$" },
    "partition_hash": { "type": "string", "pattern": "^[a-f0-9]{64}$" },
    "study_digest": { "type": "string", "pattern": "^[a-f0-9]{64}$" },
    "event_type": { "type": "string", "enum": ["CONFIRMATION_EVAL", "TERMINAL_EVAL"] },
    "lifecycle_state": { "type": "string", "enum": ["UNUSED", "RESERVED", "CONSUMED_PROTECTED", "RELEASED_UNTOUCHED", "RECLASSIFIED_TO_DEVELOPMENT"] },
    "predecessor_state": { "type": "string", "enum": ["UNUSED", "RESERVED"] },
    "successor_state": { "type": "string", "enum": ["RESERVED", "CONSUMED_PROTECTED", "RELEASED_UNTOUCHED", "RECLASSIFIED_TO_DEVELOPMENT"] },
    "authority_identity": { "type": "string" },
    "authority_signature": { "type": "string" },
    "reserved_timestamp": { "type": "integer", "minimum": 946684800000, "maximum": 253402300799999, "description": "Unix epoch milliseconds; e.g. 1700000000000." }
  }
}
```

### 3.6 `StateEvent` (Canonical Schema / `StateTransitionRecord`)
```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "$id": "https://vixana.org/schemas/v2.1/StateEvent.json",
  "title": "StateEvent",
  "version": "2.1.0",
  "type": "object",
  "additionalProperties": false,
  "required": ["transition_id", "from_state", "to_state", "timestamp", "reason"],
  "properties": {
    "transition_id": { "type": "string", "pattern": "^tr_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$" },
    "from_state": { "type": "string", "enum": ["S_INTAKE", "S_SEARCH", "S_STABILITY_CHECK", "S_FINALIST_SELECT", "S_FINALIST_FROZEN", "S_CONFIRMATION", "S_TERMINAL_ELIGIBLE", "S_TERMINAL_EVAL", "S_REPORT_FROZEN", "S_END", "S_STOP_BUDGET", "S_FAILED", "S_CANCELLED", "S_BLOCKED", "S_PAUSED_FOR_REVIEW", "S_END_UNGOVERNED"] },
    "to_state": { "type": "string", "enum": ["S_INTAKE", "S_SEARCH", "S_STABILITY_CHECK", "S_FINALIST_SELECT", "S_FINALIST_FROZEN", "S_CONFIRMATION", "S_TERMINAL_ELIGIBLE", "S_TERMINAL_EVAL", "S_REPORT_FROZEN", "S_END", "S_STOP_BUDGET", "S_FAILED", "S_CANCELLED", "S_BLOCKED", "S_PAUSED_FOR_REVIEW", "S_END_UNGOVERNED"] },
    "timestamp": { "type": "integer", "minimum": 946684800000, "maximum": 253402300799999, "description": "Unix epoch milliseconds; e.g. 1700000000000." },
    "reason": { "type": "string" }
  }
}
```

### 3.7 `CandidateRecord`
```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "$id": "https://vixana.org/schemas/v2.1/CandidateRecord.json",
  "title": "CandidateRecord",
  "version": "2.1.0",
  "type": "object",
  "additionalProperties": false,
  "required": ["candidate_id", "candidate_hash", "model_family", "primary_metric_name", "status"],
  "properties": {
    "candidate_id": { "type": "string", "pattern": "^cand_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$" },
    "candidate_hash": { "type": "string", "pattern": "^[a-f0-9]{64}$" },
    "model_family": { "type": "string" },
    "primary_metric_name": { "type": "string" },
    "primary_metric_value": { "type": ["number", "null"] },
    "fold_scores": { "type": ["array", "null"], "items": { "type": "number" } },
    "status": { "type": "string", "enum": ["EVALUATED", "FAILED", "TIMED_OUT", "QUARANTINED"] },
    "failure_reason": { "type": "string" }
  },
  "oneOf": [
    {
      "properties": { "status": { "enum": ["EVALUATED"] } },
      "required": ["primary_metric_value", "fold_scores"]
    },
    {
      "properties": { "status": { "enum": ["FAILED", "TIMED_OUT", "QUARANTINED"] } },
      "required": ["failure_reason"]
    }
  ]
}
```

### 3.8 `FinalistCandidate`
```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "$id": "https://vixana.org/schemas/v2.1/FinalistCandidate.json",
  "title": "FinalistCandidate",
  "version": "2.1.0",
  "type": "object",
  "additionalProperties": false,
  "required": ["candidate_id", "candidate_hash", "model_family", "primary_metric_name", "primary_metric_value", "fold_scores", "status", "calibration_error", "complexity_proxy", "stage5a_status"],
  "properties": {
    "candidate_id": { "type": "string", "pattern": "^cand_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$" },
    "candidate_hash": { "type": "string", "pattern": "^[a-f0-9]{64}$" },
    "model_family": { "type": "string" },
    "primary_metric_name": { "type": "string" },
    "primary_metric_value": { "type": "number" },
    "fold_scores": { "type": "array", "items": { "type": "number" } },
    "status": { "type": "string", "enum": ["EVALUATED"] },
    "calibration_error": { "type": "number" },
    "complexity_proxy": { "type": "integer", "minimum": 0, "maximum": 9007199254740991 },
    "stage5a_status": { "type": "string", "enum": ["PASS"] }
  }
}
```

### 3.9 `FinalistRecipe`
```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "$id": "https://vixana.org/schemas/v2.1/FinalistRecipe.json",
  "title": "FinalistRecipe",
  "version": "2.1.0",
  "type": "object",
  "additionalProperties": false,
  "required": ["recipe_id", "model_family", "hyperparameters", "feature_plan", "recipe_digest"],
  "properties": {
    "recipe_id": { "type": "string", "pattern": "^rec_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$" },
    "model_family": { "type": "string" },
    "hyperparameters": { "type": "object", "additionalProperties": { "$ref": "#/definitions/CanonicalJSONValue" } },
    "feature_plan": { "type": "object", "additionalProperties": { "$ref": "#/definitions/CanonicalJSONValue" } },
    "recipe_digest": { "type": "string", "pattern": "^[a-f0-9]{64}$" }
  },
  "definitions": {
    "CanonicalJSONValue": {
      "anyOf": [
        { "type": "null" },
        { "type": "boolean" },
        { "type": "string" },
        { "type": "number", "minimum": -9007199254740991, "maximum": 9007199254740991 },
        { "type": "array", "items": { "$ref": "#/definitions/CanonicalJSONValue" } },
        { "type": "object", "additionalProperties": { "$ref": "#/definitions/CanonicalJSONValue" } }
      ]
    }
  }
}
```

### 3.10 `ArtifactBuildReceipt`
```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "$id": "https://vixana.org/schemas/v2.1/ArtifactBuildReceipt.json",
  "title": "ArtifactBuildReceipt",
  "version": "2.1.0",
  "type": "object",
  "additionalProperties": false,
  "required": ["build_receipt_id", "finalist_recipe_digest", "artifact_digest", "builder_identity", "refit_policy", "build_timestamp", "builder_signature"],
  "properties": {
    "build_receipt_id": { "type": "string", "pattern": "^bld_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$" },
    "finalist_recipe_digest": { "type": "string", "pattern": "^[a-f0-9]{64}$" },
    "artifact_digest": { "type": "string", "pattern": "^[a-f0-9]{64}$" },
    "builder_identity": { "type": "string" },
    "refit_policy": { "type": "string" },
    "build_timestamp": { "type": "integer", "minimum": 946684800000, "maximum": 253402300799999, "description": "Unix epoch milliseconds; e.g. 1700000000000." },
    "builder_signature": { "type": "string" }
  }
}
```

### 3.11 `ConfirmationRequest`
```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "$id": "https://vixana.org/schemas/v2.1/ConfirmationRequest.json",
  "title": "ConfirmationRequest",
  "version": "2.1.0",
  "type": "object",
  "additionalProperties": false,
  "required": ["request_id", "study_digest", "reservation_id", "artifact_digest", "authorization_id", "protocol_version", "predecessor_state", "build_receipt_id", "finalist_recipe_id", "idempotency_hash", "timestamp"],
  "properties": {
    "request_id": { "type": "string", "pattern": "^req_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$" },
    "study_digest": { "type": "string", "pattern": "^[a-f0-9]{64}$" },
    "reservation_id": { "type": "string", "pattern": "^res_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$" },
    "artifact_digest": { "type": "string", "pattern": "^[a-f0-9]{64}$" },
    "authorization_id": { "type": "string", "pattern": "^auth_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$" },
    "protocol_version": { "type": "string", "enum": ["2.1.0"] },
    "predecessor_state": { "type": "string", "enum": ["S_FINALIST_FROZEN"] },
    "build_receipt_id": { "type": "string", "pattern": "^bld_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$" },
    "finalist_recipe_id": { "type": "string", "pattern": "^rec_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$" },
    "idempotency_hash": { "type": "string", "pattern": "^[a-f0-9]{64}$" },
    "timestamp": { "type": "integer", "minimum": 946684800000, "maximum": 253402300799999, "description": "Unix epoch milliseconds; e.g. 1700000000000." }
  }
}
```

### 3.12 `ConfirmationReceipt`
```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "$id": "https://vixana.org/schemas/v2.1/ConfirmationReceipt.json",
  "title": "ConfirmationReceipt",
  "version": "2.1.0",
  "type": "object",
  "additionalProperties": false,
  "required": ["receipt_id", "study_digest", "authorization_id", "reservation_id", "manifest_digest", "finalist_recipe_digest", "build_receipt_id", "artifact_digest", "idempotency_hash", "event_type", "outcome", "primary_metric", "transaction_counters", "receipt_hash", "prior_receipt_hash", "evaluator_signature", "evaluator_key_id"],
  "properties": {
    "receipt_id": { "type": "string", "pattern": "^(?:rec|term_rec)_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$" },
    "study_digest": { "type": "string", "pattern": "^[a-f0-9]{64}$" },
    "authorization_id": { "type": "string", "pattern": "^auth_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$" },
    "reservation_id": { "type": "string", "pattern": "^res_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$" },
    "manifest_digest": { "type": "string", "pattern": "^[a-f0-9]{64}$" },
    "finalist_recipe_digest": { "type": "string", "pattern": "^[a-f0-9]{64}$" },
    "build_receipt_id": { "type": "string", "pattern": "^bld_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$" },
    "artifact_digest": { "type": "string", "pattern": "^[a-f0-9]{64}$" },
    "idempotency_hash": { "type": "string", "pattern": "^[a-f0-9]{64}$" },
    "event_type": { "type": "string", "enum": ["CONFIRMATION_EVAL"] },
    "outcome": { "type": "string", "enum": ["PASS", "FAIL", "INCONCLUSIVE"] },
    "primary_metric": { "type": "string" },
    "confirmation_score": { "type": ["number", "null"] },
    "inconclusive_reason": { "type": "string" },
    "transaction_counters": {
      "type": "object",
      "additionalProperties": false,
      "required": ["inference_counter", "prediction_counter", "scoring_counter", "receipt_counter"],
      "properties": {
        "inference_counter": { "type": "integer" },
        "prediction_counter": { "type": "integer" },
        "scoring_counter": { "type": "integer" },
        "receipt_counter": { "type": "integer" }
      }
    },
    "receipt_hash": { "type": "string", "pattern": "^[a-f0-9]{64}$" },
    "prior_receipt_hash": { "type": "string" },
    "evaluator_signature": { "type": "string" },
    "evaluator_key_id": { "type": "string", "pattern": "^key_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$" }
  },
  "oneOf": [
    {
      "properties": { "outcome": { "enum": ["PASS", "FAIL"] } },
      "required": ["confirmation_score"]
    },
    {
      "properties": { "outcome": { "enum": ["INCONCLUSIVE"] } },
      "required": ["inconclusive_reason"]
    }
  ]
}
```

### 3.13 `TerminalRequest`
```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "$id": "https://vixana.org/schemas/v2.1/TerminalRequest.json",
  "title": "TerminalRequest",
  "version": "2.1.0",
  "type": "object",
  "additionalProperties": false,
  "required": ["request_id", "study_digest", "authorization_id", "reservation_id", "candidate_artifact_digest", "manifest_digest", "benchmark_protocol_digest", "protocol_version", "predecessor_state", "build_receipt_id", "finalist_recipe_id", "confirmation_receipt_id", "confirmation_receipt_hash", "confirmation_outcome", "contingent_terminal_entitlement", "idempotency_hash"],
  "properties": {
    "request_id": { "type": "string", "pattern": "^req_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$" },
    "study_digest": { "type": "string", "pattern": "^[a-f0-9]{64}$" },
    "authorization_id": { "type": "string", "pattern": "^auth_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$" },
    "reservation_id": { "type": "string", "pattern": "^res_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$" },
    "candidate_artifact_digest": { "type": "string", "pattern": "^[a-f0-9]{64}$" },
    "manifest_digest": { "type": "string", "pattern": "^[a-f0-9]{64}$" },
    "benchmark_protocol_digest": { "type": "string", "pattern": "^[a-f0-9]{64}$" },
    "protocol_version": { "type": "string", "enum": ["2.1.0"] },
    "predecessor_state": { "type": "string", "enum": ["S_TERMINAL_ELIGIBLE"] },
    "build_receipt_id": { "type": "string", "pattern": "^bld_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$" },
    "finalist_recipe_id": { "type": "string", "pattern": "^rec_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$" },
    "confirmation_receipt_id": { "type": "string", "pattern": "^rec_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$" },
    "confirmation_receipt_hash": { "type": "string", "pattern": "^[a-f0-9]{64}$" },
    "confirmation_outcome": { "type": "string", "enum": ["PASS"] },
    "contingent_terminal_entitlement": { "type": "boolean", "enum": [true] },
    "idempotency_hash": { "type": "string", "pattern": "^[a-f0-9]{64}$" }
  }
}
```

### 3.14 `TerminalReceipt`
```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "$id": "https://vixana.org/schemas/v2.1/TerminalReceipt.json",
  "title": "TerminalReceipt",
  "version": "2.1.0",
  "type": "object",
  "additionalProperties": false,
  "required": ["receipt_id", "study_digest", "authorization_id", "reservation_id", "manifest_digest", "finalist_recipe_digest", "build_receipt_id", "confirmation_receipt_id", "artifact_digest", "idempotency_hash", "event_type", "primary_metric", "terminal_score", "ci95_lower", "ci95_upper", "transaction_counters", "receipt_hash", "prior_receipt_hash", "evaluator_signature", "evaluator_key_id"],
  "properties": {
    "receipt_id": { "type": "string", "pattern": "^(?:rec|term_rec)_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$" },
    "study_digest": { "type": "string", "pattern": "^[a-f0-9]{64}$" },
    "authorization_id": { "type": "string", "pattern": "^auth_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$" },
    "reservation_id": { "type": "string", "pattern": "^res_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$" },
    "manifest_digest": { "type": "string", "pattern": "^[a-f0-9]{64}$" },
    "finalist_recipe_digest": { "type": "string", "pattern": "^[a-f0-9]{64}$" },
    "build_receipt_id": { "type": "string", "pattern": "^bld_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$" },
    "confirmation_receipt_id": { "type": "string", "pattern": "^rec_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$" },
    "artifact_digest": { "type": "string", "pattern": "^[a-f0-9]{64}$" },
    "idempotency_hash": { "type": "string", "pattern": "^[a-f0-9]{64}$" },
    "event_type": { "type": "string", "enum": ["TERMINAL_EVAL"] },
    "primary_metric": { "type": "string" },
    "terminal_score": { "type": "number" },
    "ci95_lower": { "type": "number" },
    "ci95_upper": { "type": "number" },
    "transaction_counters": {
      "type": "object",
      "additionalProperties": false,
      "required": ["inference_counter", "prediction_counter", "scoring_counter", "receipt_counter"],
      "properties": {
        "inference_counter": { "type": "integer" },
        "prediction_counter": { "type": "integer" },
        "scoring_counter": { "type": "integer" },
        "receipt_counter": { "type": "integer" }
      }
    },
    "receipt_hash": { "type": "string", "pattern": "^[a-f0-9]{64}$" },
    "prior_receipt_hash": { "type": "string", "pattern": "^[a-f0-9]{64}$" },
    "evaluator_signature": { "type": "string" },
    "evaluator_key_id": { "type": "string", "pattern": "^key_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$" }
  }
}
```

### 3.15 `RunModelBinding`
```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "$id": "https://vixana.org/schemas/v2.1/RunModelBinding.json",
  "title": "RunModelBinding",
  "version": "2.1.0",
  "type": "object",
  "additionalProperties": false,
  "required": ["binding_id", "study_digest", "finalist_recipe_digest", "artifact_digest", "bound_timestamp"],
  "properties": {
    "binding_id": { "type": "string", "pattern": "^bind_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$" },
    "study_digest": { "type": "string", "pattern": "^[a-f0-9]{64}$" },
    "finalist_recipe_digest": { "type": "string", "pattern": "^[a-f0-9]{64}$" },
    "artifact_digest": { "type": "string", "pattern": "^[a-f0-9]{64}$" },
    "bound_timestamp": { "type": "integer", "minimum": 946684800000, "maximum": 253402300799999, "description": "Unix epoch milliseconds; e.g. 1700000000000." }
  }
}
```

### 3.16 `ResearchObservation`
```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "$id": "https://vixana.org/schemas/v2.1/ResearchObservation.json",
  "title": "ResearchObservation",
  "version": "2.1.0",
  "type": "object",
  "additionalProperties": false,
  "required": ["observation_id", "agent_name", "query_text", "retrieved_url", "raw_content_hash", "timestamp"],
  "properties": {
    "observation_id": { "type": "string", "pattern": "^obs_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$" },
    "agent_name": { "type": "string" },
    "query_text": { "type": "string" },
    "retrieved_url": { "type": "string" },
    "raw_content_hash": { "type": "string", "pattern": "^[a-f0-9]{64}$" },
    "timestamp": { "type": "integer", "minimum": 946684800000, "maximum": 253402300799999, "description": "Unix epoch milliseconds; e.g. 1700000000000." }
  }
}
```

### 3.17 `ResearchValidationReceipt`
```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "$id": "https://vixana.org/schemas/v2.1/ResearchValidationReceipt.json",
  "title": "ResearchValidationReceipt",
  "version": "2.1.0",
  "type": "object",
  "additionalProperties": false,
  "required": ["audit_id", "request_id", "decision", "privacy_passed", "timestamp"],
  "properties": {
    "audit_id": { "type": "string", "pattern": "^aud_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$" },
    "request_id": { "type": "string", "pattern": "^req_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$" },
    "decision": { "type": "string", "enum": ["approved", "rejected"] },
    "privacy_passed": { "type": "boolean" },
    "timestamp": { "type": "integer", "minimum": 946684800000, "maximum": 253402300799999, "description": "Unix epoch milliseconds; e.g. 1700000000000." }
  }
}
```

### 3.18 `AcceptanceBundle`
```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "$id": "https://vixana.org/schemas/v2.1/AcceptanceBundle.json",
  "title": "AcceptanceBundle",
  "version": "2.1.0",
  "type": "object",
  "additionalProperties": false,
  "required": ["bundle_id", "study_digest", "authorization_receipt", "benchmark_snapshot", "confirmation_reservation", "terminal_reservation", "finalist_recipe", "model_binding", "build_receipt", "confirmation_request", "confirmation_receipt", "terminal_request", "terminal_receipt", "bundle_signature"],
  "properties": {
    "bundle_id": { "type": "string", "pattern": "^bndl_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$" },
    "study_digest": { "type": "string", "pattern": "^[a-f0-9]{64}$" },
    "authorization_receipt": { "$ref": "https://vixana.org/schemas/v2.1/StudyAuthorization.json" },
    "benchmark_snapshot": { "$ref": "https://vixana.org/schemas/v2.1/BenchmarkSnapshot.json" },
    "confirmation_reservation": { "$ref": "https://vixana.org/schemas/v2.1/PartitionReservation.json" },
    "terminal_reservation": { "$ref": "https://vixana.org/schemas/v2.1/PartitionReservation.json" },
    "finalist_recipe": { "$ref": "https://vixana.org/schemas/v2.1/FinalistRecipe.json" },
    "model_binding": { "$ref": "https://vixana.org/schemas/v2.1/RunModelBinding.json" },
    "build_receipt": { "$ref": "https://vixana.org/schemas/v2.1/ArtifactBuildReceipt.json" },
    "confirmation_request": { "$ref": "https://vixana.org/schemas/v2.1/ConfirmationRequest.json" },
    "confirmation_receipt": { "$ref": "https://vixana.org/schemas/v2.1/ConfirmationReceipt.json" },
    "terminal_request": { "$ref": "https://vixana.org/schemas/v2.1/TerminalRequest.json" },
    "terminal_receipt": { "$ref": "https://vixana.org/schemas/v2.1/TerminalReceipt.json" },
    "bundle_signature": { "type": "string" }
  }
}
```

### 3.19 `PreregisteredStabilityCatalog`
```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "$id": "https://vixana.org/schemas/v2.1/PreregisteredStabilityCatalog.json",
  "title": "PreregisteredStabilityCatalog",
  "version": "2.1.0",
  "type": "object",
  "additionalProperties": false,
  "required": ["catalog_id", "metric_name", "preregistered_std_threshold", "evidence_digest"],
  "properties": {
    "catalog_id": { "type": "string", "pattern": "^cat_[A-Za-z0-9][A-Za-z0-9_-]{0,127}$" },
    "metric_name": { "type": "string" },
    "preregistered_std_threshold": { "type": "number" },
    "evidence_digest": { "type": "string", "pattern": "^[a-f0-9]{64}$" }
  }
}
```
