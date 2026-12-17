import type { ApiError, StreamEvent } from "./types";

const BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";

export class RunError extends Error {
  constructor(public detail: ApiError) {
    super(detail.message);
  }
}

export type SystemStatus = { model: string; provider_status: string; model_status: string };
export type ToolInfo = { name: string; available: boolean };

async function get<T>(path: string): Promise<T> {
  const response = await fetch(BASE + path);
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.json();
}

export async function getBackend() {
  const [status, catalog] = await Promise.all([
    get<SystemStatus>("/api/v1/system/status"),
    get<{ tools: ToolInfo[] }>("/api/v1/tools"),
  ]);
  return { status, tools: catalog.tools };
}

/** Yields progress events. Throws RunError when the run cannot start or the connection drops early. */
export async function* streamResearch(
  objective: string,
  maxTasks: number,
  signal: AbortSignal,
): AsyncGenerator<StreamEvent> {
  let response: Response;
  try {
    response = await fetch(`${BASE}/api/v1/workflows/research/stream`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ objective, max_tasks: maxTasks }),
      signal,
    });
  } catch (error) {
    if (signal.aborted) throw error;
    throw new RunError({ code: "backend_unreachable", message: "The Orchiraa backend did not answer." });
  }
  if (!response.ok || !response.body) {
    const body = await response.json().catch(() => null);
    throw new RunError(body?.error ?? { code: "http_error", message: `The backend returned HTTP ${response.status}.` });
  }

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
        break;
      }
      if (chunk.done) break;
      buffer += decoder.decode(chunk.value, { stream: true });
      const blocks = buffer.split("\n\n");
      buffer = blocks.pop() ?? "";
      for (const block of blocks) {
        const data = block.split("\n").find((line) => line.startsWith("data: "));
        if (!data) continue; // A keep-alive comment.
        const event: StreamEvent = JSON.parse(data.slice(6));
        yield event;
        if (event.type === "run_completed" || event.type === "run_failed") return;
      }
    }
  } finally {
    reader.cancel().catch(() => {});
  }
  throw new RunError({ code: "connection_lost", message: "The connection closed before the run finished." });
}
