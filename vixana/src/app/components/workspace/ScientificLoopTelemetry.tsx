import { useEffect, useMemo, useState } from "react";
import { motion } from "motion/react";
import { API_BASE, basename, cn } from "../../lib/utils";
import { WorkspaceStatus } from "../../types/workspace";

const trackedArtifacts = [
  "supervisor_trace.json",
  "hypotheses_v2.json",
  "reflection_reviews.json",
  "fast_tournament.json",
  "deep_tournament.json",
  "meta_review.json",
] as const;

type ArtifactFileEntry = {
  path: string;
};

type LeaderboardEntry = {
  hypothesis_id: string;
  elo?: number;
  score?: number;
  trust?: string;
  cluster_id?: string | null;
  model?: string;
  preprocessor?: string;
};

type TournamentPayload = {
  leaderboard?: LeaderboardEntry[];
  debate_summaries?: Array<{ winner?: string; reason?: string }>;
  ranking_confidence?: number;
  clusters?: Record<string, string[]>;
};

type HypothesisPayload = {
  hypothesis_id: string;
  claim?: string;
  cluster_id?: string | null;
  trust_flags?: string[];
  pipeline_plan?: {
    model?: string;
    preprocessor?: string;
  };
  scores?: Record<string, number>;
};

type ArtifactSnapshot = {
  files: string[];
  supervisorTrace: {
    trace?: Array<{ stage?: string; count?: number; confidence?: number }>;
    availability_report?: { available_models?: string[] };
  } | null;
  hypotheses: { hypotheses?: HypothesisPayload[] } | null;
  reflectionReviews: {
    reviews?: Array<{ review_status?: string; risks?: string[]; required_fixes?: string[] }>;
  } | null;
  fastTournament: TournamentPayload | null;
  deepTournament: TournamentPayload | null;
  metaReview: {
    summary?: string;
    gap?: number;
    continue_search?: boolean;
    review_risks?: string[];
    next_cycle_directives?: string[];
  } | null;
};

const emptySnapshot: ArtifactSnapshot = {
  files: [],
  supervisorTrace: null,
  hypotheses: null,
  reflectionReviews: null,
  fastTournament: null,
  deepTournament: null,
  metaReview: null,
};

function encodeArtifactPath(path: string) {
  return path.split("/").map(encodeURIComponent).join("/");
}

function formatStageName(stage: string) {
  return stage.replace(/_/g, " ").replace(/\b\w/g, (char) => char.toUpperCase());
}

function clusterColor(clusterId?: string | null) {
  const palette = [
    "rgba(125, 211, 252, 0.88)",
    "rgba(196, 181, 253, 0.88)",
    "rgba(253, 224, 71, 0.88)",
    "rgba(110, 231, 183, 0.88)",
    "rgba(251, 146, 60, 0.88)",
  ];
  if (!clusterId) return palette[0];
  let total = 0;
  for (const char of clusterId) total += char.charCodeAt(0);
  return palette[total % palette.length];
}

async function fetchArtifactJson<T>(runId: string, path: string): Promise<T | null> {
  const response = await fetch(`${API_BASE}/download/${runId}/${encodeArtifactPath(path)}`);
  if (!response.ok) return null;
  return (await response.json()) as T;
}

export function ScientificLoopTelemetry({
  runId,
  workspaceStatus,
}: {
  runId?: string;
  workspaceStatus: WorkspaceStatus;
}) {
  const [snapshot, setSnapshot] = useState<ArtifactSnapshot>(emptySnapshot);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!runId) {
      setSnapshot(emptySnapshot);
      return;
    }

    let cancelled = false;

    const load = async () => {
      try {
        setLoading(true);
        const listResponse = await fetch(`${API_BASE}/runs/${runId}/files`);
        if (!listResponse.ok) {
          if (!cancelled) setSnapshot(emptySnapshot);
          return;
        }
        const payload = (await listResponse.json()) as { files: ArtifactFileEntry[] };
        const files = payload.files.map((file) => file.path);
        const tracked = Object.fromEntries(
          trackedArtifacts.map((name) => [name, files.find((file) => basename(file) === name)])
        ) as Record<(typeof trackedArtifacts)[number], string | undefined>;

        const [supervisorTrace, hypotheses, reflectionReviews, fastTournament, deepTournament, metaReview] = await Promise.all([
          tracked["supervisor_trace.json"] ? fetchArtifactJson<ArtifactSnapshot["supervisorTrace"]>(runId, tracked["supervisor_trace.json"]) : Promise.resolve(null),
          tracked["hypotheses_v2.json"] ? fetchArtifactJson<ArtifactSnapshot["hypotheses"]>(runId, tracked["hypotheses_v2.json"]) : Promise.resolve(null),
          tracked["reflection_reviews.json"] ? fetchArtifactJson<ArtifactSnapshot["reflectionReviews"]>(runId, tracked["reflection_reviews.json"]) : Promise.resolve(null),
          tracked["fast_tournament.json"] ? fetchArtifactJson<ArtifactSnapshot["fastTournament"]>(runId, tracked["fast_tournament.json"]) : Promise.resolve(null),
          tracked["deep_tournament.json"] ? fetchArtifactJson<ArtifactSnapshot["deepTournament"]>(runId, tracked["deep_tournament.json"]) : Promise.resolve(null),
          tracked["meta_review.json"] ? fetchArtifactJson<ArtifactSnapshot["metaReview"]>(runId, tracked["meta_review.json"]) : Promise.resolve(null),
        ]);

        if (!cancelled) {
          setSnapshot({
            files,
            supervisorTrace,
            hypotheses,
            reflectionReviews,
            fastTournament,
            deepTournament,
            metaReview,
          });
        }
      } catch {
        if (!cancelled) setSnapshot(emptySnapshot);
      } finally {
        if (!cancelled) setLoading(false);
      }
    };

    void load();

    if (workspaceStatus !== "running") {
      return () => {
        cancelled = true;
      };
    }

    const poll = window.setInterval(() => {
      void load();
    }, 4000);

    return () => {
      cancelled = true;
      window.clearInterval(poll);
    };
  }, [runId, workspaceStatus]);

  const tournament = snapshot.deepTournament?.leaderboard?.length
    ? snapshot.deepTournament
    : snapshot.fastTournament?.leaderboard?.length
      ? snapshot.fastTournament
      : null;

  const leaderboard = tournament?.leaderboard || [];
  const hypothesisNodes = useMemo(() => {
    if (leaderboard.length > 0) {
      return leaderboard.slice(0, 8).map((item, index) => {
        const column = index % 3;
        const row = Math.floor(index / 3);
        const normalizedScore = Math.max(0.05, Math.min(1, Number(item.score ?? 0)));
        return {
          id: item.hypothesis_id,
          label: item.hypothesis_id,
          subtitle: item.model || item.preprocessor || "candidate",
          score: Number(item.score ?? 0),
          left: 18 + column * 30 + (row % 2) * 6,
          top: 20 + row * 22,
          depth: 30 + index * 18,
          size: 46 + normalizedScore * 28,
          color: clusterColor(item.cluster_id),
          trust: item.trust || "candidate",
        };
      });
    }

    return (snapshot.hypotheses?.hypotheses || []).slice(0, 8).map((item, index) => {
      const column = index % 3;
      const row = Math.floor(index / 3);
      return {
        id: item.hypothesis_id,
        label: item.hypothesis_id,
        subtitle: item.pipeline_plan?.model || "candidate",
        score: Number(item.scores?.deep_score ?? item.scores?.fast_score ?? 0),
        left: 18 + column * 30,
        top: 20 + row * 22,
        depth: 28 + index * 16,
        size: 52,
        color: clusterColor(item.cluster_id),
        trust: item.trust_flags?.length ? "warning" : "candidate",
      };
    });
  }, [leaderboard, snapshot.hypotheses?.hypotheses]);

  const reviewSummary = useMemo(() => {
    const reviews = snapshot.reflectionReviews?.reviews || [];
    const rejected = reviews.filter((item) => item.review_status === "reject").length;
    const revised = reviews.filter((item) => item.review_status === "revise").length;
    const risks = Array.from(new Set(reviews.flatMap((item) => item.risks || []))).slice(0, 3);
    return { rejected, revised, risks };
  }, [snapshot.reflectionReviews?.reviews]);

  const loopLogs = useMemo(() => {
    const items: string[] = [];
    for (const stage of snapshot.supervisorTrace?.trace || []) {
      if (!stage.stage) continue;
      const confidenceSuffix =
        typeof stage.confidence === "number" ? ` · confidence ${(stage.confidence * 100).toFixed(0)}%` : "";
      items.push(`${formatStageName(stage.stage)} processed ${stage.count ?? 0} hypotheses${confidenceSuffix}.`);
    }
    if (reviewSummary.rejected || reviewSummary.revised) {
      items.push(`Reflection rejected ${reviewSummary.rejected} ideas and revised ${reviewSummary.revised} before deeper compute.`);
    }
    if (snapshot.metaReview?.summary) {
      items.push(snapshot.metaReview.summary);
    }
    for (const debate of (snapshot.deepTournament?.debate_summaries || snapshot.fastTournament?.debate_summaries || []).slice(0, 2)) {
      if (!debate.reason) continue;
      items.push(debate.reason);
    }
    return items.slice(0, 6);
  }, [
    reviewSummary.rejected,
    reviewSummary.revised,
    snapshot.deepTournament?.debate_summaries,
    snapshot.fastTournament?.debate_summaries,
    snapshot.metaReview?.summary,
    snapshot.supervisorTrace?.trace,
  ]);

  const artifactChips = snapshot.files.filter((file) =>
    trackedArtifacts.some((artifact) => basename(file) === artifact)
  );
  const clusterCount =
    Object.keys(snapshot.fastTournament?.clusters || {}).length ||
    new Set(leaderboard.map((item) => item.cluster_id).filter(Boolean)).size;
  const rankingConfidence = tournament?.ranking_confidence ?? 0;
  const availableModels = snapshot.supervisorTrace?.availability_report?.available_models?.length ?? 0;

  if (!runId) {
    return (
      <div className="rounded-[1.8rem] border border-dashed border-white/10 bg-white/[0.02] p-5 text-sm text-white/45">
        Upload a dataset to wake the scientific loop, rank hypotheses, and stream supervisor telemetry here.
      </div>
    );
  }

  return (
    <div className="space-y-3">
      <div className="rounded-[2rem] border border-white/10 bg-[linear-gradient(180deg,rgba(255,255,255,0.05),rgba(255,255,255,0.015))] p-4 shadow-[0_20px_80px_rgba(0,0,0,0.35)]">
        <div className="flex items-start justify-between gap-3">
          <div>
            <div className="text-[11px] uppercase tracking-[0.3em] text-white/34">Scientific Loop</div>
            <h3 className="mt-2 text-lg font-semibold text-white">Hypothesis space</h3>
            <p className="mt-1 text-xs text-white/48">
              Supervisor, reflection, ranking, evolution, and meta-review streaming from the run folder.
            </p>
          </div>
          <div className={cn(
            "rounded-full border px-3 py-1 text-[11px] uppercase tracking-[0.24em]",
            workspaceStatus === "running"
              ? "border-cyan-300/30 bg-cyan-300/10 text-cyan-50"
              : "border-white/12 bg-white/[0.05] text-white/68"
          )}>
            {loading && workspaceStatus === "running" ? "live" : "synced"}
          </div>
        </div>

        <div className="mt-4 grid grid-cols-3 gap-2">
          <div className="rounded-2xl border border-white/8 bg-black/20 px-3 py-2">
            <div className="text-[10px] uppercase tracking-[0.24em] text-white/32">Hypotheses</div>
            <div className="mt-1 text-xl font-semibold text-white">{leaderboard.length || snapshot.hypotheses?.hypotheses?.length || 0}</div>
          </div>
          <div className="rounded-2xl border border-white/8 bg-black/20 px-3 py-2">
            <div className="text-[10px] uppercase tracking-[0.24em] text-white/32">Clusters</div>
            <div className="mt-1 text-xl font-semibold text-white">{clusterCount || 0}</div>
          </div>
          <div className="rounded-2xl border border-white/8 bg-black/20 px-3 py-2">
            <div className="text-[10px] uppercase tracking-[0.24em] text-white/32">Confidence</div>
            <div className="mt-1 text-xl font-semibold text-white">{(rankingConfidence * 100).toFixed(0)}%</div>
          </div>
        </div>

        <div className="relative mt-4 overflow-hidden rounded-[1.7rem] border border-white/8 bg-[radial-gradient(circle_at_top,rgba(34,211,238,0.12),transparent_32%),radial-gradient(circle_at_bottom,rgba(168,85,247,0.12),transparent_34%),rgba(0,0,0,0.38)] p-4 [perspective:1200px]">
          <div className="pointer-events-none absolute inset-0 opacity-60 [background-image:radial-gradient(circle_at_14%_18%,rgba(255,255,255,0.5)_0,transparent_1px),radial-gradient(circle_at_72%_24%,rgba(255,255,255,0.35)_0,transparent_1px),radial-gradient(circle_at_42%_72%,rgba(255,255,255,0.4)_0,transparent_1px)] [background-size:160px_160px,220px_220px,180px_180px]" />
          <motion.div
            className="pointer-events-none absolute inset-x-10 bottom-8 h-24 rounded-full border border-cyan-200/10 bg-cyan-200/[0.03]"
            style={{ transform: "rotateX(72deg)" }}
            animate={{ rotateZ: [0, 6, 0, -6, 0] }}
            transition={{ duration: 14, repeat: Infinity, ease: "easeInOut" }}
          />
          <motion.div
            className="pointer-events-none absolute inset-x-16 bottom-16 h-16 rounded-full border border-white/8"
            style={{ transform: "rotateX(72deg)" }}
            animate={{ rotateZ: [0, -10, 0, 10, 0] }}
            transition={{ duration: 18, repeat: Infinity, ease: "easeInOut" }}
          />

          <div className="relative h-[15.5rem] [transform-style:preserve-3d]">
            {hypothesisNodes.length ? (
              hypothesisNodes.map((node, index) => (
                <motion.div
                  key={node.id}
                  className="absolute"
                  style={{
                    left: `${node.left}%`,
                    top: `${node.top}%`,
                    width: `${node.size}px`,
                    transform: `translate3d(-50%, -50%, ${node.depth}px)`,
                  }}
                  animate={{
                    y: [0, -10, 0],
                    rotateZ: [0, index % 2 === 0 ? 4 : -4, 0],
                  }}
                  transition={{
                    duration: 6 + index * 0.45,
                    repeat: Infinity,
                    ease: "easeInOut",
                  }}
                >
                  <div
                    className="relative rounded-[1.1rem] border px-3 py-2 shadow-[0_12px_35px_rgba(0,0,0,0.28)]"
                    style={{
                      borderColor: node.trust === "warning" ? "rgba(251,191,36,0.34)" : node.color,
                      background: `linear-gradient(180deg, ${node.color.replace("0.88", "0.18")}, rgba(0,0,0,0.42))`,
                    }}
                  >
                    <div className="text-[10px] uppercase tracking-[0.2em] text-white/92">{node.label}</div>
                    <div className="mt-1 text-[11px] text-white/58">{node.subtitle}</div>
                    <div className="mt-2 text-sm font-semibold text-white">{node.score.toFixed(3)}</div>
                  </div>
                </motion.div>
              ))
            ) : (
              <div className="absolute inset-0 flex items-center justify-center text-center text-sm text-white/45">
                Vixana will populate the hypothesis field as soon as the supervisor artifacts land.
              </div>
            )}
          </div>
        </div>

        <div className="mt-4 flex flex-wrap gap-2">
          {artifactChips.length ? (
            artifactChips.map((file) => (
              <span key={file} className="rounded-full border border-white/10 bg-white/[0.05] px-3 py-1 text-[11px] text-white/74">
                {basename(file)}
              </span>
            ))
          ) : (
            <span className="text-sm text-white/45">Waiting for supervisor artifacts.</span>
          )}
        </div>
      </div>

      <div className="rounded-[1.8rem] border border-white/10 bg-white/[0.03] p-4">
        <div className="flex items-center justify-between gap-3">
          <div>
            <div className="text-[11px] uppercase tracking-[0.3em] text-white/34">Loop Logs</div>
            <div className="mt-2 text-base font-semibold text-white">What Vixana is doing now</div>
          </div>
          <div className="text-xs text-white/42">{availableModels} models available</div>
        </div>

        <div className="mt-4 space-y-2">
          {loopLogs.length ? (
            loopLogs.map((item, index) => (
              <div key={`${item}-${index}`} className="rounded-2xl border border-white/8 bg-black/20 px-3 py-3">
                <div className="text-sm text-white/86">{item}</div>
              </div>
            ))
          ) : (
            <div className="rounded-2xl border border-dashed border-white/10 bg-black/20 px-3 py-4 text-sm text-white/45">
              The scientific loop logs will appear here after supervisor generation begins.
            </div>
          )}
        </div>

        <div className="mt-4 grid grid-cols-2 gap-2 text-sm">
          <div className="rounded-2xl border border-white/8 bg-black/20 px-3 py-3">
            <div className="text-[10px] uppercase tracking-[0.22em] text-white/32">Reflection risk</div>
            <div className="mt-2 text-white/82">
              {reviewSummary.risks.join(", ") || "No major risk tags yet"}
            </div>
          </div>
          <div className="rounded-2xl border border-white/8 bg-black/20 px-3 py-3">
            <div className="text-[10px] uppercase tracking-[0.22em] text-white/32">Next directives</div>
            <div className="mt-2 text-white/82">
              {(snapshot.metaReview?.next_cycle_directives || []).slice(0, 2).join(" · ") || "Awaiting meta-review"}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
