import type {
  Account, AgentProfile, ApiError, Approval, AuditEvent, DocumentList, Me, Role, SavedRun, StoredDocument, StreamEvent, Template,
  TemplateBody,
} from "./types";

// The default uses the page's own host name. The session cookie is SameSite=Strict, so the page and the API
// must share a host name: a page on localhost cannot use a cookie set by 127.0.0.1.
// The deployed app reaches the API on its own address through the proxy. A development server, without the
// proxy, calls port 8000 of the same host. NEXT_PUBLIC_API_URL, set at build time, overrides both.
const base = () => process.env.NEXT_PUBLIC_API_URL
  ?? (process.env.NODE_ENV === "development" ? `${window.location.protocol}//${window.location.hostname}:8000` : "");
const RETRY_DELAYS = [500, 1000, 2000, 4000];

export class RunError extends Error {
  constructor(public detail: ApiError) {
    super(detail.message);
  }
}

export type SystemStatus = { provider?: string; model: string; provider_status: string; model_status: string };
export type ToolInfo = {
  name: string; available: boolean; enabled?: boolean; description?: string; network?: boolean; permission?: string;
  input_schema?: { properties?: Record<string, { type?: string; description?: string; maxLength?: number }>; required?: string[] };
};
export type Health = { version: string; registration: boolean };

async function request(path: string, init?: RequestInit): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(base() + path, { ...init, credentials: "include" });
  } catch (error) {
    if (init?.signal?.aborted) throw error;
    throw new RunError({ code: "backend_unreachable", message: "The Orchiraa backend did not answer." });
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new RunError(body?.error ?? { code: "http_error", message: `The backend returned HTTP ${response.status}.` });
  }
  return response;
}

async function get<T>(path: string): Promise<T> {
  return (await request(path)).json();
}

const postJson = (path: string, body: object) => request(path, {
  method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
});

async function post<T>(path: string, body: object): Promise<T> {
  return (await postJson(path, body)).json();
}

/** Exchanges the API token, or a username and password, for a session cookie. */
export const signIn = async (credentials: { token: string } | { username: string; password: string }) =>
  void await postJson("/api/v1/session", credentials);
export const register = async (username: string, password: string) =>
  void await postJson("/api/v1/register", { username, password });
export const getHealth = () => get<Health>("/health");
export const getMe = () => get<Me>("/api/v1/me");
export const signOut = async () => void await request("/api/v1/session", { method: "DELETE" });
export const signOutEverywhere = async () => void await postJson("/api/v1/session/revoke", {});
export const changePassword = async (current_password: string, new_password: string) =>
  void await postJson("/api/v1/me/password", { current_password, new_password });

export async function getBackend() {
  const [status, catalog, me] = await Promise.all([
    get<SystemStatus>("/api/v1/system/status"),
    get<{ tools: ToolInfo[] }>("/api/v1/tools"),
    get<Me>("/api/v1/me"),
  ]);
  return { status, tools: catalog.tools, me };
}

const send = (method: string, path: string, body?: object) => request(path, {
  method, headers: body ? { "Content-Type": "application/json" } : undefined, body: body && JSON.stringify(body),
});

export const listUsers = async () => (await get<{ users: Account[] }>("/api/v1/users")).users;
export const createUser = async (username: string, password: string, role: Role) =>
  (await send("POST", "/api/v1/users", { username, password, role })).json() as Promise<Account>;
export const updateUser = async (id: string, change: { role?: Role; disabled?: boolean; password?: string }) =>
  (await send("PATCH", `/api/v1/users/${encodeURIComponent(id)}`, change)).json() as Promise<Account>;
export const deleteUser = async (id: string) => void await send("DELETE", `/api/v1/users/${encodeURIComponent(id)}`);
export const getAudit = async () => (await get<{ events: AuditEvent[] }>("/api/v1/audit?limit=50")).events;

export const startRun = (objective: string, maxTasks: number | null, templateId?: string | null) =>
  post<SavedRun>("/api/v1/runs", { objective, ...(maxTasks ? { max_tasks: maxTasks } : {}),
    ...(templateId ? { template_id: templateId } : {}) });
export const cancelRun = (id: string) => post<SavedRun>(`/api/v1/runs/${id}/cancel`, {});
export const getRun = (id: string) => get<SavedRun>(`/api/v1/runs/${encodeURIComponent(id)}`);
export const listRuns = async (limit = 20) => (await get<{ runs: SavedRun[] }>(`/api/v1/runs?limit=${limit}`)).runs;

export const listTemplates = async () => (await get<{ templates: Template[] }>("/api/v1/templates")).templates;
export const saveTemplate = async (body: TemplateBody, id?: string) =>
  (await send(id ? "PUT" : "POST", id ? `/api/v1/templates/${encodeURIComponent(id)}` : "/api/v1/templates", body))
    .json() as Promise<Template>;
export const deleteTemplate = async (id: string) =>
  void await send("DELETE", `/api/v1/templates/${encodeURIComponent(id)}`);

export const listAgents = async () => (await get<{ agents: AgentProfile[] }>("/api/v1/agents")).agents;
export const setGuidance = async (name: string, guidance: string) =>
  (await send("PUT", `/api/v1/agents/${encodeURIComponent(name)}`, { guidance })).json() as Promise<AgentProfile>;

export const setTool = async (name: string, enabled: boolean) =>
  (await send("PUT", `/api/v1/tools/${encodeURIComponent(name)}`, { enabled })).json() as Promise<ToolInfo>;

export const listApprovals = async (status?: Approval["status"]) =>
  (await get<{ approvals: Approval[] }>(`/api/v1/approvals${status ? `?status=${status}` : ""}`)).approvals;
export const decideApproval = async (id: string, decision: "approve" | "reject") =>
  (await send("POST", `/api/v1/approvals/${encodeURIComponent(id)}`, { decision })).json() as Promise<Approval>;

export const listDocuments = () => get<DocumentList>("/api/v1/documents");
export const deleteDocument = async (id: string) =>
  void await request(`/api/v1/documents/${encodeURIComponent(id)}`, { method: "DELETE" });

// Browsers often leave the type of a Markdown file empty, so the extension decides.
export function mediaType(name: string) {
  const lower = name.toLowerCase();
  if (lower.endsWith(".pdf")) return "application/pdf";
  return lower.endsWith(".md") || lower.endsWith(".markdown") ? "text/markdown" : "text/plain";
}

export async function uploadDocument(file: File, title: string): Promise<StoredDocument> {
  const response = await request(`/api/v1/documents?title=${encodeURIComponent(title)}`, {
    method: "POST", headers: { "Content-Type": mediaType(file.name) }, body: file,
  });
  return response.json();
}

const isFinal =(event: StreamEvent) =>
  event.type === "run_completed" || event.type === "run_failed" || event.type === "run_cancelled";

/** Yields events from one connection until it closes for any reason. */
async function* readEvents(id: string, after: number, signal: AbortSignal): AsyncGenerator<StreamEvent> {
  const response = await request(`/api/v1/runs/${id}/events?after=${after}`, { signal });
  if (!response.body) return;
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  try {
    while (true) {
      let chunk;
      try {
        chunk = await reader.read();
      } catch (error) {
        if (signal.aborted) throw error;
        return;
      }
      if (chunk.done) return;
      buffer += decoder.decode(chunk.value, { stream: true });
      const blocks = buffer.split("\n\n");
      buffer = blocks.pop() ?? "";
      for (const block of blocks) {
        const data = block.split("\n").find((line) => line.startsWith("data: "));
        if (data) yield JSON.parse(data.slice(6)); // Blocks without data are keep-alive comments.
      }
    }
  } finally {
    reader.cancel().catch(() => {});
  }
}

/**
 * Yields a run's saved events, then live ones, and reconnects when the connection drops.
 * Yields "reconnecting" before each new attempt. Throws RunError after several attempts without progress.
 */
export async function* followRun(id: string, signal: AbortSignal): AsyncGenerator<StreamEvent | "reconnecting"> {
  let after = 0;
  let failures = 0;
  while (true) {
    try {
      for await (const event of readEvents(id, after, signal)) {
        after = event.sequence;
        failures = 0;
        yield event;
        if (isFinal(event)) return;
      }
    } catch (error) {
      if (!(error instanceof RunError) || error.detail.code !== "backend_unreachable") throw error;
    }
    if (failures === RETRY_DELAYS.length) {
      throw new RunError({ code: "connection_lost", message: "The page lost its connection to the backend." });
    }
    yield "reconnecting";
    await new Promise((resolve) => setTimeout(resolve, RETRY_DELAYS[failures]));
    signal.throwIfAborted();
    failures += 1;
  }
}
