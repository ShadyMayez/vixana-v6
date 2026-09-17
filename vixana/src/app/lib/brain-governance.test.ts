import { describe, expect, it } from "vitest";

import { normalizeBrainGovernance, sanitizeArtifactName, sanitizeGovernanceText } from "./brain-governance";

describe("brain governance normalizer", () => {
  it("extracts safe governance decisions from nested input", () => {
    const summary = normalizeBrainGovernance({
      stage: "stage_2_modeling",
      governance_summary: { governanceMode: true, governanceModeLabel: "On" },
      best_score: 0.91,
      target_score: 0.9,
      god_supervisor_decision: { decision: "stop_target_met", next_action: "export_keeper_model" },
      context_quality_report: { decision: "pass", scores: { relevance: 0.9 } },
      context_rot_report: { decision: "clean", rot_types: ["none"] },
      loop_progress_report: { decision: "target_met" },
      loop_termination_report: { decision: "stop_target_met" },
      specification_corpus_report: { decision: "advisory_only" },
      stage_3_gate_report: { gate_passed: false, locked_reason: "target_met" },
      artifacts: { trace: "/home/shady/Vixana/backend/outputs/run_1/trace.jsonl" },
    });

    expect(summary.activeStage).toBe("stage_2_modeling");
    expect(summary.governanceMode).toBe(true);
    expect(summary.governanceModeLabel).toBe("On");
    expect(summary.contextQualityStatus).toBe("pass");
    expect(summary.contextRotStatus).toBe("clean");
    expect(summary.loopProgressDecision).toBe("target_met");
    expect(summary.bestModelTargetMet).toBe(true);
    expect(summary.artifacts).toEqual(["trace.jsonl"]);
  });

  it("redacts private text and long logs", () => {
    const text = sanitizeGovernanceText("email shady@example.com token=abc /home/shady/project/train.csv " + "x".repeat(240));

    expect(text).toContain("[redacted]");
    expect(text).toContain("[redacted-path]");
    expect(text).not.toContain("shady@example.com");
    expect(text).not.toContain("train.csv");
    expect(text.length).toBeLessThanOrEqual(180);
  });

  it("returns basename-only artifact labels", () => {
    expect(sanitizeArtifactName("/home/shady/Vixana/backend/outputs/run_1/context_quality_report.json")).toBe("context_quality_report.json");
    expect(sanitizeArtifactName("C:\\Users\\shady\\secret\\submission.csv")).toBe("[redacted-file]");
  });

  it("does not crash when fields are missing", () => {
    const summary = normalizeBrainGovernance(null);

    expect(summary.governanceMode).toBeNull();
    expect(summary.governanceModeLabel).toBe("Not available yet");
    expect(summary.stage3GatePassed).toBeNull();
    expect(summary.artifacts).toEqual([]);
  });

  it("reads off mode from snake_case response fields", () => {
    const summary = normalizeBrainGovernance({
      governance_mode: "off",
      governance_mode_label: "Off",
    });

    expect(summary.governanceMode).toBe(false);
    expect(summary.governanceModeLabel).toBe("Off");
  });
});
