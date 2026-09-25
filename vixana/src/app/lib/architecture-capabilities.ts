import type {
  ArchitectureCapabilities,
  ArchitectureCapability,
  ArchitectureMode,
} from "../types/workspace";

export function architectureCapability(
  capabilities: ArchitectureCapabilities | null,
  architecture: ArchitectureMode,
): ArchitectureCapability | undefined {
  return capabilities?.architectures.find(
    (entry) => entry.architecture === architecture,
  );
}

export function isArchitectureSelectable(
  capabilities: ArchitectureCapabilities | null,
  architecture: ArchitectureMode,
): boolean {
  return architectureCapability(capabilities, architecture)?.selectable === true;
}

export function isStoredArchitectureDisplayable(
  architecture: ArchitectureMode | null | undefined,
): boolean {
  return typeof architecture === "string" && architecture.trim().length > 0;
}

export function architectureSupportsTask(
  capability: ArchitectureCapability | undefined,
  task: string,
): boolean {
  if (!capability) return false;
  return (
    capability.supported_task_types.length === 0 ||
    capability.supported_task_types.includes(task)
  );
}
