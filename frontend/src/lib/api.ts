import type { ApiError, SavedRun, StreamEvent } from "./types";

const BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";
const RETRY_DELAYS = [500, 1000, 2000, 4000];

export class RunError extends Error {
  constructor(public detail: ApiError) {
    super(detail.message);
  }
}

export type SystemStatus = { model: string; provider_status: string; model_status: string };
export type ToolInfo = { name: string; available: boolean };

async function request(path: string, init?: RequestInit): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(BASE + path, init);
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

async function post<T>(path: string, body: object): Promise<T> {
  const response = await request(path, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  return response.json();
}

export async function getBackend() {
  const [status, catalog] = await Promise.all([
    get<SystemStatus>("/api/v1/system/status"),
    get<{ tools: ToolInfo[] }>("/api/v1/tools"),
  ]);
  return { status, tools: catalog.tools };
}

export const startRun = (objective: string, maxTasks: number) =>
  post<SavedRun>("/api/v1/runs", { objective, max_tasks: maxTasks });
export const cancelRun = (id: string) => post<SavedRun>(`/api/v1/runs/${id}/cancel`, {});
export const getRun = (id: string) => get<SavedRun>(`/api/v1/runs/${encodeURIComponent(id)}`);
export const listRuns = async () => (await get<{ runs: SavedRun[] }>("/api/v1/runs")).runs;

const isFinal = (event: StreamEvent) =>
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
