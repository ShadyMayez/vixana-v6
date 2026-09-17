import { useEffect, useState, useCallback } from "react";
import { ExternalLink, Globe, ShieldCheck, TriangleAlert, FlaskConical, CheckCircle2, XCircle, Clock, ChevronDown, ChevronUp } from "lucide-react";
import { API_BASE } from "../../lib/utils";

type ResearchState = Record<string, unknown>;

function text(value: unknown, fallback = "—") {
  return typeof value === "string" && value.trim() ? value : fallback;
}

// ---------------------------------------------------------------------------
// Feature Proposal Types
// ---------------------------------------------------------------------------

type ProposalStatus = "pending_user_approval" | "approved" | "rejected" | "validated" | "failed" | "research_only";

interface FeatureProposal {
  proposal_id: string;
  requester_agent: string;
  requester_stage: string;
  missing_signal: string;
  rationale: string;
  kind: "derived_formula" | "bounded_synthetic" | "external_enrichment";
  expected_benefit: string;
  estimated_cost: string;
  risks: string[];
  status: ProposalStatus;
  formula_or_spec?: string;
}

// ---------------------------------------------------------------------------
// useFeatureProposals hook
// ---------------------------------------------------------------------------

function useFeatureProposals(runId: string | undefined) {
  const [proposals, setProposals] = useState<FeatureProposal[]>([]);
  const [actionPending, setActionPending] = useState<string | null>(null);

  const fetchProposals = useCallback(async () => {
    if (!runId) return;
    try {
      const res = await fetch(`${API_BASE}/runs/${encodeURIComponent(runId)}/feature_proposals`);
      if (!res.ok) return;
      const data = await res.json();
      if (Array.isArray(data.proposals)) {
        setProposals(data.proposals as FeatureProposal[]);
      }
    } catch {
      // Silently ignore network errors — proposals are optional
    }
  }, [runId]);

  useEffect(() => {
    fetchProposals();
    const interval = setInterval(fetchProposals, 5000);
    return () => clearInterval(interval);
  }, [fetchProposals]);

  const approve = useCallback(async (proposalId: string) => {
    if (!runId || actionPending) return;
    setActionPending(proposalId);
    try {
      await fetch(
        `${API_BASE}/runs/${encodeURIComponent(runId)}/feature_proposals/${encodeURIComponent(proposalId)}/approve`,
        { method: "POST" }
      );
      await fetchProposals();
    } finally {
      setActionPending(null);
    }
  }, [runId, actionPending, fetchProposals]);

  const reject = useCallback(async (proposalId: string) => {
    if (!runId || actionPending) return;
    setActionPending(proposalId);
    try {
      await fetch(
        `${API_BASE}/runs/${encodeURIComponent(runId)}/feature_proposals/${encodeURIComponent(proposalId)}/reject`,
        { method: "POST" }
      );
      await fetchProposals();
    } finally {
      setActionPending(null);
    }
  }, [runId, actionPending, fetchProposals]);

  return { proposals, approve, reject, actionPending };
}

// ---------------------------------------------------------------------------
// Status badge helper
// ---------------------------------------------------------------------------

function StatusBadge({ status }: { status: ProposalStatus }) {
  const map: Record<ProposalStatus, { label: string; cls: string }> = {
    pending_user_approval: { label: "Needs Approval", cls: "text-amber-400 bg-amber-500/10 border-amber-500/25" },
    approved:              { label: "Approved",        cls: "text-emerald-400 bg-emerald-500/10 border-emerald-500/25" },
    rejected:              { label: "Rejected",        cls: "text-red-400 bg-red-500/10 border-red-500/25" },
    validated:             { label: "Validated",       cls: "text-emerald-300 bg-emerald-500/10 border-emerald-500/25" },
    failed:                { label: "Failed",          cls: "text-red-300 bg-red-500/10 border-red-500/25" },
    research_only:         { label: "Advisory",        cls: "text-white/40 bg-white/5 border-white/10" },
  };
  const { label, cls } = map[status] ?? { label: status, cls: "text-white/40 bg-white/5 border-white/10" };
  return (
    <span className={`rounded border px-1.5 py-0.5 text-[9px] uppercase tracking-[0.12em] font-medium ${cls}`}>
      {label}
    </span>
  );
}

const KIND_LABEL: Record<string, string> = {
  derived_formula:      "Derived Formula",
  bounded_synthetic:    "Bounded Synthetic",
  external_enrichment:  "External Enrichment",
};

// ---------------------------------------------------------------------------
// Single proposal card
// ---------------------------------------------------------------------------

function ProposalCard({
  proposal,
  onApprove,
  onReject,
  pending,
}: {
  proposal: FeatureProposal;
  onApprove: (id: string) => void;
  onReject: (id: string) => void;
  pending: boolean;
}) {
  const [expanded, setExpanded] = useState(false);
  const isPending = proposal.status === "pending_user_approval";

  return (
    <div
      className={`rounded-xl border transition-all duration-200 ${
        isPending
          ? "border-amber-500/30 bg-amber-500/5"
          : "border-white/[0.08] bg-white/[0.025]"
      }`}
    >
      {/* Header */}
      <button
        type="button"
        onClick={() => setExpanded(v => !v)}
        className="flex w-full items-start justify-between gap-2 p-3 text-left"
      >
        <div className="flex items-start gap-2 min-w-0">
          <FlaskConical className="mt-0.5 h-3.5 w-3.5 shrink-0 text-purple-400" />
          <div className="min-w-0">
            <p className="text-xs font-medium text-white/90 leading-snug line-clamp-2">
              {proposal.missing_signal}
            </p>
            <p className="mt-0.5 text-[10px] text-white/40">
              {KIND_LABEL[proposal.kind] ?? proposal.kind} · {proposal.requester_agent}
            </p>
          </div>
        </div>
        <div className="flex items-center gap-1.5 shrink-0 mt-0.5">
          <StatusBadge status={proposal.status} />
          {expanded
            ? <ChevronUp className="h-3 w-3 text-white/30" />
            : <ChevronDown className="h-3 w-3 text-white/30" />}
        </div>
      </button>

      {/* Expanded body */}
      {expanded && (
        <div className="border-t border-white/[0.06] px-3 pb-3 space-y-2.5">
          <dl className="space-y-1.5 pt-2 text-[11px]">
            <div className="flex gap-2">
              <dt className="w-20 shrink-0 text-white/35">Rationale</dt>
              <dd className="text-white/70">{proposal.rationale}</dd>
            </div>
            <div className="flex gap-2">
              <dt className="w-20 shrink-0 text-white/35">Benefit</dt>
              <dd className="text-white/70">{proposal.expected_benefit}</dd>
            </div>
            <div className="flex gap-2">
              <dt className="w-20 shrink-0 text-white/35">Cost</dt>
              <dd className="text-white/70 capitalize">{proposal.estimated_cost}</dd>
            </div>
            {proposal.risks && proposal.risks.length > 0 && (
              <div className="flex gap-2">
                <dt className="w-20 shrink-0 text-white/35">Risks</dt>
                <dd className="text-white/60">{proposal.risks.join("; ")}</dd>
              </div>
            )}
            {proposal.formula_or_spec && proposal.kind === "derived_formula" && (
              <div className="flex gap-2">
                <dt className="w-20 shrink-0 text-white/35">Formula</dt>
                <dd className="font-mono text-[10px] text-purple-300 bg-black/40 px-1.5 py-0.5 rounded border border-white/5 break-all">
                  {proposal.formula_or_spec}
                </dd>
              </div>
            )}
          </dl>

          {/* Approve / Reject buttons — only for pending proposals */}
          {isPending && (
            <div className="flex gap-2 pt-1">
              <button
                id={`approve-proposal-${proposal.proposal_id}`}
                type="button"
                disabled={pending}
                onClick={() => onApprove(proposal.proposal_id)}
                className="flex flex-1 items-center justify-center gap-1.5 rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 py-1.5 text-[11px] font-medium text-emerald-400 hover:bg-emerald-500/20 disabled:opacity-40 disabled:cursor-not-allowed transition"
              >
                <CheckCircle2 className="h-3 w-3" />
                Approve
              </button>
              <button
                id={`reject-proposal-${proposal.proposal_id}`}
                type="button"
                disabled={pending}
                onClick={() => onReject(proposal.proposal_id)}
                className="flex flex-1 items-center justify-center gap-1.5 rounded-lg border border-red-500/25 bg-red-500/8 px-3 py-1.5 text-[11px] font-medium text-red-400 hover:bg-red-500/15 disabled:opacity-40 disabled:cursor-not-allowed transition"
              >
                <XCircle className="h-3 w-3" />
                Reject
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Main panel
// ---------------------------------------------------------------------------

export function BrowserAgentPanel({ research, runId }: { research: ResearchState; runId?: string }) {
  const status = text(research.status, "idle").replace(/_/g, " ");
  const requester = (research.requester || {}) as Record<string, unknown>;
  const sources = Array.isArray(research.sources) ? research.sources as Array<Record<string, unknown>> : [];
  const warnings = Array.isArray(research.warnings) ? research.warnings as string[] : [];
  const events = Array.isArray(research.events) ? research.events as Array<Record<string, unknown>> : [];
  const screenshot = text(research.screenshot_path, "");
  const hpoReview = (research.hpo_review || {}) as Record<string, unknown>;
  const screenshotUrl = runId && screenshot ? `${API_BASE}/download/${encodeURIComponent(runId)}/${encodeURIComponent(screenshot)}` : "";

  const { proposals, approve, reject, actionPending } = useFeatureProposals(runId);
  const pendingProposals = proposals.filter(p => p.status === "pending_user_approval");
  const otherProposals = proposals.filter(p => p.status !== "pending_user_approval");

  return (
    <div className="space-y-3">
      {/* ── Research Agent Section ── */}
      <section aria-labelledby="browser-agent-heading" className="overflow-hidden rounded-xl border border-white/[0.1] bg-white/[0.035]">
        <div className="flex items-center justify-between border-b border-white/[0.08] px-3 py-2.5">
          <div className="flex items-center gap-1.5 text-[10px] font-medium uppercase tracking-[0.16em] text-white/50">
            <Globe className="h-3 w-3" />
            <h2 id="browser-agent-heading">Browser agent</h2>
          </div>
          <span className="rounded border border-white/[0.12] bg-black/20 px-1.5 py-0.5 text-[9px] uppercase tracking-[0.12em] text-white/70">{status}</span>
        </div>
        <div className="space-y-3 p-3 text-xs">
          <p className="leading-5 text-white/78">{text(research.decision, "Waiting for an agent research decision.")}</p>
          <dl className="space-y-1.5 text-[11px] text-white/50">
            <div className="flex gap-2"><dt className="w-12 shrink-0 text-white/35">From</dt><dd className="truncate text-white/70">{text(requester.agent, text(research.requester, "—"))}</dd></div>
            <div className="flex gap-2"><dt className="w-12 shrink-0 text-white/35">Query</dt><dd className="line-clamp-2 text-white/70">{text(research.query, text(research.question, "No active query"))}</dd></div>
            <div className="flex gap-2"><dt className="w-12 shrink-0 text-white/35">URL</dt><dd className="truncate text-white/70">{text(research.current_url, "No active URL")}</dd></div>
          </dl>
          {screenshotUrl && <img src={screenshotUrl} alt="Latest isolated browser research view" className="max-h-36 w-full rounded-lg border border-white/[0.1] bg-black object-cover" />}
          {events.length > 0 && <div className="border-t border-white/[0.08] pt-2"><p className="mb-1 text-[10px] uppercase tracking-[0.13em] text-white/35">Activity</p>{events.slice(-3).reverse().map((event, index) => <p key={`${text(event.event)}-${index}`} className="truncate py-0.5 text-[11px] text-white/62">{text(event.activity, text(event.event))}</p>)}</div>}
          {sources.length > 0 && <div className="border-t border-white/[0.08] pt-2"><p className="mb-1 text-[10px] uppercase tracking-[0.13em] text-white/35">Sources · {sources.length}</p>{sources.slice(0, 3).map((source, index) => <a key={`${text(source.url)}-${index}`} href={text(source.url, "#")} target="_blank" rel="noreferrer" className="flex items-center gap-1 truncate py-0.5 text-[11px] text-white/70 hover:text-white"><ExternalLink className="h-3 w-3 shrink-0" />{text(source.title, text(source.domain, text(source.url)))}</a>)}</div>}
          {warnings.length > 0 && <div className="border-t border-white/[0.08] pt-2 text-[11px] text-white/58"><p className="mb-1 flex items-center gap-1 text-white/72"><TriangleAlert className="h-3 w-3" />Warnings</p>{warnings.slice(0, 2).map((warning) => <p key={warning}>{warning}</p>)}</div>}
          <div className="flex items-center gap-1.5 border-t border-white/[0.08] pt-2 text-[11px] text-white/55"><ShieldCheck className="h-3.5 w-3.5" />HPO: {text(hpoReview.mode, "not_requested").replace(/_/g, " ")}</div>
        </div>
      </section>

      {/* ── Feature Proposals Section ── */}
      {proposals.length > 0 && (
        <section aria-labelledby="feature-proposals-heading" className="overflow-hidden rounded-xl border border-white/[0.08] bg-white/[0.025]">
          <div className="flex items-center justify-between border-b border-white/[0.08] px-3 py-2.5">
            <div className="flex items-center gap-1.5 text-[10px] font-medium uppercase tracking-[0.16em] text-white/50">
              <FlaskConical className="h-3 w-3" />
              <h2 id="feature-proposals-heading">Feature Proposals</h2>
            </div>
            {pendingProposals.length > 0 && (
              <span className="flex items-center gap-1 rounded border border-amber-500/25 bg-amber-500/10 px-1.5 py-0.5 text-[9px] font-medium tracking-[0.1em] text-amber-400">
                <Clock className="h-2.5 w-2.5" />
                {pendingProposals.length} pending
              </span>
            )}
          </div>

          <div className="space-y-2 p-3">
            {/* Pending first */}
            {pendingProposals.map(p => (
              <ProposalCard
                key={p.proposal_id}
                proposal={p}
                onApprove={approve}
                onReject={reject}
                pending={actionPending === p.proposal_id}
              />
            ))}
            {/* Then others */}
            {otherProposals.map(p => (
              <ProposalCard
                key={p.proposal_id}
                proposal={p}
                onApprove={approve}
                onReject={reject}
                pending={actionPending === p.proposal_id}
              />
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
