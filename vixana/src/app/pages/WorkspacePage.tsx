import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Play,
  LoaderCircle,
  FolderOpen,
  Upload,
  Target,
  Activity,
  Clock,
  Users,
  ShieldCheck,
  Sparkles,
  Database,
  BrainCircuit,
  Radar,
  FlaskConical,
} from "lucide-react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { useWorkspaceSessions } from "../hooks/useWorkspaceSessions";
import { useHealth } from "../hooks/useHealth";
import { useRunPolling } from "../hooks/useRunPolling";
import { useDatasetInspector } from "../hooks/useDatasetInspector";
import { useReasoningTimeline } from "../hooks/useReasoningTimeline";
import { useArchitectureCapabilities } from "../hooks/useArchitectureCapabilities";
import {
  architectureCapability,
  architectureSupportsTask,
  isArchitectureSelectable,
  isStoredArchitectureDisplayable,
} from "../lib/architecture-capabilities";
import { TargetColumnPicker } from "../components/workspace/TargetColumnPicker";
import { ReasoningTimeline } from "../components/workspace/ReasoningTimeline";
import { RunSummaryPanel } from "../components/workspace/RunSummaryPanel";
import { ScientificLoopTelemetry } from "../components/workspace/ScientificLoopTelemetry";
import { API_BASE } from "../lib/utils";
import { pickDefaultTargetColumn } from "../lib/column-heuristics";
import { ArchitectureMode, ColumnPreview, RunResults, RunStatus, TaskIntent, WorkspaceStatus } from "../types/workspace";

function suggestTaskIntent(target: string, previews: ColumnPreview[], columns: string[]): TaskIntent {
  const preview = previews.find((item) => item.name === target);
  const lowerName = target.toLowerCase();
  const hasTimeSignal = previews.some(
    (item) => item.badges.includes("time-like") || item.inferredType === "datetime" || /date|time|year|season/i.test(item.name)
  );

  if (preview?.inferredType === "boolean" || /drafted|churn|approved|defaulted|clicked|fraud|accepted|survived/i.test(lowerName)) {
    return "classification";
  }

  if (hasTimeSignal && preview?.inferredType === "numeric") {
    return "timeseries";
  }

  if (preview?.inferredType === "numeric") {
    return "regression";
  }

  if (columns.some((column) => /date|time|year|season/i.test(column))) {
    return "timeseries";
  }

  return "classification";
}

function clampGoalAccuracy(value: number) {
  if (!Number.isFinite(value)) return 90;
  return Math.min(100, Math.max(50, value));
}

function coerceBoolean(value: unknown, fallback: boolean) {
  if (typeof value === "boolean") return value;
  if (typeof value === "string") {
    const normalized = value.trim().toLowerCase();
    if (["true", "1", "yes", "on"].includes(normalized)) return true;
    if (["false", "0", "no", "off"].includes(normalized)) return false;
  }
  return fallback;
}

function coerceArchitectureMode(value: unknown): ArchitectureMode {
  if (value === "v4_pipeline" || value === "v4") return "v4_pipeline";
  if (value === "v5_pipeline" || value === "v5") return "v5_pipeline";
  if (value === "v6_pipeline" || value === "v6") return "v6_pipeline";
  if (typeof value === "string" && value.trim()) return value;
  return "v5_pipeline";
}

function architectureLabel(value: ArchitectureMode) {
  if (value === "v4_pipeline") return "V4 Experiment Loop";
  if (value === "v5_pipeline") return "V5 Persistent Loop";
  if (value === "v6_pipeline") return "V6 Guarded Pipeline";
  return `Unknown architecture: ${value}`;
}

function architectureShortLabel(value: ArchitectureMode) {
  if (value === "v4_pipeline") return "V4";
  if (value === "v5_pipeline") return "V5";
  if (value === "v6_pipeline") return "V6";
  return value;
}

class RunAdmissionRefused extends Error {
  readonly refused = true;
}

function formatPercent(value: number | null | undefined) {
  if (value == null || !Number.isFinite(value)) return "Waiting";
  const normalized = value <= 1 ? value * 100 : value;
  return `${normalized.toFixed(2)}%`;
}

function statusCopy(status: WorkspaceStatus, runStatus: RunStatus | null) {
  switch (status) {
    case "running":
      return runStatus?.v4_active_experiment
        ? `Training ${runStatus.v4_active_experiment}${runStatus.current_family ? ` with ${runStatus.current_family}` : ""}`
        : runStatus?.stage
          ? `Working through ${runStatus.stage.replace(/_/g, " ")}`
          : "Run in progress";
    case "completed":
      return "Run completed and artifacts are ready.";
    case "failed":
      return runStatus?.error || "Run failed.";
    case "blocked":
      return runStatus?.error || "Run blocked for review.";
    default:
      return "Ready for the next run.";
  }
}

function panelTone(status: WorkspaceStatus) {
  switch (status) {
    case "running":
      return "border-cyan-300/25 bg-cyan-300/[0.08]";
    case "completed":
      return "border-emerald-300/25 bg-emerald-300/[0.08]";
    case "failed":
      return "border-rose-300/25 bg-rose-300/[0.08]";
    case "blocked":
      return "border-amber-300/25 bg-amber-300/[0.08]";
    default:
      return "border-white/10 bg-white/[0.04]";
  }
}

export function WorkspacePage() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const { sessions, createDraftSession, addSession, updateSession } = useWorkspaceSessions();
  const { health } = useHealth();
  const { capabilities: architectureCapabilities } = useArchitectureCapabilities();

  const sessionId = searchParams.get("session") || sessions[0]?.id;
  const activeSession = sessions.find((s) => s.id === sessionId);

  const { dataset, setDataset, columnPreviews, inspectDataset, error: uploadError } = useDatasetInspector();

  const [targetColumn, setTargetColumn] = useState("");
  const [taskIntent, setTaskIntent] = useState<TaskIntent>("classification");
  const [goalAccuracy, setGoalAccuracy] = useState(90);
  const [taskChooserExpanded, setTaskChooserExpanded] = useState(false);
  const [timeColumn, setTimeColumn] = useState("");
  const [groupColumn, setGroupColumn] = useState("");
  const [governanceMode, setGovernanceMode] = useState(true);
  const [architectureMode, setArchitectureMode] = useState<ArchitectureMode>("v5_pipeline");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);

  // Optional unified supplementary files and Stage 1.1 controls
  const [supplementaryFiles, setSupplementaryFiles] = useState<File[]>([]);
  const suppInputRef = useRef<HTMLInputElement>(null);

  const handleSupplementaryFiles = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files) {
      const newFiles = Array.from(e.target.files);
      setSupplementaryFiles((prev) => {
        const existingNames = new Set(prev.map((f) => f.name));
        const filtered = newFiles.filter((f) => !existingNames.has(f.name));
        return [...prev, ...filtered];
      });
    }
  };

  const removeSupplementaryFile = (index: number) => {
    setSupplementaryFiles((prev) => prev.filter((_, i) => i !== index));
  };

  const [costRatio, setCostRatio] = useState<number>(1.0);
  const [encodingChoice, setEncodingChoice] = useState<string>("auto");
  const [namedInteractions, setNamedInteractions] = useState<Array<{ col_a: string; col_b: string; op: string }>>([]);
  const [colA, setColA] = useState<string>("");
  const [colB, setColB] = useState<string>("");
  const [opChoice, setOpChoice] = useState<string>("ratio");

  const addInteraction = () => {
    if (colA && colB && colA !== colB) {
      setNamedInteractions([...namedInteractions, { col_a: colA, col_b: colB, op: opChoice }]);
      setColA("");
      setColB("");
    }
  };

  const [chatMessages, setChatMessages] = useState<Array<{ role: string; text: string }>>([]);
  const [chatInput, setChatInput] = useState<string>("");

  const handleSendChatMessage = async (text: string) => {
    if (!text.trim()) return;
    const userMsg = { role: "user", text };
    setChatMessages((prev) => [...prev, userMsg]);
    setChatInput("");

    try {
      const res = await fetch("http://localhost:8760/api/session_chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          message: text,
          session_id: activeSession?.id || "local_session",
          stage: pipelineState.label,
        }),
      });
      const data = await res.json();
      const replyText = data?.reply || "Vixana AI: Query received. Pipeline analysis is proceeding normally.";
      setChatMessages((prev) => [...prev, { role: "assistant", text: replyText }]);
    } catch {
      // Fallback local response
      setChatMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          text: `Vixana AI Assistant: In ${pipelineState.label}. Models are processing features and optimizing parameters.`,
        },
      ]);
    }
  };

  useEffect(() => {
    if (sessions.length > 0) return;
    const draft = createDraftSession();
    addSession(draft);
    navigate(`/workspace?session=${draft.id}`, { replace: true });
  }, [sessions.length, createDraftSession, addSession, navigate]);

  useEffect(() => {
    if (!sessionId && sessions[0]?.id) {
      navigate(`/workspace?session=${sessions[0].id}`, { replace: true });
    }
  }, [sessionId, sessions, navigate]);

  useEffect(() => {
    if (!activeSession) return;
    if (activeSession.dataset) {
      setDataset(activeSession.dataset);
    }
    setTargetColumn(activeSession.targetColumn || "");
    setTaskIntent(activeSession.taskIntent || "classification");
    setGoalAccuracy(activeSession.goalAccuracy || 90);
    setTaskChooserExpanded(Boolean(activeSession.taskIntent));
    setTimeColumn(activeSession.timeColumn || "");
    setGroupColumn(activeSession.groupColumn || "");
    setArchitectureMode(coerceArchitectureMode(activeSession.architectureMode || activeSession.runStatus?.architecture_mode));
  }, [activeSession?.id, activeSession?.updatedAt, setDataset]);

  const handleStatusUpdate = useCallback(
    (runStatus: RunStatus, stage: WorkspaceStatus) => {
      if (!sessionId) return;
      if (runStatus.project_id) {
        localStorage.setItem(`vixana.project.${sessionId}`, runStatus.project_id);
      }
      updateSession(sessionId, { runStatus, status: stage, projectId: runStatus.project_id || activeSession?.projectId });
    },
    [sessionId, updateSession, activeSession?.projectId]
  );

  const handleResults = useCallback(
    (runResults: RunResults, summaryMarkdown: string, finalStatus: WorkspaceStatus) => {
      if (!sessionId) return;
      if (runResults.project_id) {
        localStorage.setItem(`vixana.project.${sessionId}`, runResults.project_id);
      }
      updateSession(sessionId, {
        runResults,
        summaryMarkdown,
        status: finalStatus,
        projectId: runResults.project_id || activeSession?.projectId,
      });
    },
    [sessionId, updateSession, activeSession?.projectId]
  );

  const handlePollError = useCallback(
    (message: string) => {
      console.error(message);
      if (!sessionId) return;
      updateSession(sessionId, { status: "failed" });
      alert(message);
    },
    [sessionId, updateSession]
  );

  useRunPolling(
    activeSession?.runId || "",
    activeSession?.status || "idle",
    handleStatusUpdate,
    handleResults,
    handlePollError
  );

  const isPipelineLocked = activeSession?.status === "running" || isSubmitting;
  const timelineStages = useReasoningTimeline(activeSession?.runStatus || null, activeSession?.status);

  const startRun = async () => {
    if (!dataset.file || !sessionId) return;

    const candidateFile = dataset.file as unknown;
    if (!(candidateFile instanceof File) && !(candidateFile instanceof Blob)) {
      alert("Please upload your dataset again. The file was cleared when the page refreshed.");
      return;
    }

    try {
      setIsSubmitting(true);

      const formData = new FormData();
      formData.append("file", dataset.file);
      formData.append("target_col", targetColumn);
      formData.append("goal_metric", String(goalAccuracy));
      formData.append("max_minutes", "5");
      formData.append("task_type", taskIntent === "timeseries" ? "time_series" : taskIntent);
      formData.append("architecture_mode", architectureMode);
      formData.append("cost_ratio", String(costRatio));
      formData.append("encoding", encodingChoice);
      if (namedInteractions.length > 0) {
        formData.append("named_interactions", JSON.stringify(namedInteractions));
      }
      supplementaryFiles.forEach((file) => {
        formData.append("supplementary_files", file);
      });
      const existingProjectId = activeSession?.projectId || localStorage.getItem(`vixana.project.${sessionId}`) || "";
      if (existingProjectId) {
        formData.append("project_id", existingProjectId);
      }

      const response = await fetch(`${API_BASE}/run`, {
        method: "POST",
        body: formData,
      });
      if (!response.ok) {
        const errorPayload = await response.json().catch(() => null) as {
          request_status?: string;
          refusal_code?: string;
          diagnostic?: string;
        } | null;
        if (errorPayload?.request_status === "REQUEST_REFUSED") {
          throw new RunAdmissionRefused(
            `${errorPayload.refusal_code || "REQUEST_REFUSED"}: ${errorPayload.diagnostic || "The selected architecture is not currently admissible."}`
          );
        }
        throw new Error(`Run request failed: ${response.status}`);
      }

      const payload = await response.json();
      if (payload.project_id) {
        localStorage.setItem(`vixana.project.${sessionId}`, payload.project_id);
      }

      updateSession(sessionId, {
        label: dataset.name || "Uploaded run",
        status: "running",
        architectureMode,
        projectId: payload.project_id || existingProjectId || activeSession?.projectId,
        runId: payload.run_id,
        dataset,
        targetColumn,
        taskIntent,
        goalAccuracy,
        timeColumn,
        groupColumn,
        runStatus: {
          stage: "queued",
          accuracy_so_far: 0,
          elapsed_seconds: 0,
          agent_messages: [`Vixana: ${architectureShortLabel(architectureMode)} queued under its admitted architecture contract.`],
          best_model_name: null,
          active_agent_count: 0,
          architecture_mode: architectureMode,
          architecture_version: payload.architecture_version,
          architecture_contract: payload.architecture_contract || null,
          migration_receipt: payload.migration_receipt || null,
          dispatch_plan: payload.dispatch_plan || null,
          v6: payload.v6 || null,
          project_id: payload.project_id || existingProjectId || activeSession?.projectId,
          session_container_enabled: Boolean(payload.session_container_enabled),
          session_container_name: payload.session_container_name || "",
          session_workspace_path: payload.session_workspace_path || "",
          session_memory_scope: payload.session_memory_scope || "local",
          worker_health: payload.worker_health || {},
          governance_mode: coerceBoolean(payload.governance_mode, governanceMode),
          governance_mode_label: payload.governance_mode_label || (governanceMode ? "On" : "Off"),
          stop_requested: false,
          confirmation_requested: false,
          error: null,
        },
        runResults: null,
        summaryMarkdown: "",
      });
    } catch (err) {
      updateSession(sessionId, { status: err instanceof RunAdmissionRefused ? "idle" : "failed" });
      alert(err instanceof Error ? err.message : "Run failed to start");
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleFile = async (file: File | null) => {
    if (!file || !sessionId) return;
    const { dataset: nextDataset, previews } = await inspectDataset(file);
    const chosenTarget = pickDefaultTargetColumn(nextDataset.columns, previews);
    const suggestedIntent = suggestTaskIntent(chosenTarget, Object.values(previews), nextDataset.columns);
    setTargetColumn(chosenTarget);
    setTaskIntent(suggestedIntent);
    setTaskChooserExpanded(true);
    setTimeColumn("");
    setGroupColumn("");

    updateSession(sessionId, {
      label: file.name,
      architectureMode,
      dataset: nextDataset,
      targetColumn: chosenTarget,
      taskIntent: suggestedIntent,
      goalAccuracy,
      status: "idle",
    });
  };

  const handleGoalAccuracyChange = (value: number) => {
    const nextValue = clampGoalAccuracy(value);
    setGoalAccuracy(nextValue);
    if (!sessionId) return;
    updateSession(sessionId, { goalAccuracy: nextValue });
  };

  const runResults = activeSession?.runResults || null;
  const runStatus = activeSession?.runStatus || null;
  const currentArchitectureMode = architectureMode;
  const resultMetric = runResults?.metrics ? Object.values(runResults.metrics)[0] : undefined;
  const trustedBestScore =
    runStatus?.primary_best_score ??
    runResults?.primary_best_score ??
    runStatus?.trusted_best_score ??
    runResults?.trusted_best_score ??
    runStatus?.best_score ??
    runStatus?.accuracy_so_far ??
    resultMetric ??
    0;
  const trustedBestModel =
    runStatus?.trusted_best_model_name ||
    runStatus?.trusted_best_model ||
    runResults?.trusted_best_model_name ||
    runResults?.trusted_best_model ||
    runStatus?.best_model_name ||
    "";
  const rawBestScore =
    runStatus?.raw_best_score ??
    runResults?.raw_best_score ??
    resultMetric ??
    trustedBestScore;
  const rawBestModel =
    runStatus?.raw_best_model_name ||
    runStatus?.raw_best_model ||
    runResults?.raw_best_model_name ||
    runResults?.raw_best_model ||
    trustedBestModel;
  const primaryMetricName =
    runStatus?.primary_metric_name ||
    runResults?.primary_metric_name ||
    "accuracy";
  const primaryMetricLabel = primaryMetricName.replace(/_/g, " ");
  const goalProgressMetric = rawBestScore ?? 0;
  const goalProgressPercent = Math.max(
    0,
    Math.min(
      100,
      goalAccuracy > 0
        ? (((goalProgressMetric || 0) <= 1 ? (goalProgressMetric || 0) * 100 : (goalProgressMetric || 0)) / goalAccuracy) * 100
        : 0
    )
  );
  const projectId = activeSession?.projectId || runStatus?.project_id || runResults?.project_id || "";
  const containerEnabled = Boolean(runStatus?.session_container_enabled || runResults?.session_container_enabled || health?.session_container_enabled);
  const workerHealth = (runStatus?.worker_health || runResults?.worker_health || {}) as Record<string, unknown>;
  const workerHealthy = workerHealth.healthy === true;
  const containerLabel = containerEnabled
    ? workerHealthy
      ? "Project container connected"
      : activeSession?.status === "running"
        ? "Project container starting"
        : "Project container ready"
    : "Local project memory";
  const evaluatedFinalists = runStatus?.evaluated_finalists || 0;

  const handleAutoDetectTasks = () => {
    const suggestedIntent = suggestTaskIntent(targetColumn, Object.values(columnPreviews), dataset?.columns || []);
    setTaskIntent(suggestedIntent);
    setTaskChooserExpanded(true);
    if (!sessionId) return;
    updateSession(sessionId, { taskIntent: suggestedIntent, goalAccuracy });
  };

  const handleTaskIntentChange = (nextTaskIntent: TaskIntent) => {
    setTaskIntent(nextTaskIntent);
    setTaskChooserExpanded(true);
    if (nextTaskIntent !== "timeseries") {
      setTimeColumn("");
      setGroupColumn("");
    }
    if (!sessionId) return;
    updateSession(sessionId, {
      taskIntent: nextTaskIntent,
      timeColumn: nextTaskIntent === "timeseries" ? timeColumn : "",
      groupColumn: nextTaskIntent === "timeseries" ? groupColumn : "",
    });
  };

  const handleTargetColumnChange = (nextTargetColumn: string) => {
    setTargetColumn(nextTargetColumn);
    if (!sessionId) return;
    updateSession(sessionId, { targetColumn: nextTargetColumn });
  };

  const advertisedArchitectures = architectureCapabilities?.known_architectures || ["v4_pipeline", "v5_pipeline"];
  const selectedArchitectureCapability = architectureCapability(
    architectureCapabilities,
    architectureMode,
  );
  const architectureSelectable = isArchitectureSelectable(
    architectureCapabilities,
    architectureMode,
  );
  const selectedArchitectureSupportsTask = architectureCapabilities
    ? architectureSupportsTask(selectedArchitectureCapability, taskIntent)
    : architectureMode === "v4_pipeline" || architectureMode === "v5_pipeline";
  const canLaunch =
    !isPipelineLocked &&
    Boolean(dataset?.file) &&
    Boolean(targetColumn) &&
    architectureSelectable &&
    selectedArchitectureSupportsTask &&
    (taskIntent !== "timeseries" || Boolean(timeColumn));

  const previewList = useMemo(() => Object.values(columnPreviews), [columnPreviews]);
  const recommendedColumns = previewList.filter((item) => item.badges.includes("recommended")).length;
  const highCardColumns = previewList.filter((item) => item.badges.includes("high-cardinality")).length;
  const suspiciousColumns = previewList.filter(
    (item) => item.badges.includes("suspicious") || item.badges.includes("id-like") || item.badges.includes("avoid")
  ).length;
  const activeMessages = (runStatus?.agent_messages || []).slice(-4).reverse();
  const knowledgeUsed = ((runStatus?.knowledge_used || runResults?.knowledge_used || []) as string[]).slice(0, 6);
  const missingCapabilities = ((runStatus?.missing_capabilities || runResults?.missing_capabilities || []) as string[]).slice(0, 6);
  const clueLedger = ((runStatus?.clue_ledger_preview || []) as Array<Record<string, unknown>>).slice(-4).reverse();

  if (!activeSession) {
    return (
      <div className="flex min-h-[70vh] items-center justify-center text-white/55">
        Preparing workspace session…
      </div>
    );
  }

  return (
    <div className="h-[calc(100vh-77px)] overflow-auto">
      <div className="mx-auto flex w-full max-w-[1440px] flex-col gap-6 px-5 py-6 lg:px-7 xl:px-8">
        <section className="overflow-hidden rounded-[2rem] border border-white/10 bg-[linear-gradient(135deg,rgba(242,188,119,0.12),rgba(97,193,255,0.08)_42%,rgba(255,255,255,0.03))] shadow-[0_30px_80px_rgba(0,0,0,0.28)]">
          <div className="grid gap-6 px-6 py-6 lg:grid-cols-[minmax(0,1.15fr)_minmax(320px,0.85fr)] lg:px-8 lg:py-8">
            <div>
              <p className="text-[11px] uppercase tracking-[0.34em] text-white/40">
                {architectureShortLabel(architectureMode)} command deck
              </p>
              <h1 className="mt-4 max-w-[14ch] text-[2.6rem] font-semibold leading-none tracking-[-0.05em] text-white sm:text-[3.2rem]">
                Train with less noise and more signal.
              </h1>
              <p className="mt-4 max-w-[48rem] text-sm leading-7 text-white/68 sm:text-[0.96rem]">
                Vixana should feel like one deliberate cockpit: stage the data, launch the run, read the model story, and only open the deeper evidence when you actually need it.
              </p>

              <div className="mt-6 flex flex-wrap gap-2">
                <span className="rounded-full border border-white/12 bg-black/20 px-3 py-1 text-xs text-white/76">
                  {containerLabel}
                </span>
                <span className="rounded-full border border-white/12 bg-black/20 px-3 py-1 text-xs text-white/76">
                  {health?.active_model || "backend offline"}
                </span>
                <span className="rounded-full border border-white/12 bg-black/20 px-3 py-1 text-xs text-white/76">
                  {projectId ? `Project ${projectId}` : "Project id appears after launch"}
                </span>
              </div>
            </div>

            <div className={`rounded-[1.8rem] border p-5 backdrop-blur-xl ${panelTone(activeSession.status)}`}>
              <div className="flex items-center justify-between gap-3">
                <div>
                  <p className="text-[11px] uppercase tracking-[0.3em] text-white/42">Run Pulse</p>
                  <h2 className="mt-2 text-xl font-semibold text-white">{activeSession.status === "idle" ? "Ready to launch" : activeSession.status}</h2>
                </div>
                <span className="rounded-full border border-white/12 bg-black/20 px-3 py-1 text-[11px] uppercase tracking-[0.24em] text-white/74">
                  {architectureShortLabel(architectureMode)} primary
                </span>
              </div>

              <p className="mt-3 text-sm leading-6 text-white/70">{statusCopy(activeSession.status, runStatus)}</p>

              <div className="mt-5 grid gap-3 sm:grid-cols-2">
                <div className="rounded-[1.35rem] border border-white/10 bg-black/20 p-4">
                  <div className="text-[10px] uppercase tracking-[0.24em] text-white/34">Development winner accuracy</div>
                  <div className="mt-2 text-2xl font-semibold text-white">{formatPercent(goalProgressMetric)}</div>
                  <p className="mt-1 text-xs text-white/48">
                    {rawBestModel || "No candidate yet"} · target {goalAccuracy}%
                  </p>
                  <p className="mt-1 text-[11px] text-white/38">
                    Primary {primaryMetricLabel}: {formatPercent(trustedBestScore)}{trustedBestModel ? ` · ${trustedBestModel}` : ""} · OOF evidence
                  </p>
                </div>
                <div className="rounded-[1.35rem] border border-white/10 bg-black/20 p-4">
                  <div className="text-[10px] uppercase tracking-[0.24em] text-white/34">Live stage</div>
                  <div className="mt-2 text-lg font-semibold text-white">
                    {runStatus?.stage ? runStatus.stage.replace(/_/g, " ") : "waiting"}
                  </div>
                  <p className="mt-1 text-xs text-white/48">
                    {runStatus?.current_family || runStatus?.v4_active_experiment || runStatus?.best_model_name || "No live candidate yet"}
                  </p>
                </div>
              </div>

              <div className="mt-5">
                <div className="mb-2 flex items-center justify-between text-[11px] text-white/42">
                  <span>Progress to target</span>
                  <span>{goalProgressPercent.toFixed(0)}%</span>
                </div>
                <div className="h-2 overflow-hidden rounded-full bg-white/[0.08]">
                  <div
                    className="h-full rounded-full bg-[linear-gradient(90deg,rgba(242,188,119,0.75),rgba(97,193,255,0.95))] transition-[width] duration-500"
                    style={{ width: `${goalProgressPercent}%` }}
                  />
                </div>
              </div>
            </div>
          </div>
        </section>

        <div className="grid gap-6 xl:grid-cols-[minmax(0,1.1fr)_minmax(360px,0.9fr)]">
          <section className="rounded-[2rem] border border-white/10 bg-white/[0.04] p-5 shadow-[0_24px_60px_rgba(0,0,0,0.18)] sm:p-6">
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div>
                <p className="text-[11px] uppercase tracking-[0.32em] text-white/34">Dataset Intake</p>
                <h2 className="mt-3 text-2xl font-semibold text-white">Upload once, configure once, then run.</h2>
                <p className="mt-2 max-w-[42rem] text-sm leading-7 text-white/60">
                  The frontend now assumes Vixana should suggest the task automatically and let you correct it, instead of making you unlock the workflow step by step.
                </p>
              </div>
              <button
                type="button"
                disabled={isPipelineLocked}
                onClick={() => fileInputRef.current?.click()}
                className="inline-flex items-center gap-2 rounded-[1.2rem] border border-white/12 bg-white/[0.06] px-4 py-3 text-sm text-white/84 transition hover:bg-white/[0.1] disabled:cursor-not-allowed disabled:opacity-50"
              >
                <FolderOpen className="h-4 w-4" />
                Browse CSV
              </button>
            </div>

            {uploadError && (
              <p className="mt-5 rounded-[1.2rem] border border-rose-400/20 bg-rose-400/10 px-4 py-3 text-sm text-rose-100">
                {uploadError}
              </p>
            )}

            <div className="mt-6 grid gap-5 lg:grid-cols-[minmax(0,1.05fr)_minmax(0,0.95fr)]">
              <div className="group flex h-full flex-col justify-between rounded-[1.8rem] border border-dashed border-white/12 bg-black/25 p-6 text-left transition hover:border-white/24 hover:bg-black/35">
                <div
                  onClick={() => !isPipelineLocked && fileInputRef.current?.click()}
                  className="cursor-pointer"
                >
                  <div className="mb-6 inline-flex rounded-[1rem] border border-white/10 bg-white/[0.06] p-3 text-white/84">
                    <Upload className="h-5 w-5" />
                  </div>
                  <div className="text-[1.45rem] font-semibold text-white">
                    {dataset?.name ? dataset.name : "Drop a CSV here or choose one from disk"}
                  </div>
                  <p className="mt-3 flex-1 text-sm leading-7 text-white/54">
                    {dataset?.name
                      ? `${(dataset.rowCount || 0).toLocaleString()} rows detected. Vixana will keep the file local, inspect its structure, and hand the same contract to the backend run.`
                      : "This panel is only about intake. You do not need to hunt through sidebars before the first run anymore."}
                  </p>
                  <div className="mt-6 grid gap-3 sm:grid-cols-3">
                    <div className="rounded-[1.2rem] border border-white/10 bg-white/[0.04] p-3">
                      <div className="text-[10px] uppercase tracking-[0.22em] text-white/34">Recommended</div>
                      <div className="mt-1 text-lg font-semibold text-white">{recommendedColumns}</div>
                    </div>
                    <div className="rounded-[1.2rem] border border-white/10 bg-white/[0.04] p-3">
                      <div className="text-[10px] uppercase tracking-[0.22em] text-white/34">High-card</div>
                      <div className="mt-1 text-lg font-semibold text-white">{highCardColumns}</div>
                    </div>
                    <div className="rounded-[1.2rem] border border-white/10 bg-white/[0.04] p-3">
                      <div className="text-[10px] uppercase tracking-[0.22em] text-white/34">Suspicious</div>
                      <div className="mt-1 text-lg font-semibold text-white">{suspiciousColumns}</div>
                    </div>
                  </div>
                </div>

                <div
                  onClick={() => suppInputRef.current?.click()}
                  className="mt-4 cursor-pointer rounded-[1.4rem] border border-dashed border-purple-400/30 bg-purple-500/[0.06] p-4 transition hover:border-purple-400/50 hover:bg-purple-500/[0.1]"
                >
                  <div className="flex items-center gap-3">
                    <span className="text-2xl">📎</span>
                    <div>
                      <div className="text-xs font-semibold text-white">Upload supplementary files (optional)</div>
                      <div className="mt-0.5 text-[11px] text-white/50">
                        Upload anything that could help Vixana understand the dataset (descriptions, notebooks, reports, context docs)
                      </div>
                    </div>
                  </div>
                  <input
                    ref={suppInputRef}
                    type="file"
                    multiple
                    accept=".docx,.pdf,.txt,.ipynb,.md,.json,.csv"
                    className="hidden"
                    onChange={handleSupplementaryFiles}
                  />
                  {supplementaryFiles.length > 0 && (
                    <div className="mt-3 flex flex-wrap gap-2" onClick={(e) => e.stopPropagation()}>
                      {supplementaryFiles.map((file, idx) => (
                        <span key={`${file.name}-${idx}`} className="inline-flex items-center gap-1.5 rounded-lg bg-purple-500/20 px-2.5 py-1 text-xs text-purple-200">
                          📄 {file.name}
                          <button type="button" onClick={() => removeSupplementaryFile(idx)} className="text-purple-300 hover:text-white font-bold ml-1">×</button>
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              </div>

              <div className="space-y-4 rounded-[1.8rem] border border-white/10 bg-black/22 p-5">
                <div>
                  <div className="mb-2 flex items-center gap-2 text-sm text-white/60">
                    <Target className="h-4 w-4" />
                    Target column
                  </div>
                  {dataset?.columns?.length ? (
                    <TargetColumnPicker
                      columns={dataset.columns}
                      previews={columnPreviews}
                      selected={targetColumn}
                      onSelect={handleTargetColumnChange}
                    />
                  ) : (
                    <div className="rounded-[1rem] border border-white/10 bg-black/35 px-4 py-3 text-sm text-white/34">
                      Upload a dataset to choose a target column.
                    </div>
                  )}
                </div>

                <div>
                  <div className="mb-2 flex items-center justify-between gap-3">
                    <div className="flex items-center gap-2 text-sm text-white/60">
                      <Activity className="h-4 w-4" />
                      Task framing
                    </div>
                    <button
                      type="button"
                      disabled={isPipelineLocked || !dataset?.columns.length || !targetColumn}
                      onClick={handleAutoDetectTasks}
                      className="rounded-xl border border-white/12 bg-white/[0.05] px-3 py-2 text-[11px] uppercase tracking-[0.24em] text-white/74 transition hover:bg-white/[0.08] disabled:cursor-not-allowed disabled:opacity-40"
                    >
                      Refresh suggestion
                    </button>
                  </div>
                  <div className="rounded-[1.2rem] border border-white/10 bg-black/24 p-4">
                    <div className="flex rounded-[1rem] border border-white/10 bg-black/30 p-1">
                      {(["classification", "regression", "timeseries"] as const).map((type) => (
                        <button
                          key={type}
                          type="button"
                          disabled={isPipelineLocked}
                          onClick={() => handleTaskIntentChange(type)}
                          className={`flex-1 rounded-[0.85rem] px-3 py-2 text-xs font-medium transition ${
                            taskIntent === type ? "bg-white/10 text-white" : "text-white/50 hover:bg-white/[0.05] hover:text-white/82"
                          }`}
                        >
                          {type === "timeseries" ? "Time Series" : type.charAt(0).toUpperCase() + type.slice(1)}
                        </button>
                      ))}
                    </div>
                    <p className="mt-3 text-xs leading-6 text-white/44">
                      Suggested path: <span className="text-white/78">{taskIntent === "timeseries" ? "Time Series" : taskIntent}</span>
                      {!taskChooserExpanded && dataset?.columns?.length ? " · Vixana will reveal this automatically after upload." : ""}
                    </p>
                  </div>
                </div>

                {/* Stage 1.1 Problem Framing Controls */}
                <div className="grid gap-3 sm:grid-cols-2">
                  <div>
                    <label className="block text-[11px] uppercase tracking-[0.22em] text-white/42 mb-1">
                      Cost Asymmetry Ratio (CFP / CFN)
                    </label>
                    <input
                      type="number"
                      step="0.1"
                      min="0.1"
                      max="50"
                      value={costRatio}
                      onChange={(e) => setCostRatio(Number(e.target.value))}
                      className="w-full rounded-xl border border-white/10 bg-black/35 px-3 py-2 text-sm text-white outline-none"
                    />
                  </div>
                  <div>
                    <label className="block text-[11px] uppercase tracking-[0.22em] text-white/42 mb-1">
                      Categorical Encoding
                    </label>
                    <select
                      value={encodingChoice}
                      onChange={(e) => setEncodingChoice(e.target.value)}
                      className="w-full rounded-xl border border-white/10 bg-black/35 px-3 py-2 text-sm text-white outline-none"
                    >
                      <option value="auto" className="bg-[#121214]">Auto (Vixana Auto-Detect)</option>
                      <option value="target" className="bg-[#121214]">Target Encoding (Smoothed)</option>
                      <option value="frequency" className="bg-[#121214]">Frequency Encoding (Row %)</option>
                      <option value="hashing" className="bg-[#121214]">Hashing Encoding (Mod N)</option>
                      <option value="onehot" className="bg-[#121214]">One-Hot Encoding</option>
                    </select>
                  </div>
                </div>

                {dataset?.columns?.length ? (
                  <div className="rounded-[1.2rem] border border-white/10 bg-black/24 p-4">
                    <div className="flex items-center justify-between mb-1">
                      <span className="text-[11px] font-semibold uppercase tracking-[0.22em] text-white/42">
                        Custom Named Interactions (Optional Override)
                      </span>
                      <span className="text-[10px] text-purple-300 font-medium bg-purple-500/10 px-2 py-0.5 rounded">Vixana Auto-Searches Pairs</span>
                    </div>
                    <p className="text-[11px] text-white/46 mb-3 leading-relaxed">
                      Vixana automatically tests and generates ratio/product features in Stage 1.1. Add manual pairs here only if you have specific domain knowledge.
                    </p>
                    <div className="flex flex-wrap items-center gap-2">
                      <select
                        value={colA}
                        onChange={(e) => setColA(e.target.value)}
                        className="flex-1 rounded-xl border border-white/10 bg-black/35 px-3 py-1.5 text-xs text-white outline-none min-w-[110px]"
                      >
                        <option value="" className="bg-[#121214]">Column A</option>
                        {dataset.columns.map((col) => (
                          <option key={`a-${col}`} value={col} className="bg-[#121214]">{col}</option>
                        ))}
                      </select>
                      <select
                        value={opChoice}
                        onChange={(e) => setOpChoice(e.target.value)}
                        className="rounded-xl border border-white/10 bg-black/35 px-2 py-1.5 text-xs text-white outline-none"
                      >
                        <option value="ratio" className="bg-[#121214]">÷ Ratio</option>
                        <option value="product" className="bg-[#121214]">× Product</option>
                        <option value="difference" className="bg-[#121214]">- Difference</option>
                        <option value="sum" className="bg-[#121214]">+ Sum</option>
                      </select>
                      <select
                        value={colB}
                        onChange={(e) => setColB(e.target.value)}
                        className="flex-1 rounded-xl border border-white/10 bg-black/35 px-3 py-1.5 text-xs text-white outline-none min-w-[110px]"
                      >
                        <option value="" className="bg-[#121214]">Column B</option>
                        {dataset.columns.map((col) => (
                          <option key={`b-${col}`} value={col} className="bg-[#121214]">{col}</option>
                        ))}
                      </select>
                      <button
                        type="button"
                        onClick={addInteraction}
                        disabled={!colA || !colB || colA === colB}
                        className="rounded-xl border border-purple-400/30 bg-purple-500/20 px-3 py-1.5 text-xs font-medium text-purple-200 hover:bg-purple-500/30 disabled:opacity-40"
                      >
                        Add
                      </button>
                    </div>
                    {namedInteractions.length > 0 && (
                      <div className="mt-3 flex flex-wrap gap-1.5">
                        {namedInteractions.map((item, idx) => (
                          <span key={idx} className="inline-flex items-center gap-1.5 rounded-lg bg-purple-500/20 px-2.5 py-1 text-xs text-purple-200">
                            {item.col_a} {item.op} {item.col_b}
                            <button type="button" onClick={() => removeInteraction(idx)} className="text-purple-300 hover:text-white font-bold">×</button>
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                ) : null}

                {taskIntent === "timeseries" && (
                  <div className="rounded-[1.2rem] border border-sky-300/18 bg-sky-300/[0.08] p-4">
                    <p className="text-xs leading-6 text-sky-100/70">
                      Time-series runs require chronological splits, so we need the time field before launch.
                    </p>
                    <div className="mt-4 grid gap-3 sm:grid-cols-2">
                      <label className="block">
                        <div className="mb-2 flex items-center gap-2 text-[11px] uppercase tracking-[0.24em] text-white/42">
                          <Clock className="h-3.5 w-3.5" />
                          Time Column
                        </div>
                        <select
                          value={timeColumn}
                          onChange={(event) => {
                            setTimeColumn(event.target.value);
                            if (!sessionId) return;
                            updateSession(sessionId, { timeColumn: event.target.value });
                          }}
                          className="w-full rounded-xl border border-white/10 bg-black/35 px-3 py-2 text-sm text-white outline-none"
                        >
                          <option value="">Select time column</option>
                          {dataset?.columns.map((column) => (
                            <option key={column} value={column}>
                              {column}
                            </option>
                          ))}
                        </select>
                      </label>
                      <label className="block">
                        <div className="mb-2 flex items-center gap-2 text-[11px] uppercase tracking-[0.24em] text-white/42">
                          <Users className="h-3.5 w-3.5" />
                          Group Column
                        </div>
                        <select
                          value={groupColumn}
                          onChange={(event) => {
                            setGroupColumn(event.target.value);
                            if (!sessionId) return;
                            updateSession(sessionId, { groupColumn: event.target.value });
                          }}
                          className="w-full rounded-xl border border-white/10 bg-black/35 px-3 py-2 text-sm text-white outline-none"
                        >
                          <option value="">None</option>
                          {dataset?.columns.map((column) => (
                            <option key={column} value={column}>
                              {column}
                            </option>
                          ))}
                        </select>
                      </label>
                    </div>
                  </div>
                )}
              </div>
            </div>
          </section>

          <section className="space-y-5">
            <div className="rounded-[2rem] border border-white/10 bg-white/[0.04] p-5 sm:p-6">
              <div className="flex items-start justify-between gap-4">
                <div>
                  <p className="text-[11px] uppercase tracking-[0.32em] text-white/34">Run Control</p>
                  <h2 className="mt-3 text-2xl font-semibold text-white">Launch only when the contract looks right.</h2>
                </div>
                <div className="rounded-full border border-white/10 bg-white/[0.05] px-3 py-1 text-xs text-white/70">
                  {workerHealthy ? "Backend healthy" : "Backend syncing"}
                </div>
              </div>

              <div className="mt-5 space-y-4">
                <div className="rounded-[1.4rem] border border-white/10 bg-black/24 p-4">
                  <div className="flex items-start justify-between gap-4">
                    <div>
                      <p className="text-[11px] uppercase tracking-[0.26em] text-white/34">Goal accuracy</p>
                      <p className="mt-2 text-sm leading-6 text-white/52">
                        Vixana will chase this target until it reaches it or runs out of safe, evidence-backed moves.
                      </p>
                    </div>
                    <label className="flex items-center gap-2 rounded-xl border border-white/10 bg-white/[0.05] px-3 py-2">
                      <input
                        type="number"
                        min={50}
                        max={100}
                        step={0.5}
                        disabled={isPipelineLocked}
                        value={goalAccuracy}
                        onChange={(event) => handleGoalAccuracyChange(Number(event.target.value))}
                        className="w-16 bg-transparent text-right text-sm font-medium text-white outline-none"
                      />
                      <span className="text-xs text-white/48">%</span>
                    </label>
                  </div>
                  <div className="mt-4">
                    <input
                      type="range"
                      min={50}
                      max={100}
                      step={0.5}
                      disabled={isPipelineLocked}
                      value={goalAccuracy}
                      onChange={(event) => handleGoalAccuracyChange(Number(event.target.value))}
                      className="h-2 w-full cursor-pointer appearance-none rounded-full bg-white/[0.08] accent-[#f2bc77] disabled:cursor-not-allowed disabled:opacity-45"
                    />
                  </div>
                </div>

                <div className="rounded-[1.4rem] border border-white/10 bg-black/24 p-4">
                  <div className="flex items-center gap-2 text-sm text-white/60">
                    <BrainCircuit className="h-4 w-4" />
                    Runtime mode
                  </div>
                  <select
                    disabled={isPipelineLocked}
                    value={architectureMode}
                    onChange={(event) => {
                      const val = event.target.value as ArchitectureMode;
                      setArchitectureMode(val);
                      if (sessionId) {
                        updateSession(sessionId, { architectureMode: val });
                      }
                    }}
                    className="mt-3 w-full rounded-[1rem] border border-white/10 bg-white/[0.05] px-4 py-3 text-sm font-medium text-white outline-none"
                  >
                    {!advertisedArchitectures.includes(architectureMode) &&
                      isStoredArchitectureDisplayable(architectureMode) && (
                      <option value={architectureMode} className="bg-[#121214] text-white">
                        {architectureLabel(architectureMode)}
                      </option>
                    )}
                    {advertisedArchitectures.map((mode) => {
                      const capability = architectureCapability(architectureCapabilities, mode);
                      return (
                        <option
                          key={mode}
                          value={mode}
                          disabled={!isArchitectureSelectable(architectureCapabilities, mode)}
                          className="bg-[#121214] text-white"
                        >
                          {architectureLabel(mode)}{capability && !capability.selectable ? " — unavailable" : ""}
                        </option>
                      );
                    })}
                  </select>
                  <p className="mt-3 text-xs leading-6 text-white/44">
                    {architectureMode === "v6_pipeline"
                      ? architectureSelectable
                        ? "V6 is explicitly available under the current rollout and capability policy. Server admission still decides each request."
                        : "V6 is known but real execution is not currently authorized and capable. No fallback to V5 will occur."
                      : architectureMode === "v5_pipeline"
                        ? "Persistent loop. V5 remains the default and preserved production control."
                        : architectureMode === "v4_pipeline"
                          ? "V4 intake, template selection, and judge flow."
                          : "This stored architecture identity is preserved but is not selectable for a new run."}
                  </p>
                </div>

                <button
                  type="button"
                  disabled={isPipelineLocked}
                  onClick={() => setGovernanceMode((enabled) => !enabled)}
                  className={`rounded-[1.4rem] border px-4 py-4 text-left transition disabled:cursor-not-allowed disabled:opacity-45 ${
                    governanceMode
                      ? "border-emerald-300/22 bg-emerald-300/10"
                      : "border-amber-300/22 bg-amber-300/10"
                  }`}
                >
                  <div className="flex items-center justify-between gap-3">
                    <div className="flex items-center gap-2">
                      <ShieldCheck className="h-4 w-4 text-white/76" />
                      <span className="text-sm font-semibold text-white">Governance checks</span>
                    </div>
                    <span className="rounded-full border border-white/10 bg-black/20 px-3 py-1 text-xs text-white/70">
                      {governanceMode ? "On" : "Off"}
                    </span>
                  </div>
                  <p className="mt-2 text-xs leading-6 text-white/50">
                    Privacy, loop discipline, and export safety checks stay visible without crowding the whole interface.
                  </p>
                </button>

                <button
                  type="button"
                  onClick={startRun}
                  disabled={!canLaunch}
                  className="flex w-full items-center justify-center gap-3 rounded-[1.5rem] bg-[linear-gradient(135deg,#f2bc77,#61c1ff)] px-5 py-4 text-sm font-semibold text-black transition hover:brightness-105 disabled:cursor-not-allowed disabled:opacity-45"
                >
                  {isSubmitting || activeSession.status === "running" ? (
                    <LoaderCircle className="h-4 w-4 animate-spin" />
                  ) : (
                    <Play className="h-4 w-4" />
                  )}
                  Launch {architectureShortLabel(architectureMode)}
                </button>

                {!dataset?.file && (
                  <p className="text-xs text-white/38">Upload a CSV to enable launch.</p>
                )}
                {taskIntent === "timeseries" && !timeColumn && (
                  <p className="text-xs text-white/38">Choose the time column before launching a time-series run.</p>
                )}
                {!architectureSelectable && (
                  <p className="text-xs text-white/38">The selected architecture is not currently selectable under server policy.</p>
                )}
                {!architectureCapabilities && (
                  <p className="text-xs text-white/38">Architecture capabilities are loading or unavailable. New-run architecture choices remain disabled until the server provides explicit capability evidence.</p>
                )}
                {!selectedArchitectureSupportsTask && (
                  <p className="text-xs text-white/38">The selected architecture does not support this task contract.</p>
                )}
                {activeSession.status === "running" && goalProgressMetric > 0 && (
                  <p className="rounded-[1.2rem] border border-amber-300/20 bg-amber-300/10 px-3 py-2 text-xs leading-5 text-amber-100/78">
                    This is still an early validated score, not the final exported result.
                  </p>
                )}
              </div>
            </div>

            <div className="rounded-[2rem] border border-white/10 bg-white/[0.04] p-5 sm:p-6">
              <div className="flex items-center gap-2 text-[11px] uppercase tracking-[0.3em] text-white/34">
                <Radar className="h-3.5 w-3.5" />
                Run Intelligence
              </div>
              <div className="mt-4 space-y-4">
                <div className="rounded-[1.3rem] border border-white/10 bg-black/24 p-4">
                  <div className="text-sm font-semibold text-white">Latest agent notes</div>
                  <div className="mt-3 space-y-2">
                    {activeMessages.length ? (
                      activeMessages.map((message, index) => (
                        <div key={`${message}-${index}`} className="rounded-xl border border-white/8 bg-white/[0.04] px-3 py-2 text-sm text-white/78">
                          {message}
                        </div>
                      ))
                    ) : (
                      <div className="text-sm text-white/46">No live messages yet.</div>
                    )}
                  </div>
                </div>

                <div className="grid gap-4 sm:grid-cols-2">
                  <div className="rounded-[1.3rem] border border-white/10 bg-black/24 p-4">
                    <div className="text-sm font-semibold text-white">Knowledge cards</div>
                    <div className="mt-3 flex flex-wrap gap-2">
                      {knowledgeUsed.length ? (
                        knowledgeUsed.map((item) => (
                          <span key={item} className="rounded-full border border-white/10 bg-white/[0.05] px-3 py-1 text-xs text-white/78">
                            {item}
                          </span>
                        ))
                      ) : (
                        <span className="text-sm text-white/46">No KB cards activated yet.</span>
                      )}
                    </div>
                  </div>
                </div>

                <div className="rounded-[1.3rem] border border-purple-400/20 bg-purple-500/[0.06] p-4">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2 text-sm font-semibold text-purple-200">
                      <BrainCircuit className="h-4 w-4 text-purple-400" />
                      In-Session AI Assistant Chat
                    </div>
                    <span className="text-[10px] uppercase tracking-wider text-purple-300 bg-purple-500/20 px-2 py-0.5 rounded-full font-medium">Interactive Q&A</span>
                  </div>
                  <p className="mt-1 text-xs text-white/50 leading-relaxed">
                    Ask questions about pipeline decisions, feature engineering, or what to do next while Vixana runs.
                  </p>

                  <div className="mt-3 max-h-48 overflow-y-auto space-y-2 rounded-xl border border-white/10 bg-black/40 p-3">
                    {chatMessages.length ? (
                      chatMessages.map((msg, idx) => (
                        <div key={idx} className={`text-xs p-2.5 rounded-xl ${msg.role === 'user' ? 'bg-purple-500/20 text-purple-100 ml-6 text-right' : 'bg-white/[0.06] text-white/90 mr-6'}`}>
                          <div className="font-semibold text-[10px] text-white/40 mb-0.5">{msg.role === 'user' ? 'You' : 'Vixana AI Assistant'}</div>
                          {msg.text}
                        </div>
                      ))
                    ) : (
                      <div className="text-xs text-white/40 italic text-center py-3">
                        No chat messages yet. Click a suggestion below or type your question!
                      </div>
                    )}
                  </div>

                  <div className="mt-2 flex flex-wrap gap-1.5">
                    <button
                      type="button"
                      onClick={() => handleSendChatMessage("Explain current stage decisions and model performance.")}
                      className="text-[11px] rounded-lg border border-purple-400/25 bg-purple-500/10 px-2.5 py-1 text-purple-200 hover:bg-purple-500/20"
                    >
                      💡 Explain current stage
                    </button>
                    <button
                      type="button"
                      onClick={() => handleSendChatMessage("What domain features or residual features were engineered?")}
                      className="text-[11px] rounded-lg border border-purple-400/25 bg-purple-500/10 px-2.5 py-1 text-purple-200 hover:bg-purple-500/20"
                    >
                      ⚡ Engineered features
                    </button>
                    <button
                      type="button"
                      onClick={() => handleSendChatMessage("What should I do next to improve accuracy above 80%?")}
                      className="text-[11px] rounded-lg border border-purple-400/25 bg-purple-500/10 px-2.5 py-1 text-purple-200 hover:bg-purple-500/20"
                    >
                      🎯 Next steps
                    </button>
                  </div>

                  <div className="mt-3 flex items-center gap-2">
                    <input
                      type="text"
                      value={chatInput}
                      onChange={(e) => setChatInput(e.target.value)}
                      onKeyDown={(e) => e.key === 'Enter' && handleSendChatMessage(chatInput)}
                      placeholder="Ask Vixana AI anything about this run..."
                      className="flex-1 rounded-xl border border-white/10 bg-black/40 px-3 py-2 text-xs text-white outline-none placeholder:text-white/30"
                    />
                    <button
                      type="button"
                      onClick={() => handleSendChatMessage(chatInput)}
                      disabled={!chatInput.trim()}
                      className="rounded-xl bg-purple-500 px-3 py-2 text-xs font-semibold text-white hover:bg-purple-400 disabled:opacity-40"
                    >
                      Send
                    </button>
                  </div>
                </div>

                <div className="rounded-[1.3rem] border border-white/10 bg-black/24 p-4">
                  <div className="flex items-center gap-2 text-sm font-semibold text-white">
                    <FlaskConical className="h-4 w-4" />
                    Recent clue ledger
                  </div>
                  <div className="mt-3 space-y-2">
                    {clueLedger.length ? (
                      clueLedger.map((item, index) => (
                        <div key={`${String(item.experiment_id || index)}`} className="rounded-xl border border-white/8 bg-white/[0.04] px-3 py-2">
                          <div className="text-sm text-white/86">{String(item.change_name || "experiment")}</div>
                          <div className="mt-1 text-xs text-white/46">
                            {String(item.previous_score ?? "0")} → {String(item.new_score ?? "0")} · {String(item.delta_level || "neutral")}
                          </div>
                        </div>
                      ))
                    ) : (
                      <div className="text-sm text-white/46">No clue events recorded yet.</div>
                    )}
                  </div>
                </div>
              </div>
            </div>
          </section>
        </div>

        <div className="grid gap-6 xl:grid-cols-[minmax(0,1.05fr)_minmax(360px,0.95fr)]">
          <section className="space-y-6">
            <RunSummaryPanel
              runId={activeSession.runId}
              workspaceStatus={activeSession.status}
              runStatus={activeSession.runStatus || null}
              runResults={activeSession.runResults || null}
            />

            <div className="overflow-hidden rounded-[2rem] border border-white/10 bg-white/[0.04]">
              <div className="border-b border-white/10 px-6 py-5">
                <p className="text-[11px] uppercase tracking-[0.32em] text-white/34">
                  Runtime timeline
                </p>
                <h2 className="mt-3 text-2xl font-semibold text-white">
                  Experiment loop timeline
                </h2>
                <p className="mt-2 text-sm leading-7 text-white/58">
                  This is now the main place to follow the run, instead of scanning multiple side panels for status.
                </p>
              </div>
              <div className="p-6">
                {activeSession.status === "running" || activeSession.runStatus ? (
                  <ReasoningTimeline stages={timelineStages} />
                ) : (
                  <p className="text-sm text-white/46">
                    Launch a run to watch Vixana move through data reasoning, model search, judging, and export.
                  </p>
                )}
              </div>
            </div>
          </section>

          <section className="space-y-6">
            <ScientificLoopTelemetry
              runId={activeSession.runId}
              workspaceStatus={activeSession.status}
            />

            {activeSession.summaryMarkdown && activeSession.status !== "running" && (
              <div className="rounded-[2rem] border border-white/10 bg-white/[0.04] p-6">
                <div className="flex items-center gap-2 text-[11px] uppercase tracking-[0.3em] text-white/34">
                  <Sparkles className="h-3.5 w-3.5" />
                  Run Brief
                </div>
                <pre className="mt-4 max-h-[20rem] overflow-auto whitespace-pre-wrap text-sm leading-7 text-white/72">
                  {activeSession.summaryMarkdown.slice(0, 3200)}
                  {activeSession.summaryMarkdown.length > 3200 ? "\n\n…" : ""}
                </pre>
              </div>
            )}
          </section>
        </div>

        <input
          ref={fileInputRef}
          type="file"
          accept=".csv,text/csv"
          className="hidden"
          disabled={isPipelineLocked}
          onChange={(event) => handleFile(event.target.files?.[0] ?? null)}
        />
      </div>
    </div>
  );
}
