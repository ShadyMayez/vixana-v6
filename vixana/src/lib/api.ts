// Backend client. In development Vite proxies /api to the FastAPI backend (see vite.config.ts).
export const API = (import.meta.env.VITE_VIXANA_API as string | undefined) ?? "/api";

export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

// Session token for clients that cannot use the cookie (the desktop app). The browser Studio uses the
// HttpOnly `vixana_session` cookie set by the server, so it never sees a token.
const TOKEN_KEY = "vixana.studio.token";

export function sessionToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setSessionToken(token: string | null): void {
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token);
    else localStorage.removeItem(TOKEN_KEY);
  } catch {
    /* storage unavailable */
  }
}

/** A file from the backend (with the session) as a browser File, e.g. a dataset to train on. */
export async function fetchFile(path: string, name: string): Promise<File> {
  const token = sessionToken();
  const headers = new Headers();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const response = await fetch(path.startsWith(API) ? path : `${API}${path}`, { headers, credentials: "include" });
  if (!response.ok) throw new ApiError(`Could not get ${name} (${response.status})`, response.status);
  return new File([await response.blob()], name);
}

/** The signed-in user's picture, fetched through the backend (with the session) as an object URL; null if none. */
export async function pictureUrl(): Promise<string | null> {
  const token = sessionToken();
  const headers = new Headers();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  try {
    const response = await fetch(`${API}/auth/picture`, { headers, credentials: "include" });
    return response.ok ? URL.createObjectURL(await response.blob()) : null;
  } catch {
    return null;
  }
}

/** Fired when the server says the session is gone, so the Studio can send the user to the sign-in page. */
export const ENGINE_UNREACHABLE =
  "Vixana's engine is not answering. It may still be starting: wait a few seconds and try again, or restart Vixana.";

/** What to tell the user when a request fails: the server's own words when it has them, else what to do next. */
export function failureMessage(body: unknown, status: number): string {
  const detail =
    body && typeof body === "object"
      ? (body as Record<string, unknown>).detail ?? (body as Record<string, unknown>).diagnostic
      : body;
  if (typeof detail === "string" && detail.trim() && !detail.trim().startsWith("<")) return detail;
  if (Array.isArray(detail)) {
    const lines = detail
      .map((d) => {
        const item = d as { loc?: unknown[]; msg?: unknown };
        const field = Array.isArray(item.loc) ? String(item.loc[item.loc.length - 1] ?? "") : "";
        return typeof item.msg === "string" ? (field && field !== "body" ? `${field}: ${item.msg}` : item.msg) : "";
      })
      .filter(Boolean);
    if (lines.length) return `Please check the input. ${lines.join("; ")}`;
  }
  if (status === 401) return "You are signed out. Sign in again to continue.";
  if (status === 403) return "This account is not allowed to do that.";
  if (status === 404) return "That item no longer exists. It may have been deleted; refresh the page.";
  if (status >= 500) return `The engine hit an error (${status}). Try again; if it keeps happening, restart Vixana.`;
  return `The request did not work (${status}). Try again.`;
}

export const SIGNED_OUT_EVENT = "vixana:signed-out";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const token = sessionToken();
  const headers = new Headers(init?.headers);
  if (token && !headers.has("Authorization")) headers.set("Authorization", `Bearer ${token}`);
  let response: Response;
  try {
    response = await fetch(`${API}${path}`, { ...init, headers, credentials: "include" });
  } catch {
    throw new ApiError(ENGINE_UNREACHABLE, 0);
  }
  if (response.status === 401 && !path.startsWith("/auth/")) window.dispatchEvent(new Event(SIGNED_OUT_EVENT));
  const text = await response.text();
  let body: unknown = null;
  try {
    body = text ? JSON.parse(text) : null;
  } catch {
    body = text;
  }
  if (!response.ok) throw new ApiError(failureMessage(body, response.status), response.status);
  return body as T;
}

const json = (method: string, data: unknown): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(data),
});

export type User = { id: string; email: string; display_name: string; picture?: string; provider?: string; is_admin?: boolean };

export type AuthConfig = {
  mode: "off" | "google" | "dev";
  google: boolean;
  browser_signin: boolean;
  dev_signin: boolean;
  client_ids: string[];
  web_client_id: string;
  restricted: boolean;
};

export type NotebookEntry = { path: string; name: string; area: "notebooks" | "jobs"; folder: string; modified: number; size: number; kernel: string | null };

export type NotebookFile = { path: string; name: string; content: NotebookDoc; modified: number; writable: boolean };

export type NbOutput = {
  output_type: "stream" | "execute_result" | "display_data" | "error";
  name?: string;
  text?: string | string[];
  data?: Record<string, string | string[]>;
  metadata?: Record<string, unknown>;
  execution_count?: number | null;
  ename?: string;
  evalue?: string;
  traceback?: string[];
};

export type NbCell = {
  id?: string;
  cell_type: "code" | "markdown" | "raw";
  source: string | string[];
  metadata: Record<string, unknown>;
  outputs?: NbOutput[];
  execution_count?: number | null;
  attachments?: unknown;
};

export type NotebookDoc = { cells: NbCell[]; metadata: Record<string, unknown>; nbformat: number; nbformat_minor: number };

export type SessionGrant = { token: string; user: User; expires_at: number };

export type LeaderboardRow = {
  model: string;
  status: string;
  cv_score: number | null;
  ensemble_weight: number;
  final_mode: string | null;
  cv_repeats: number;
  seconds: number;
  note: string;
};

export type CoreSummary = {
  system: string;
  core_identity: string;
  route: string;
  task_type: "BINARY" | "MULTICLASS" | "REGRESSION";
  metric_id: "roc_auc" | "log_loss" | "mae";
  class_order: string[];
  positive_class: string | null;
  ensemble_selection_score: number | null;
  ensemble_weights: Record<string, number>;
  oof_metrics: Record<string, number>;
  test_metrics?: Record<string, number>;
  budget_seconds: number;
  fit_seconds: number;
  prep_seconds: number;
  seed: number;
  threads: number;
  prep_report: Record<string, string[]>;
  notes: string[];
  execution_class: string;
  leaderboard: LeaderboardRow[];
  registry_model_id?: string;
};

export type JobSummary = {
  run_id: string;
  name: string;
  status: string;
  stage: string;
  architecture: string;
  target: string;
  dataset: string;
  task_type: string;
  metric: string;
  score: number | null;
  budget_minutes: number | null;
  started_at: number | null;
  elapsed_seconds: number | null;
  error: string | null;
  live: boolean;
  compare_count?: number; // systems compared with Vixana (0: Vixana only)
};

export type EngineInfo = { engine: "cpu" | "gpu"; system: string; architecture: string; available: boolean; reason: string };

export type SystemInfo = {
  system: string; label: string; installed: boolean; license: string; vixana: boolean;
  size_gb?: number | null; needs?: string; install?: { state: "installing" | "failed" | "done"; log: string[] };
};

export type ComparisonRow = {
  system: string;
  label: string;
  status: "PENDING" | "RUNNING" | "COMPLETED" | "FAILED" | "UNAVAILABLE" | "SKIPPED";
  metrics: Record<string, number>;
  primary: number | null;
  seconds: number | null;
  error: string;
  rank: number | null;
  // the noise check: gap to the top system (95% paired-bootstrap interval) and its verdict
  verdict?: "top" | "tied" | "behind" | null;
  gap?: number | null;
  gap_low?: number | null;
  gap_high?: number | null;
  own_validation?: number | null; // the system's own estimate on its training rows (optimistic)
  process_seconds?: number | null;
  total_seconds?: number | null; // all folds; seconds is one fit
  progress?: string | null; // "fold 2 of 5" while it runs
};

export type ComparisonSignificance = {
  top: string | null;
  winner: string | null;
  resamples?: number;
  level?: number;
  systems?: Record<string, { gap: number; low: number; high: number; verdict: "top" | "tied" | "behind" }>;
  labels?: Record<string, string>;
  error?: string;
};

export type Comparison = {
  task_type: string;
  metric_id: string;
  higher_is_better: boolean;
  protocol: string;
  train_rows: number;
  holdout_rows: number;
  budget_seconds: number;
  threads?: number;
  results: ComparisonRow[];
  significance?: ComparisonSignificance | null;
  folds?: number; // k-fold cross-validation on all rows (absent: one held-out split)
};

export type JobDetail = JobSummary & {
  comparison: Comparison | null;
  compare_systems: string[];
  messages: string[];
  core_v5_7: CoreSummary | null;
  metrics: Record<string, number>;
  architecture_contract: Record<string, unknown> | null;
  registry_model_id: string | null;
  files: string[];
  notebook_path: string | null;
};

export type ArchitectureCapability = {
  architecture: string;
  selectable: boolean;
  supported_task_types: string[];
};

export type Capabilities = {
  default_architecture: string;
  selectable_architectures: string[];
  architectures: ArchitectureCapability[];
};

export type RegisteredModel = {
  model_id: string;
  run_id: string;
  version: number;
  status: string;
  created_at: string;
  target_col: string;
  task_type: string;
  model_name: string;
  metric_name: string;
  metric_value: number;
  metrics: Record<string, number>;
  notes: string;
};

export type BatchPrediction = {
  model_id: string;
  row_count: number;
  prediction_output_path: string;
  preview: Record<string, unknown>[];
  drift_report: { status: string; missing_columns: string[]; extra_columns: string[] };
};


// ---------------------------------------------------------------- automations (desktop app)
export type ParamSpec = {
  key: string;
  label: string;
  kind: "text" | "number" | "integer" | "bool" | "select" | "json" | "expression" | "path" | "time" | "model"
    | "textarea" | "conditions" | "rules" | "assignments" | "keyvalues" | "aggregations" | "sortfields" | "formfields"
    | "code" | "credential" | "workflow";
  credential_types?: string[];
  default: unknown;
  options?: string[];
  placeholder?: string;
  help?: string;
  required?: boolean;
  min?: number;
  max?: number;
  show_if?: Record<string, unknown>;
};

export type NodeSpec = {
  type: string;
  label: string;
  group: string;
  icon: string;
  inputs: string[];
  optional_input?: boolean;
  outputs: string[];
  description: string;
  params: ParamSpec[];
  hidden?: boolean;
  sub?: "model" | "memory" | "tool";
  ai_inputs?: string[];
  ai_required?: string[];
  wide?: boolean;
  dynamic_outputs?: string;
};

export type NodeSettings = {
  always_output?: boolean; execute_once?: boolean; retry?: boolean; max_tries?: number; wait_ms?: number;
  on_error?: "stop" | "continue" | "error_output"; notes?: string; notes_on_canvas?: boolean;
};
export type FlowNode = {
  id: string; type: string; name: string; x: number; y: number; params: Record<string, unknown>;
  settings?: NodeSettings; disabled?: boolean;
};
export type Credential = { name: string; type: string; fields: string[]; updated: string };
export type FlowEdge = { id: string; source: string; port: string; target: string; target_port?: string | null };

export type Automation = {
  id: string;
  name: string;
  description: string;
  active: boolean;
  nodes: FlowNode[];
  edges: FlowEdge[];
  secret: string;
  created_at: string;
  updated_at: string;
  trigger_type: string | null;
  running: boolean;
};

export type RunSummary = { id: string; trigger: string; status: string; started_at: string; finished_at: string | null; error: string | null; source_file: string | null };

export type AutomationRow = Pick<Automation, "id" | "name" | "description" | "active" | "updated_at" | "trigger_type" | "running"> & {
  nodes: number;
  last_run: RunSummary | null;
};

export type TablePreview = { rows: Record<string, unknown>[]; columns: string[]; count: number };

export type NodeRun = {
  status: "waiting" | "running" | "success" | "error" | "skipped" | "blocked";
  type: string;
  name: string;
  seconds?: number;
  rows_in?: number;
  rows_out?: number;
  outputs?: Record<string, TablePreview>;
  error?: string;
  note?: string;
  notes?: string[];
};

export type RunRecord = RunSummary & { workflow_id: string; nodes: Record<string, NodeRun> };

export type ExperimentModel = {
  run_id: string;
  name: string;
  dataset: string;
  target: string;
  task_type: string;
  metric: string;
  score: number | null;
  higher_is_better: boolean;
  system: string;
  class_order: string[];
  finished_at: number;
};

const AUTO = "/studio/automations";

// ---------------------------------------------------------------- n8n (desktop app) and the Data library
export type InstallJob = { id: string; action: string; status: "running" | "ok" | "error" | "cancelled"; lines: string[] };
export type N8nStatus = {
  installed: boolean; version: string | null; wanted: string; node: string | null; running: boolean; starting: boolean;
  path: string; job: InstallJob | null; error: string | null; home: string;
};
export type LibraryDataset = {
  id: string; name: string; file: string; format: string; rows?: number; columns?: string[]; size: number;
  created: number; source: string; origin?: string | null; kept: boolean; note?: string;
};
export type ColumnInfo = { name: string; type: string; missing: number; unique: number | null };
export type DatasetPreview = { rows: Record<string, unknown>[]; count: number; columns: ColumnInfo[]; sheets: string[] };
export type LibraryModel = {
  id: string; name: string; kind: "vixana" | "sklearn" | "onnx" | "huggingface"; source: "trained" | "uploaded";
  task?: string | null; target?: string | null; metric?: string; score?: number | null; system?: string;
  dataset?: string; created?: number; classes?: string[] | null; features?: string[] | null; size?: number;
  hf_id?: string | null; text_column?: string | null; estimator?: string; architecture?: string | null;
  labels?: string[] | null; inputs?: { name: string; shape: (number | null)[]; type: string }[];
};
export type Extra = { name: string; label: string; installed: boolean; job: InstallJob | null };


// ---------------------------------------------------------------- Data Center (buckets, versions, rules)
export type CenterQuality = { complete_pct: number | null; duplicates: number | null; warnings: number } | null;
export type CenterObject = {
  id: string; name: string; bucket: string; folder: string; path: string; format: string; size: number;
  rows?: number | null; columns?: string[] | null; created?: number; updated?: number; source: string; origin?: string | null;
  kept: boolean; tags: string[]; note: string; protected: boolean; version: number; versions: number; quality: CenterQuality;
  matches?: { in: string; text: string }[]; versioned?: boolean;
};
export type ProfileColumn = {
  name: string; type: string; kind: string; missing: number; missing_pct: number; unique: number | null; constant: boolean;
  min?: number; max?: number; mean?: number;
};
export type Profile = {
  rows: number; columns_count: number; columns: ProfileColumn[]; missing_cells: number; complete_pct: number;
  duplicates: number | null; warnings: string[];
};
export type VersionRow = { n: number; size?: number; rows?: number; created?: number; label: string; columns: number; current?: boolean };
export type Share = { key: string; id: string; name: string; version: number | null; label: string; created: number; expires: number | null; uses: number };
export type CenterDetail = CenterObject & { profile: Profile; version_list: VersionRow[]; shares: Share[] };
export type Bucket = {
  id: string; name: string; description: string; created: number; folders: string[]; agents: string[] | null;
  objects: number; size: number; virtual: boolean;
};
export type FolderNode = { path: string; name: string; objects: number };
export type UsageRow = { objects: number; size: number; rows: number };
export type Usage = {
  objects: number; size: number; current_size: number; version_size: number; found: number;
  by_type: ({ type: string } & UsageRow)[]; by_bucket: ({ bucket: string; name: string } & UsageRow)[];
};
export type CenterOverview = {
  buckets: Bucket[]; tree: { bucket: string; folders: FolderNode[] }[]; usage: Usage; agents: string[];
  share_hours: number[]; event_kinds: string[]; lifecycle_sources: Record<string, string>; main: string; found: string;
};
export type VersionDiff = {
  id: string; old: number; new: number; rows: { old: number; new: number; change: number };
  columns: { added: string[]; removed: string[]; retyped: { name: string; old: string; new: string }[]; old: number; new: number };
  values?: { on_columns: number; rows_only_in_old: number; rows_only_in_new: number; identical: boolean };
};
export type LifecycleRule = { id: string; name: string; enabled: boolean; source: string; older_than_days: number; bucket: string; folder: string };
export type LifecycleCandidate = { id: string; name: string; path: string; size: number; age_days: number; rule: string };
export type LifecyclePlan = { dry_run: boolean; candidates: LifecycleCandidate[]; cleared: LifecycleCandidate[] };
export type EventRule = {
  id: string; name: string; enabled: boolean; on: string[]; bucket: string; folder: string; pattern: string;
  action: { type: "webhook"; url: string } | { type: "experiment"; target: string; minutes: number };
};
export type ActivityEntry = { t: number; kind: string; [key: string]: unknown };
export type SheetData = {
  name: string; rows: (string | number | boolean | null)[][]; formulas: Record<string, string>; truncated?: boolean;
  source?: string | null;
};
export type SheetBook = CenterObject & {
  sheets: SheetData[]; formulas: boolean; multi_sheet: boolean; saves_as: string | null; truncated: boolean; editable: boolean;
};
export type BulkAction = "move" | "copy" | "keep" | "delete" | "tag" | "untag" | "protect" | "unprotect";
export type BulkResult = { results: { id: string; ok: boolean; error?: string }[]; done: number; failed: { id: string; error?: string }[] };

const N8N = "/studio/n8n";
const DEPLOY = "/studio/deploy";
export type CoolifyDashboard = { address: string; cloud: string; local?: string };
const VSCODE = "/studio/vscode";
export type VsCodeStatus = { supported: boolean; installed: boolean; running: boolean; version: string; folder: string;
  job: { status: string; lines: string[] } | null; error: string | null };
export type DeployStatus = { connected: boolean; url: string; github: string; version?: string };
export type Repository = { name: string; private: boolean; branch: string };
export type DeployTarget = { uuid: string; name: string };
export type DeployTargets = { servers: DeployTarget[]; projects: DeployTarget[]; github_apps: DeployTarget[] };
export type DeployApp = { uuid: string; name: string; status: string; url: string; repository: string; branch: string };
export type DeployProgress = { status: string; log: string[]; url: string; app_status: string };
export type PrepareStep = { op: string } & Record<string, unknown>;
export type PreparePage = { rows: Record<string, unknown>[]; count: number; offset: number; columns: ColumnInfo[] };
export type DesktopBackground = { keep_running: boolean; start_at_login: boolean; desktop: boolean; can_start_at_login: boolean };
const LIB = "/studio/library";
const CENTER = `${LIB}/center`;

// ---------------------------------------------------------------- assistant (desktop app)
export type AssistantAgent = {
  id: string; label: string; kind: "claude" | "codex" | "acp"; available: boolean; path: string | null; note: string;
  docs?: string; can_install?: boolean; install_command?: string;
};
export type AgentStatus = { installed: boolean; signed_in: boolean | null; detail: string };
export type SetupJob = { id: string; agent: string; action: "install" | "login"; status: "running" | "ok" | "error" | "cancelled"; lines: string[]; urls: string[] };
export type AssistantProvider = {
  id: string; label: string; kind: "anthropic" | "openai"; base_url: string; model: string; needs_key: boolean;
  key_set: boolean; key_tail: string; key_hint: string; keys_url: string; custom_url: boolean; ready: boolean;
};
export type AssistantThreadInfo = { id: string; title: string; updated: number; agent: string | null; messages: number };
export type AssistantMessage = {
  role: "user" | "assistant"; text: string; at: number; status?: string; error?: string | null;
  tools?: { name: string; title: string; state: string }[];
};
export type AssistantThread = { id: string; agent: string | null; model: string | null; messages: AssistantMessage[]; running: string | null; agent_models: string[] };
export type AssistantEvent =
  | { seq: number; type: "text" | "thinking"; delta: string }
  | { seq: number; type: "tool"; id: string; name: string; title: string; input: Record<string, unknown>; risk: string;
      state: "running" | "waiting" | "done" | "error" | "denied"; result?: string; changed?: boolean }
  | { seq: number; type: "approval"; id: string; name: string; title: string; input: Record<string, unknown> }
  | { seq: number; type: "decision"; id: string; decision: string }
  | { seq: number; type: "info" | "error"; text: string }
  | { seq: number; type: "navigate"; to: string }
  | { seq: number; type: "done"; status: "ok" | "error" | "cancelled" };

export type SkillPack = { id: string; label: string; repo: string; note: string; installed: boolean; skills: number; job: { status: "running" | "ok" | "error"; lines: string[] } | null };
export type StoredWorkflow = { id: string; name: string; active: boolean; created: string; updated: string; nodes: number };
export type Project = { path: string; name: string; added: number; opened?: number; exists: boolean; git: boolean; branch: string; remote: string };
export type CloneJob = { status: "running" | "ok" | "error"; url: string; path: string; lines: string[] };
export type FolderListing = { path: string; parent: string; home: string; folders: { name: string; path: string; git: boolean }[] };

const ASSIST = "/studio/assistant";

export const api = {
  authConfig: () => request<AuthConfig>("/auth/config"),
  me: () => request<{ user: User; mode: AuthConfig["mode"] }>("/auth/me"),
  googleSignIn: (idToken: string, client: string) =>
    request<SessionGrant>("/auth/google", json("POST", { id_token: idToken, client })),
  devSignIn: () => request<SessionGrant>("/auth/dev", json("POST", {})),
  logout: () => request<{ ok: boolean }>("/auth/logout", { method: "POST" }),
  capabilities: () => request<Capabilities>("/architecture/capabilities"),
  jobs: () => request<{ jobs: JobSummary[] }>("/studio/jobs"),
  job: (runId: string) => request<JobDetail>(`/studio/jobs/${encodeURIComponent(runId)}`),
  nameJob: (runId: string, name: string) => request(`/studio/jobs/${encodeURIComponent(runId)}/name`, json("POST", { name })),
  deleteJob: (runId: string) => request<{ deleted: boolean; run_id: string }>(`/studio/jobs/${encodeURIComponent(runId)}`, { method: "DELETE" }),
  stopJob: (runId: string) => request(`/run/${encodeURIComponent(runId)}/stop`, { method: "POST" }),
  startRun: (form: FormData) => request<{ run_id: string; architecture_mode: string }>("/run", { method: "POST", body: form }),
  models: () => request<{ models: RegisteredModel[] }>("/studio/models"),
  deleteRegistryModel: (modelId: string) => request<{ deleted: boolean; model_id: string }>(`/studio/models/${encodeURIComponent(modelId)}`, { method: "DELETE" }),
  model: (modelId: string) => request<RegisteredModel>(`/registry/models/${encodeURIComponent(modelId)}`),
  batchPredict: (modelId: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<BatchPrediction>(`/registry/models/${encodeURIComponent(modelId)}/batch-predict`, { method: "POST", body: form });
  },
  systems: () => request<{ systems: SystemInfo[] }>("/studio/systems"),
  installSystem: (name: string) => request<{ state: string }>(`/studio/systems/${encodeURIComponent(name)}/install`, { method: "POST" }),
  engines: () => request<{ engines: EngineInfo[] }>("/studio/engines"),
  notebooks: () => request<{ notebooks: NotebookEntry[] }>("/studio/notebooks"),
  createNotebook: (name: string) => request<{ path: string; name: string }>("/studio/notebooks", json("POST", { name })),
  notebook: (path: string) => request<NotebookFile>(`/studio/notebooks/file/${encodePath(path)}`),
  saveNotebook: (path: string, content: unknown) =>
    request<{ path: string; modified: number }>(`/studio/notebooks/file/${encodePath(path)}`, json("PUT", { content })),
  renameNotebook: (path: string, name: string) =>
    request<{ path: string; name: string }>(`/studio/notebooks/rename/${encodePath(path)}`, json("POST", { name })),
  moveNotebook: (path: string, folder: string) =>
    request<{ path: string; name: string; folder: string }>(`/studio/notebooks/move/${encodePath(path)}`, json("POST", { folder })),
  trashNotebook: (path: string) => request<{ trashed: boolean }>(`/studio/notebooks/file/${encodePath(path)}`, { method: "DELETE" }),
  kernels: () => request<{ kernels: { path: string; state: string; last_used: number }[] }>("/studio/notebooks/kernels"),
  stopKernel: (path: string) => request<{ stopped: boolean; path: string }>(`/studio/notebooks/kernels/stop/${encodePath(path)}`, { method: "POST" }),
  automationStatus: () => request<{ enabled: boolean; files_dir: string | null }>(`${AUTO}/status`),
  automationCatalog: () => request<{ nodes: NodeSpec[] }>(`${AUTO}/catalog`),
  automationModels: () => request<{ models: ExperimentModel[] }>(`${AUTO}/models`),
  automations: () => request<{ automations: AutomationRow[] }>(AUTO),
  automation: (id: string) => request<Automation>(`${AUTO}/${encodeURIComponent(id)}`),
  createAutomation: (data: Partial<Automation>) => request<Automation>(AUTO, json("POST", data)),
  saveAutomation: (id: string, data: Partial<Automation>) => request<Automation>(`${AUTO}/${encodeURIComponent(id)}`, json("PUT", data)),
  deleteAutomation: (id: string) => request<{ deleted: boolean }>(`${AUTO}/${encodeURIComponent(id)}`, { method: "DELETE" }),
  runAutomation: (id: string, rows?: Record<string, unknown>[]) =>
    request<RunRecord>(`${AUTO}/${encodeURIComponent(id)}/run`, json("POST", rows ? { rows } : {})),
  automationRuns: (id: string) => request<{ runs: RunSummary[]; running: boolean }>(`${AUTO}/${encodeURIComponent(id)}/runs`),
  automationRun: (id: string, runId: string) => request<RunRecord>(`${AUTO}/${encodeURIComponent(id)}/runs/${encodeURIComponent(runId)}`),
  executeStep: (id: string, until: string) => request<RunRecord>(`${AUTO}/${encodeURIComponent(id)}/run`, json("POST", { until })),
  automationChat: (id: string, message: string, sessionId: string) =>
    request<{ run_id: string; status: string; error: string | null; reply: string }>(`${AUTO}/${encodeURIComponent(id)}/chat`, json("POST", { message, sessionId })),
  credentials: () => request<{ credentials: Credential[] }>(`${AUTO}/credentials/list`),
  saveCredential: (name: string, type: string, data: Record<string, string>) =>
    request<{ saved: string }>(`${AUTO}/credentials/item/${encodeURIComponent(name)}`, json("PUT", { type, data })),
  deleteCredential: (name: string) => request<{ deleted: boolean }>(`${AUTO}/credentials/item/${encodeURIComponent(name)}`, { method: "DELETE" }),
  skillPacks: () => request<{ packs: SkillPack[]; folder: string }>(`${ASSIST}/skill-packs`),
  installSkillPack: (id: string, url = "") => request<unknown>(`${ASSIST}/skill-packs/${encodeURIComponent(id)}/install`, json("POST", { url })),
  updateSkillPack: (id: string) => request<unknown>(`${ASSIST}/skill-packs/${encodeURIComponent(id)}/update`, { method: "POST" }),
  removeSkillPack: (id: string) => request<{ removed: boolean }>(`${ASSIST}/skill-packs/${encodeURIComponent(id)}`, { method: "DELETE" }),
  assistantAgents: () => request<{ agents: AssistantAgent[]; providers: AssistantProvider[]; automation_agent?: string; automation_model?: string }>(`${ASSIST}/agents`),
  assistantCapabilities: (folder = "") =>
    request<{
      connectors: { id: string; label: string; ready: boolean; detail: string }[];
      skills: { name: string; description: string; path: string }[];
      plugins: { name: string; type: string; source: string }[];
    }>(`${ASSIST}/capabilities${folder ? `?folder=${encodeURIComponent(folder)}` : ""}`),
  setAutomationAgent: (agent: string, model: string) =>
    request<{ agents: AssistantAgent[]; providers: AssistantProvider[]; automation_agent?: string; automation_model?: string }>(`${ASSIST}/automation-agent`, json("PUT", { agent, model })),
  setProvider: (id: string, data: { api_key?: string; clear_key?: boolean; base_url?: string; model?: string }) =>
    request<AssistantProvider>(`${ASSIST}/providers/${encodeURIComponent(id)}`, json("PUT", data)),
  providerModels: (id: string) => request<{ models: string[] }>(`${ASSIST}/providers/${encodeURIComponent(id)}/models`),
  agentStatus: (id: string) => request<AgentStatus>(`${ASSIST}/agents/${encodeURIComponent(id)}/status`),
  agentSetup: (id: string, action: "install" | "login") => request<SetupJob>(`${ASSIST}/agents/${encodeURIComponent(id)}/${action}`, { method: "POST" }),
  n8nStatus: () => request<N8nStatus>(`${N8N}/status`),
  n8nInstall: () => request<InstallJob>(`${N8N}/install`, { method: "POST" }),
  n8nInstallCancel: () => request<N8nStatus>(`${N8N}/install/cancel`, { method: "POST" }),
  n8nStart: () => request<N8nStatus>(`${N8N}/start`, { method: "POST" }),
  n8nStop: () => request<N8nStatus>(`${N8N}/stop`, { method: "POST" }),
  n8nToggleWorkflow: (id: string, active: boolean) => request<{ id: string; active: boolean }>(`${N8N}/workflows/${encodeURIComponent(id)}/active`, json("POST", { active })),
  n8nDeleteWorkflow: (id: string) => request<{ deleted: boolean; id: string }>(`${N8N}/workflows/${encodeURIComponent(id)}`, { method: "DELETE" }),
  desktopBackground: () => request<DesktopBackground>("/studio/desktop/background"),
  setDesktopBackground: (patch: Partial<Pick<DesktopBackground, "keep_running" | "start_at_login">>) =>
    request<DesktopBackground>("/studio/desktop/background", json("PUT", patch)),
  n8nFocus: (workflowId: string) => request<{ ok: boolean }>(`${N8N}/focus`, json("POST", { workflow_id: workflowId })),
  n8nSession: () => request<{ ok: boolean; path: string }>(`${N8N}/session`, { method: "POST" }),
  datasets: () => request<{ datasets: LibraryDataset[] }>(`${LIB}/datasets`),
  datasetPreview: (id: string, sheet?: string) =>
    request<DatasetPreview>(`${LIB}/datasets/preview?id=${encodeURIComponent(id)}&rows=50${sheet ? `&sheet=${encodeURIComponent(sheet)}` : ""}`),
  vscodeStatus: () => request<VsCodeStatus>(`${VSCODE}/status`),
  vscodeInstall: () => request<unknown>(`${VSCODE}/install`, { method: "POST" }),
  vscodeOpen: (folder: string, theme = "") => request<VsCodeStatus>(`${VSCODE}/open`, json("POST", { folder, theme })),
  vscodeStop: () => request<VsCodeStatus>(`${VSCODE}/stop`, { method: "POST" }),
  vscodeAgents: () => request<{ agents: Record<string, boolean>; running: boolean }>(`${VSCODE}/agents`),
  vscodeAgent: (agent: string) => request<{ opened: boolean }>(`${VSCODE}/agent`, json("POST", { agent })),
  vscodePlug: () => request<{ written: string[] }>(`${VSCODE}/plug`, { method: "POST" }),
  vscodeExport: () => request<{ written: string[] }>(`${VSCODE}/automations`, { method: "POST" }),
  vscodeProjects: () => request<{ projects: Project[]; default: string; clone: CloneJob | null }>(`${VSCODE}/projects`),
  addProject: (path: string) => request<Project>(`${VSCODE}/projects`, json("POST", { path })),
  removeProject: (path: string) => request<{ removed: boolean }>(`${VSCODE}/projects?path=${encodeURIComponent(path)}`, { method: "DELETE" }),
  browseFolders: (path: string) => request<FolderListing>(`${VSCODE}/browse?path=${encodeURIComponent(path)}`),
  cloneProject: (url: string) => request<CloneJob>(`${VSCODE}/projects/clone`, json("POST", { url })),
  n8nWorkflows: () => request<{ workflows: StoredWorkflow[]; running: boolean; installed: boolean }>(`${N8N}/workflows`),
  vscodeWebhook: (repo: string, address: string) => request<{ repository: string }>(`${VSCODE}/webhook`, json("POST", { repo, address })),
  coolifyDashboard: () => request<CoolifyDashboard>(`${DEPLOY}/dashboard`),
  openCoolify: (address: string) => request<CoolifyDashboard>(`${DEPLOY}/dashboard`, json("POST", { address })),
  forgetCoolify: () => request<CoolifyDashboard>(`${DEPLOY}/dashboard`, { method: "DELETE" }),
  deployStatus: () => request<DeployStatus>(`${DEPLOY}/status`),
  connectCoolify: (url: string, token: string) => request<DeployStatus>(`${DEPLOY}/connection`, json("PUT", { url, token })),
  disconnectCoolify: () => request<DeployStatus>(`${DEPLOY}/connection`, { method: "DELETE" }),
  deployRepositories: () => request<{ repositories: Repository[] }>(`${DEPLOY}/repositories`),
  deployTargets: () => request<DeployTargets>(`${DEPLOY}/targets`),
  deployApplications: () => request<{ applications: DeployApp[] }>(`${DEPLOY}/applications`),
  deployRepository: (body: { repo: string; branch: string; server: string; project: string; port: number; private: boolean; github_app: string }) =>
    request<{ app: string; deployment: string; message?: string }>(`${DEPLOY}/deploy`, json("POST", body)),
  redeploy: (app: string) => request<{ app: string; deployment: string; message?: string }>(`${DEPLOY}/applications/${encodeURIComponent(app)}/redeploy`, { method: "POST" }),
  deployment: (deployment: string, app: string) => request<DeployProgress>(`${DEPLOY}/deployments/${encodeURIComponent(deployment)}?app=${encodeURIComponent(app)}`),
  prepareDataset: (body: { id: string; steps: PrepareStep[]; offset?: number; limit?: number }) =>
    request<PreparePage>(`${LIB}/datasets/prepare`, json("POST", body)),
  savePrepared: (body: { id: string; steps: PrepareStep[]; name: string; format: string }) =>
    request<LibraryDataset>(`${LIB}/datasets/prepare/save`, json("POST", body)),
  datasetDownloadUrl: (id: string) => `${API}${LIB}/datasets/download?id=${encodeURIComponent(id)}`,
  uploadDatasets: (files: File[]) => {
    const form = new FormData();
    files.forEach((f) => form.append("files", f));
    return request<{ added: LibraryDataset[] }>(`${LIB}/datasets/upload`, { method: "POST", body: form });
  },
  keepDataset: (id: string) => request<LibraryDataset>(`${LIB}/datasets/keep?id=${encodeURIComponent(id)}`, { method: "POST" }),
  renameDataset: (id: string, name: string) => request<LibraryDataset>(`${LIB}/datasets/rename?id=${encodeURIComponent(id)}`, json("POST", { name })),
  deleteDataset: (id: string) => request<{ deleted: boolean }>(`${LIB}/datasets?id=${encodeURIComponent(id)}`, { method: "DELETE" }),
  center: () => request<CenterOverview>(`${CENTER}/overview`),
  centerObjects: (q: { bucket?: string; folder?: string; recursive?: boolean; type?: string; tag?: string; source?: string }) => {
    const p = new URLSearchParams();
    Object.entries(q).forEach(([k, v]) => { if (v !== undefined && v !== "") p.set(k, String(v)); });
    return request<{ objects: CenterObject[] }>(`${CENTER}/objects?${p}`);
  },
  centerSearch: (q: string) => request<{ results: CenterObject[] }>(`${CENTER}/search?q=${encodeURIComponent(q)}`),
  centerObject: (id: string) => request<CenterDetail>(`${CENTER}/object?id=${encodeURIComponent(id)}`),
  patchObject: (id: string, body: { name?: string; tags?: string[]; note?: string; protected?: boolean }) =>
    request<CenterObject>(`${CENTER}/object?id=${encodeURIComponent(id)}`, json("PATCH", body)),
  centerUpload: (items: { file: File; path: string }[], bucket: string, folder: string, tags = "") => {
    const form = new FormData();
    form.append("bucket", bucket);
    form.append("folder", folder);
    form.append("tags", tags);
    items.forEach((i) => form.append("files", i.file, i.path));
    return request<{ added: CenterObject[] }>(`${CENTER}/upload`, { method: "POST", body: form });
  },
  openSheet: (id: string) => request<SheetBook>(`${CENTER}/sheet?id=${encodeURIComponent(id)}`),
  saveSheet: (id: string, body: { sheets: SheetData[]; mode: "version" | "new"; name?: string; base_version?: number | null }) =>
    request<CenterObject>(`${CENTER}/sheet?id=${encodeURIComponent(id)}`, json("PUT", body)),
  bulk: (body: { ids: string[]; action: BulkAction; bucket?: string; folder?: string; tags?: string[] }) =>
    request<BulkResult>(`${CENTER}/bulk`, json("POST", body)),
  createBucket: (name: string, description = "") => request<Bucket>(`${CENTER}/buckets`, json("POST", { name, description })),
  patchBucket: (id: string, body: { name?: string; description?: string }) => request<Bucket>(`${CENTER}/buckets/${encodeURIComponent(id)}`, json("PATCH", body)),
  bucketAccess: (id: string, agents: string[] | null) => request<Bucket>(`${CENTER}/buckets/${encodeURIComponent(id)}/access`, json("PUT", { agents })),
  deleteBucket: (id: string, moveTo?: string) =>
    request<{ deleted: boolean; moved: number }>(`${CENTER}/buckets/${encodeURIComponent(id)}${moveTo ? `?move_to=${encodeURIComponent(moveTo)}` : ""}`, { method: "DELETE" }),
  createFolder: (bucket: string, path: string) => request<{ bucket: string; path: string }>(`${CENTER}/folders`, json("POST", { bucket, path })),
  deleteFolder: (bucket: string, path: string) =>
    request<{ deleted: boolean }>(`${CENTER}/folders?bucket=${encodeURIComponent(bucket)}&path=${encodeURIComponent(path)}`, { method: "DELETE" }),
  versionDiff: (id: string, a: number, b?: number) =>
    request<VersionDiff>(`${CENTER}/versions/diff?id=${encodeURIComponent(id)}&a=${a}${b ? `&b=${b}` : ""}`),
  restoreVersion: (id: string, n: number) => request<CenterObject>(`${CENTER}/versions/restore?id=${encodeURIComponent(id)}&n=${n}`, { method: "POST" }),
  deleteVersion: (id: string, n: number) => request<{ deleted: boolean }>(`${CENTER}/versions?id=${encodeURIComponent(id)}&n=${n}`, { method: "DELETE" }),
  versionDownloadUrl: (id: string, n: number) => `${API}${CENTER}/versions/download?id=${encodeURIComponent(id)}&n=${n}`,
  createShare: (body: { id: string; hours: number; version?: number | null; label?: string }) =>
    request<{ token: string; path: string; share: Share }>(`${CENTER}/shares`, json("POST", body)),
  revokeShare: (key: string) => request<{ revoked: boolean }>(`${CENTER}/shares/${encodeURIComponent(key)}`, { method: "DELETE" }),
  lifecycle: () => request<{ rules: LifecycleRule[]; sources: Record<string, string>; preview: LifecyclePlan }>(`${CENTER}/lifecycle`),
  setLifecycle: (rule: Partial<LifecycleRule>) => request<LifecycleRule>(`${CENTER}/lifecycle`, json("PUT", rule)),
  deleteLifecycle: (id: string) => request<{ deleted: boolean }>(`${CENTER}/lifecycle/${encodeURIComponent(id)}`, { method: "DELETE" }),
  runLifecycle: (dryRun: boolean) => request<LifecyclePlan>(`${CENTER}/lifecycle/run?dry_run=${dryRun}`, { method: "POST" }),
  centerEvents: () => request<{ rules: EventRule[]; log: ActivityEntry[] }>(`${CENTER}/events`),
  setEventRule: (rule: Partial<EventRule>) => request<EventRule>(`${CENTER}/events`, json("PUT", rule)),
  deleteEventRule: (id: string) => request<{ deleted: boolean }>(`${CENTER}/events/${encodeURIComponent(id)}`, { method: "DELETE" }),
  centerActivity: (kind = "") => request<{ activity: ActivityEntry[] }>(`${CENTER}/activity?limit=100${kind ? `&kind=${kind}` : ""}`),
  libraryModels: () => request<{ models: LibraryModel[]; hf_tasks: string[] }>(`${LIB}/models`),
  uploadModel: (fields: Record<string, string>, files: File[]) => {
    const form = new FormData();
    Object.entries(fields).forEach(([k, v]) => form.append(k, v));
    files.forEach((f) => form.append("files", f, (f as File & { webkitRelativePath?: string }).webkitRelativePath || f.name));
    return request<LibraryModel>(`${LIB}/models/upload`, { method: "POST", body: form });
  },
  deleteModel: (id: string) => request<{ deleted: boolean }>(`${LIB}/models?id=${encodeURIComponent(id)}`, { method: "DELETE" }),
  predictModel: (id: string, body: { rows?: Record<string, unknown>[]; dataset?: string; text_column?: string }) =>
    request<{ rows: Record<string, unknown>[] }>(`${LIB}/models/predict?id=${encodeURIComponent(id)}`, json("POST", body)),
  extras: () => request<{ extras: Extra[] }>(`${LIB}/extras`),
  installExtra: (name: string) => request<InstallJob>(`${LIB}/extras/${encodeURIComponent(name)}/install`, { method: "POST" }),
  extraJob: (id: string) => request<InstallJob>(`${LIB}/extras/job/${encodeURIComponent(id)}`),
  uploadNotebook: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<{ path: string; name: string }>(`/studio/notebooks/upload`, { method: "POST", body: form });
  },
  setupJob: (job: string) => request<SetupJob>(`${ASSIST}/setup/${encodeURIComponent(job)}`),
  setupInput: (job: string, text: string) => request<SetupJob>(`${ASSIST}/setup/${encodeURIComponent(job)}/input`, json("POST", { text })),
  setupCancel: (job: string) => request<SetupJob>(`${ASSIST}/setup/${encodeURIComponent(job)}/cancel`, { method: "POST" }),
  openUrl: (url: string) => request<{ opened: boolean }>(`${ASSIST}/open-url`, json("POST", { url })),
  assistantThreads: (kind: string, target: string) =>
    request<{ threads: AssistantThreadInfo[] }>(`${ASSIST}/threads?kind=${encodeURIComponent(kind)}&target=${encodeURIComponent(target)}`),
  assistantThread: (kind: string, id: string, target: string) =>
    request<AssistantThread>(`${ASSIST}/threads/${encodeURIComponent(kind)}/${encodeURIComponent(id)}?target=${encodeURIComponent(target)}`),
  assistantChat: (data: { kind: string; target: string; text: string; agent: string; model: string; mode: string; thread_id: string | null }) =>
    request<{ run_id: string; thread_id: string }>(`${ASSIST}/chat`, json("POST", data)),
  assistantDecide: (run: string, call: string, decision: "allow" | "always" | "deny") =>
    request<{ ok: boolean }>(`${ASSIST}/runs/${encodeURIComponent(run)}/approvals/${encodeURIComponent(call)}`, json("POST", { decision })),
  assistantCancel: (run: string) => request<{ ok: boolean }>(`${ASSIST}/runs/${encodeURIComponent(run)}/cancel`, { method: "POST" }),
};

/** A chat run's events as they come (server-sent events read with fetch, so the desktop token can go along). */
export async function streamAssistant(runId: string, after: number, onEvent: (e: AssistantEvent) => void, signal: AbortSignal): Promise<void> {
  const token = sessionToken();
  const headers = new Headers();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const response = await fetch(`${API}${ASSIST}/runs/${encodeURIComponent(runId)}/events?after=${after}`, { headers, credentials: "include", signal });
  if (!response.ok || !response.body) throw new ApiError(`The assistant's stream failed (${response.status})`, response.status);
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) return;
    buffer += decoder.decode(value, { stream: true });
    let cut: number;
    while ((cut = buffer.indexOf("\n\n")) >= 0) {
      const block = buffer.slice(0, cut);
      buffer = buffer.slice(cut + 2);
      for (const line of block.split("\n")) if (line.startsWith("data:")) onEvent(JSON.parse(line.slice(5)) as AssistantEvent);
    }
  }
}

/** Browser sign-in on a server: the backend redirects to Google and back. */
export const googleStartUrl = (returnTo: string) => `${API}/auth/google/start?return_to=${encodeURIComponent(returnTo)}`;

export const encodePath = (path: string) => path.split("/").map(encodeURIComponent).join("/");

/** The live kernel connection for one notebook (same origin, so the session cookie goes along). */
export function notebookSocketUrl(path: string): string {
  const url = new URL(`${API}/studio/notebooks/ws/${encodePath(path)}`, window.location.href);
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  const token = sessionToken();
  if (token) url.searchParams.set("token", token);
  return url.toString();
}

export const downloadUrl = (runId: string, file: string) =>
  `${API}/download/${encodeURIComponent(runId)}/${file.split("/").map(encodeURIComponent).join("/")}`;

export const predictionUrl = (outputPath: string) =>
  `${API}/studio/predictions/${encodeURIComponent(outputPath.split(/[\\/]/).pop() ?? "")}`;


/** The address other programs on this computer post rows to (the desktop backend keeps one port when it can). */
export const webhookUrl = (a: Pick<Automation, "id" | "secret">) =>
  new URL(`${API}${AUTO}/hooks/${encodeURIComponent(a.id)}/${encodeURIComponent(a.secret)}`, window.location.href).toString();

export const formUrl = (a: Pick<Automation, "id" | "secret">) =>
  new URL(`${API}${AUTO}/forms/${encodeURIComponent(a.id)}/${encodeURIComponent(a.secret)}`, window.location.href).toString();
