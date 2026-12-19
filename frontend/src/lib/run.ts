import type {
  ApiError, Approval, Evidence, PartialResult, Review, RunResult, StreamEvent, Task, TokenUsage,
} from "./types";

const AGENTS: Record<string, string> = {
  planner: "Plan",
  supervisor: "Pick task",
  research_select: "Choose tools",
  executor: "Run tools",
  research_summarize: "Summarize",
  analyst: "Analyze",
  verification: "Review",
  report: "Write report",
  finalizer: "Finalize",
};

export const agentLabel = (name: string) => AGENTS[name] ?? name;

export type Step = { agent: string; taskId?: number; state: "active" | "done" | "failed"; durationMs?: number };

export type Run = {
  phase: "idle" | "running" | "completed" | "failed" | "cancelled" | "lost";
  reconnecting: boolean;
  startedAt?: number;
  lastAt?: number;
  steps: Step[];
  tasks: Task[];
  evidence: Evidence[];
  reviews: Review[];
  modelCalls: number;
  tokens?: TokenUsage;
  result?: RunResult;
  error?: ApiError;
  partial?: PartialResult;
  // The latest approval request of the run, while it waits and after the decision.
  approval?: Approval;
};

export type Action =
  | { type: "start" }
  | { type: "reconnecting" }
  | { type: "fail"; error: ApiError }
  | { type: "event"; event: StreamEvent };

export const initialRun: Run = {
  phase: "idle", reconnecting: false, steps: [], tasks: [], evidence: [], reviews: [], modelCalls: 0,
};

function stop(run: Run, phase: "failed" | "cancelled", error?: ApiError): Run {
  const steps = run.steps.map((step) => (step.state === "active" ? { ...step, state: "failed" as const } : step));
  return { ...run, phase, error, steps, reconnecting: false };
}

export function reducer(previous: Run, action: Action): Run {
  if (action.type === "start") return { ...initialRun, phase: "running" };
  if (action.type === "reconnecting") return { ...previous, reconnecting: true };
  if (action.type === "fail") {
    // A lost connection says nothing about the run itself, so its steps keep their last known state.
    if (action.error.code === "connection_lost") {
      return { ...previous, phase: "lost", error: action.error, reconnecting: false };
    }
    return stop(previous, "failed", action.error);
  }

  const event = action.event;
  const at = Date.parse(event.timestamp);
  const run = { ...previous, reconnecting: false, startedAt: previous.startedAt ?? at, lastAt: at };
  switch (event.type) {
    case "step_started":
      return { ...run, steps: [...run.steps, { agent: event.agent_name, taskId: event.task_id, state: "active" }] };
    case "step_completed": {
      const done: Step = { agent: event.agent_name, taskId: event.task_id, state: "done", durationMs: event.duration_ms };
      return { ...run, modelCalls: event.model_calls, tokens: event.token_usage ?? run.tokens,
        steps: [...run.steps.slice(0, -1), done] };
    }
    case "plan":
      return { ...run, tasks: event.plan.tasks };
    case "evidence":
      return { ...run, evidence: [...run.evidence, ...event.evidence] };
    case "review":
      return { ...run, reviews: [...run.reviews, event.review] };
    case "approval_requested":
    case "approval_decided":
      return { ...run, approval: event.approval };
    case "run_completed":
      return { ...run, phase: "completed", result: event.result, tokens: event.result.token_usage ?? run.tokens };
    case "run_failed":
      return stop({ ...run, tokens: event.token_usage ?? run.tokens, partial: event.partial }, "failed", event.error);
    case "run_cancelled":
      return stop(run, "cancelled");
    default:
      return run;
  }
}

const ADVICE: Record<string, string> = {
  backend_unreachable: "Start the backend on port 8000. Check that this page's address is in ORCHIRAA_CORS_ORIGINS.",
  connection_lost: "The run continues if the backend is still on. Reload this page to rejoin it.",
  authentication_required: "Sign in again.",
  run_limit_reached: "One local model answers one question at a time, and each takes a few minutes. Try again shortly.",
  run_quota_reached: "Each account has a few questions an hour on this shared demo. The message above says when you can ask again.",
  approval_rejected: "An operator rejected the tool calls. Change the objective or the template, then run it again.",
  approval_expired: "Nobody decided in time. Run it again and approve the calls under Approvals.",
  template_not_found: "The template was deleted. Choose another one.",
  rate_limited: "Wait a few seconds, then try again.",
  too_many_attempts: "Wait 15 minutes, then sign in again.",
  run_interrupted: "Run it again to start over.",
  run_not_found: "Older runs are removed when the list is full. Choose another run under History.",
  provider_unavailable: "Start Ollama, then run it again.",
  provider_timeout: "The model took too long to answer. Run it again, or ask for fewer tasks.",
  model_missing: "Install the configured model with ollama pull.",
  workflow_revision_exhausted: "The reviewer did not accept the answer. Reword the objective or run it again.",
  research_output_invalid: "The model wrote output that failed the checks. Running it again often helps.",
  invalid_evidence_reference: "The model cited evidence that does not exist. Run it again.",
  workflow_budget_exceeded: "Ask for fewer tasks.",
  research_timeout: "The run passed its total time limit. Ask for fewer tasks.",
  tool_unavailable: "The model chose a tool that is not configured.",
  no_tools_available: "Turn on at least one tool under Tool registry, then run it again.",
};

export const advice = (code: string) => ADVICE[code] ?? "Run it again. If it keeps failing, check the backend log.";

/** Measured tokens as text, or nothing before the first count. Missing provider counts are said, not guessed. */
export function tokens(usage?: TokenUsage | null): string | null {
  if (!usage) return null;
  if (usage.reported_calls === 0) return usage.unreported_calls ? "tokens not reported" : null;
  const text = `${usage.total_tokens.toLocaleString("en-US")} tokens`;
  return usage.unreported_calls ? `${text}, ${usage.unreported_calls} calls not reported` : text;
}

export function seconds(ms: number) {
  const total = Math.round(ms / 1000);
  if (ms > 0 && total === 0) return "under 1s";
  return total < 60 ? `${total}s` : `${Math.floor(total / 60)}m ${total % 60}s`;
}

/** What the run is doing now, in a few words. */
export function runStatus(run: Run): string {
  if (run.reconnecting) return "Reconnecting";
  if (run.phase === "running") {
    if (run.approval?.status === "pending") return "Waiting for approval";
    const current = run.steps.at(-1);
    return current ? agentLabel(current.agent) + (current.taskId ? `, task ${current.taskId}` : "") : "Starting";
  }
  return { idle: "No run yet", completed: "Finished", failed: "Stopped with an error", cancelled: "Cancelled",
    lost: "Connection lost" }[run.phase];
}

export const TOOL_NAMES: Record<string, string> = {
  calculator: "Calculator", datetime: "Date and time", wikipedia_search: "Wikipedia", web_search: "Web search",
  document_search: "Your documents", run_memory_search: "Earlier runs",
};

export const toolLabel = (name: string) => TOOL_NAMES[name] ?? name;

export const when = (iso: string) => new Date(iso).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
