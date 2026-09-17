import { AlertTriangle, BrainCircuit, CheckCircle2, LockKeyhole, Route, ShieldCheck } from "lucide-react";
import type { ReactNode } from "react";

import { normalizeBrainGovernance, sanitizeGovernanceText } from "../../lib/brain-governance";

type BrainV2GovernancePanelProps = {
  data?: unknown;
  title?: string;
  compact?: boolean;
};

const NOT_AVAILABLE = "Not available yet";

function display(value: unknown) {
  const safe = sanitizeGovernanceText(value);
  return safe || NOT_AVAILABLE;
}

function statusTone(value: unknown) {
  const text = String(value || "").toLowerCase();
  if (text.includes("pass") || text.includes("clean") || text.includes("target_met") || text.includes("met")) {
    return "border-emerald-300/24 bg-emerald-300/10 text-emerald-100";
  }
  if (text.includes("block") || text.includes("fail") || text.includes("stop") || text.includes("locked")) {
    return "border-amber-300/24 bg-amber-300/10 text-amber-100";
  }
  return "border-white/12 bg-white/[0.04] text-white/70";
}

function formatScore(value: unknown) {
  if (value === null || value === undefined || value === "") return NOT_AVAILABLE;
  const numeric = typeof value === "number" ? value : Number(value);
  if (Number.isFinite(numeric)) return `${(numeric * 100).toFixed(2)}%`;
  return display(value);
}

function Field({ label, value }: { label: string; value: unknown }) {
  return (
    <div className="rounded-2xl border border-white/10 bg-black/20 px-3 py-2.5">
      <div className="text-[10px] uppercase tracking-[0.24em] text-white/35">{label}</div>
      <div className="mt-1 text-sm font-medium text-white/85">{display(value)}</div>
    </div>
  );
}

function Badge({ children, tone }: { children: ReactNode; tone?: string }) {
  return (
    <span className={`inline-flex rounded-full border px-3 py-1 text-xs ${tone || "border-white/12 bg-white/[0.04] text-white/60"}`}>
      {children}
    </span>
  );
}

export function BrainV2GovernancePanel({ data, title = "Brain V2 Governance", compact = false }: BrainV2GovernancePanelProps) {
  const summary = normalizeBrainGovernance(data);
  const qualityScores = Object.entries(summary.contextQualityScores || {});
  const artifacts = summary.artifacts || [];
  const warnings = summary.warnings || [];
  const stage3Label =
    summary.stage3GatePassed === true
      ? "Gate passed"
      : summary.stage3GatePassed === false
        ? "Locked"
        : NOT_AVAILABLE;
  const keeperTarget =
    summary.bestModelTargetMet === true
      ? "Target met"
      : summary.bestModelTargetMet === false
        ? "Target not met"
        : NOT_AVAILABLE;

  return (
    <section className="rounded-[1.6rem] border border-indigo-300/18 bg-[radial-gradient(circle_at_top_left,rgba(129,140,248,0.16),transparent_36%),rgba(255,255,255,0.035)] p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-[11px] uppercase tracking-[0.32em] text-indigo-100/55">Context / Loop / Intent / Specification</p>
          <h3 className="mt-1 flex items-center gap-2 text-lg font-semibold text-white">
            <BrainCircuit className="h-4 w-4 text-indigo-100/80" />
            {title}
          </h3>
          <p className="mt-2 max-w-[42rem] text-sm leading-6 text-indigo-100/62">
            Advisory governance only. This panel never promotes models, changes scores, exports artifacts, or shows raw/private data.
          </p>
        </div>
        <Badge tone={statusTone(summary.specificationValidationStatus)}>
          Spec: {display(summary.specificationValidationStatus)}
        </Badge>
      </div>
      <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-white/10 bg-black/20 px-4 py-3">
        <div>
          <p className="text-[10px] uppercase tracking-[0.26em] text-white/35">Governance Mode</p>
          <p className="mt-1 text-sm font-semibold text-white/82">{display(summary.governanceModeLabel)}</p>
        </div>
        <Badge tone={summary.governanceMode === false ? "border-amber-300/24 bg-amber-300/10 text-amber-100" : "border-emerald-300/24 bg-emerald-300/10 text-emerald-100"}>
          {summary.governanceMode === false ? "Off" : summary.governanceMode === true ? "On" : "Unknown"}
        </Badge>
      </div>
      {summary.governanceMode === false && (
        <p className="mt-3 rounded-2xl border border-amber-300/20 bg-amber-300/10 px-4 py-3 text-xs leading-5 text-amber-100/75">
          Governance artifacts are not generated while Governance Mode is off.
        </p>
      )}

      <div className="mt-4 grid gap-3 lg:grid-cols-3">
        <div className="rounded-2xl border border-white/10 bg-black/20 p-4">
          <div className="flex items-center gap-2 text-[11px] uppercase tracking-[0.24em] text-white/35">
            <ShieldCheck className="h-3.5 w-3.5" />
            Context
          </div>
          <div className="mt-3 flex flex-wrap gap-2">
            <Badge tone={statusTone(summary.contextQualityStatus)}>Quality: {display(summary.contextQualityStatus)}</Badge>
            <Badge tone={statusTone(summary.contextRotStatus)}>Rot: {display(summary.contextRotStatus)}</Badge>
          </div>
          {qualityScores.length > 0 && (
            <div className="mt-3 grid gap-2">
              {qualityScores.slice(0, 4).map(([key, value]) => (
                <div key={key} className="flex items-center justify-between gap-3 text-xs">
                  <span className="capitalize text-white/45">{display(key).replace(/_/g, " ")}</span>
                  <span className="text-white/78">{typeof value === "number" ? value.toFixed(2) : display(value)}</span>
                </div>
              ))}
            </div>
          )}
          {summary.contextRotTypes && summary.contextRotTypes.length > 0 && (
            <p className="mt-3 text-xs leading-5 text-white/48">Rot types: {summary.contextRotTypes.map(display).join(", ")}</p>
          )}
        </div>

        <div className="rounded-2xl border border-white/10 bg-black/20 p-4">
          <div className="flex items-center gap-2 text-[11px] uppercase tracking-[0.24em] text-white/35">
            <Route className="h-3.5 w-3.5" />
            Loop
          </div>
          <div className="mt-3 grid gap-2">
            <Field label="Decision" value={summary.loopDecision} />
            <Field label="Progress" value={summary.loopProgressDecision} />
            <Field label="Termination" value={summary.loopTerminationDecision} />
          </div>
        </div>

        <div className="rounded-2xl border border-white/10 bg-black/20 p-4">
          <div className="flex items-center gap-2 text-[11px] uppercase tracking-[0.24em] text-white/35">
            <LockKeyhole className="h-3.5 w-3.5" />
            Stage 3 + Keeper
          </div>
          <div className="mt-3 grid gap-2">
            <Field label="Stage 3 gate" value={stage3Label} />
            <Field label="Stage 3 reason" value={summary.stage3Status} />
            <Field label="Keeper score" value={formatScore(summary.bestModelScore)} />
            <Field label="Keeper target" value={keeperTarget} />
          </div>
        </div>
      </div>

      {!compact && (
        <div className="mt-3 grid gap-3 lg:grid-cols-2">
          <div className="rounded-2xl border border-white/10 bg-black/20 p-4">
            <p className="text-[11px] uppercase tracking-[0.24em] text-white/35">Recommended Action</p>
            <p className="mt-2 text-sm leading-6 text-white/70">{display(summary.recommendedNextAction)}</p>
            <div className="mt-3 grid gap-2 sm:grid-cols-2">
              <Field label="Stop reason" value={summary.stopReason} />
              <Field label="Safety blocker" value={summary.safetyBlockerReason} />
            </div>
          </div>

          <div className="rounded-2xl border border-white/10 bg-black/20 p-4">
            <p className="text-[11px] uppercase tracking-[0.24em] text-white/35">Artifacts</p>
            {artifacts.length > 0 ? (
              <div className="mt-3 flex flex-wrap gap-2">
                {artifacts.slice(0, 8).map((artifact) => (
                  <Badge key={artifact}>{artifact}</Badge>
                ))}
              </div>
            ) : (
              <p className="mt-2 text-sm text-white/48">{NOT_AVAILABLE}</p>
            )}
          </div>
        </div>
      )}

      {warnings.length > 0 && (
        <div className="mt-3 rounded-2xl border border-amber-300/20 bg-amber-300/10 p-4">
          <div className="flex items-center gap-2 text-sm font-semibold text-amber-100">
            <AlertTriangle className="h-4 w-4" />
            Governance warnings
          </div>
          <ul className="mt-2 space-y-1 text-xs leading-5 text-amber-100/72">
            {warnings.slice(0, 5).map((warning) => (
              <li key={warning}>{warning}</li>
            ))}
          </ul>
        </div>
      )}

      <div className="mt-3 flex flex-wrap gap-2 text-xs text-white/42">
        <span className="inline-flex items-center gap-1">
          <CheckCircle2 className="h-3.5 w-3.5" />
          Raw rows, targets, predictions, full paths, and secrets are redacted.
        </span>
      </div>
    </section>
  );
}
