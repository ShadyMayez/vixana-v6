import assert from "node:assert/strict";
import test from "node:test";

import {
  architectureCapability,
  architectureSupportsTask,
  isArchitectureSelectable,
  isStoredArchitectureDisplayable,
} from "./architecture-capabilities.ts";
import type {
  ArchitectureCapabilities,
  ArchitectureCapability,
  ArchitectureMode,
} from "../types/workspace";

const capability = (
  architecture: ArchitectureMode,
  selectable: boolean,
): ArchitectureCapability => ({
  architecture,
  known: true,
  rollout_eligible: true,
  authorized: selectable,
  runtime_capable: selectable,
  selectable,
  adapter_identity: null,
  adapter_contract_version: null,
  supported_task_types: ["classification"],
});

const serverState: ArchitectureCapabilities = {
  schema_version: "vixana.architecture-capabilities/1.0",
  descriptive_only: true,
  default_architecture: "v5_pipeline",
  known_architectures: ["v4_pipeline", "v5_pipeline", "v6_pipeline", "future"],
  selectable_architectures: ["v5_pipeline"],
  rollout_state: "V5_DEFAULT_V6_OPT_IN",
  migration_policy_identity: "migration:test",
  migration_policy_version: "1.0.0",
  v6_real_execution_authorized: false,
  v6_runtime_capable: false,
  supported_status_schema_versions: ["vixana.architecture-status/1.0"],
  architectures: [capability("v5_pipeline", true), capability("v6_pipeline", false)],
};

test("selectability comes only from an explicit server capability entry", () => {
  assert.equal(isArchitectureSelectable(serverState, "v5_pipeline"), true);
  assert.equal(isArchitectureSelectable(serverState, "v6_pipeline"), false);
  assert.equal(isArchitectureSelectable(serverState, "v4_pipeline"), false);
  assert.equal(isArchitectureSelectable(serverState, "future"), false);
});

test("no capability response fails closed for every new-run architecture", () => {
  assert.equal(isArchitectureSelectable(null, "v4_pipeline"), false);
  assert.equal(isArchitectureSelectable(null, "v5_pipeline"), false);
  assert.equal(isArchitectureSelectable(null, "v6_pipeline"), false);
  assert.equal(isArchitectureSelectable(null, "future"), false);
});

test("empty or merely known capability state cannot manufacture selectability", () => {
  const emptyState = { ...serverState, architectures: [], selectable_architectures: [] };
  assert.equal(isArchitectureSelectable(emptyState, "v5_pipeline"), false);
  assert.equal(emptyState.known_architectures.includes("v5_pipeline"), true);
});

test("explicit server capability controls V5 and V6 selectability", () => {
  const explicit = {
    ...serverState,
    architectures: [
      capability("v5_pipeline", false),
      capability("v6_pipeline", true),
    ],
  };
  assert.equal(isArchitectureSelectable(serverState, "v5_pipeline"), true);
  assert.equal(isArchitectureSelectable(explicit, "v5_pipeline"), false);
  assert.equal(isArchitectureSelectable(explicit, "v6_pipeline"), true);
});

test("stored unknown architecture remains displayable without launch authority", () => {
  assert.equal(isStoredArchitectureDisplayable("historical_custom_v3"), true);
  assert.equal(isArchitectureSelectable(null, "historical_custom_v3"), false);
});

test("task support also requires an explicit capability", () => {
  const selected = architectureCapability(serverState, "v5_pipeline");
  assert.equal(architectureSupportsTask(selected, "classification"), true);
  assert.equal(architectureSupportsTask(selected, "regression"), false);
  assert.equal(architectureSupportsTask(undefined, "classification"), false);
});
