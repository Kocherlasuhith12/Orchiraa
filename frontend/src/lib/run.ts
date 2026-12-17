import type { ApiError, Evidence, Review, RunResult, StreamEvent, Task } from "./types";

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
  phase: "idle" | "running" | "completed" | "failed" | "cancelled";
  steps: Step[];
  tasks: Task[];
  evidence: Evidence[];
  reviews: Review[];
  modelCalls: number;
  result?: RunResult;
  error?: ApiError;
};

export type Action =
  | { type: "start" }
  | { type: "cancel" }
  | { type: "fail"; error: ApiError }
  | { type: "event"; event: StreamEvent };

export const initialRun: Run = {
  phase: "idle", steps: [], tasks: [], evidence: [], reviews: [], modelCalls: 0,
};

function stop(run: Run, phase: "failed" | "cancelled", error?: ApiError): Run {
  const steps = run.steps.map((step) => (step.state === "active" ? { ...step, state: "failed" as const } : step));
  return { ...run, phase, error, steps };
}

export function reducer(run: Run, action: Action): Run {
  if (action.type === "start") return { ...initialRun, phase: "running" };
  if (action.type === "cancel") return stop(run, "cancelled");
  if (action.type === "fail") return stop(run, "failed", action.error);

  const event = action.event;
  switch (event.type) {
    case "step_started":
      return { ...run, steps: [...run.steps, { agent: event.agent_name, taskId: event.task_id, state: "active" }] };
    case "step_completed": {
      const done: Step = { agent: event.agent_name, taskId: event.task_id, state: "done", durationMs: event.duration_ms };
      return { ...run, modelCalls: event.model_calls, steps: [...run.steps.slice(0, -1), done] };
    }
    case "plan":
      return { ...run, tasks: event.plan.tasks };
    case "evidence":
      return { ...run, evidence: [...run.evidence, ...event.evidence] };
    case "review":
      return { ...run, reviews: [...run.reviews, event.review] };
    case "run_completed":
      return { ...run, phase: "completed", result: event.result };
    case "run_failed":
      return stop(run, "failed", event.error);
    default:
      return run;
  }
}

const ADVICE: Record<string, string> = {
  backend_unreachable: "Start the backend on port 8000. Check that this page's address is in ORCHIRAA_CORS_ORIGINS.",
  connection_lost: "The backend stops a run when its connection closes. Run it again to start over.",
  provider_unavailable: "Start Ollama, then run it again.",
  provider_timeout: "The model took too long to answer. Run it again, or ask for fewer tasks.",
  model_missing: "Install the configured model with ollama pull.",
  workflow_revision_exhausted: "The reviewer did not accept the answer. Reword the objective or run it again.",
  research_output_invalid: "The model wrote output that failed the checks. Running it again often helps.",
  invalid_evidence_reference: "The model cited evidence that does not exist. Run it again.",
  workflow_budget_exceeded: "Ask for fewer tasks.",
  research_timeout: "The run passed its total time limit. Ask for fewer tasks.",
  tool_unavailable: "The model chose a tool that is not configured.",
};

export const advice = (code: string) => ADVICE[code] ?? "Run it again. If it keeps failing, check the backend log.";

export function seconds(ms: number) {
  const total = Math.round(ms / 1000);
  if (ms > 0 && total === 0) return "under 1s";
  return total < 60 ? `${total}s` : `${Math.floor(total / 60)}m ${total % 60}s`;
}
