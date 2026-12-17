"use client";

import { useEffect, useReducer, useRef, useState, type FormEvent, type ReactNode } from "react";
import { getBackend, RunError, streamResearch, type SystemStatus, type ToolInfo } from "@/lib/api";
import { agentLabel, initialRun, reducer, seconds } from "@/lib/run";
import { Flow } from "./flow";
import { EvidenceList, Failure, Plan, ReportView, Steps } from "./results";

const EXAMPLES = [
  { label: "Calculation", tasks: 1, text: "Use the calculator to add 148 and 257." },
  { label: "Wikipedia", tasks: 1, text: "Search Wikipedia for the Eiffel Tower. Report one fact stated in the retrieved excerpt." },
  { label: "Two tasks", tasks: 2, text: "Task 1: use the calculator to add 148 and 257. Task 2: search Wikipedia for FastAPI and report one detail from the excerpt." },
];

type Backend = { status: SystemStatus; tools: ToolInfo[] } | "checking" | "offline";

function backendText(backend: Backend) {
  if (backend === "checking") return "Checking the backend";
  if (backend === "offline") return "Backend offline. Start it on port 8000, then reload.";
  if (backend.status.provider_status !== "available") return "Backend running, but Ollama is not answering";
  if (backend.status.model_status !== "installed") return `Model ${backend.status.model} is not installed`;
  const tools = backend.tools.filter((tool) => tool.available).length;
  return `Ready. ${backend.status.model}, ${tools} of ${backend.tools.length} tools available`;
}

function Panel({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="bg-panel p-5">
      <h2 className="mb-3 text-lg font-bold">{title}</h2>
      {children}
    </section>
  );
}

export function Workbench() {
  const [objective, setObjective] = useState(EXAMPLES[0].text);
  const [maxTasks, setMaxTasks] = useState(1);
  const [run, dispatch] = useReducer(reducer, initialRun);
  const [elapsed, setElapsed] = useState(0);
  const [backend, setBackend] = useState<Backend>("checking");
  const controller = useRef<AbortController | null>(null);
  const running = run.phase === "running";

  useEffect(() => {
    getBackend().then(setBackend, () => setBackend("offline"));
    return () => controller.current?.abort();
  }, []);

  useEffect(() => {
    if (!running) return;
    const started = Date.now();
    const timer = setInterval(() => setElapsed(Date.now() - started), 500);
    return () => clearInterval(timer);
  }, [running]);

  async function start(event: FormEvent) {
    event.preventDefault();
    const abort = new AbortController();
    controller.current = abort;
    setElapsed(0);
    dispatch({ type: "start" });
    try {
      for await (const item of streamResearch(objective.trim(), maxTasks, abort.signal)) {
        dispatch({ type: "event", event: item });
      }
    } catch (error) {
      if (abort.signal.aborted) dispatch({ type: "cancel" });
      else if (error instanceof RunError) dispatch({ type: "fail", error: error.detail });
      else dispatch({ type: "fail", error: { code: "client_error", message: "The page could not read the backend's answer." } });
    }
  }

  const current = run.steps.at(-1);
  const status = {
    idle: "No run yet",
    running: current ? agentLabel(current.agent) + (current.taskId ? `, task ${current.taskId}` : "") : "Starting",
    completed: "Finished",
    failed: "Stopped with an error",
    cancelled: "Cancelled",
  }[run.phase];
  const numbers = new Map(run.evidence.map((item, index) => [item.evidence_id, index + 1]));

  return (
    <main className="mx-auto max-w-[1240px] space-y-4 px-4 py-6 sm:px-6">
      <header className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1">
        <h1 className="text-2xl font-bold">Orchiraa</h1>
        <p className="text-soft" data-testid="backend">{backendText(backend)}</p>
      </header>

      <div className="grid gap-4 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
        <form onSubmit={start} className="flex flex-col gap-4 bg-panel p-5">
          <label htmlFor="objective" className="text-lg font-bold">Research objective</label>
          <textarea id="objective" rows={5} maxLength={8000} required value={objective} disabled={running}
            onChange={(event) => setObjective(event.target.value)} />
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-soft">Examples</span>
            {EXAMPLES.map((example) => (
              <button key={example.label} type="button" className="quiet" disabled={running}
                onClick={() => { setObjective(example.text); setMaxTasks(example.tasks); }}>
                {example.label}
              </button>
            ))}
          </div>
          <div className="mt-auto flex flex-wrap items-center gap-3">
            <label htmlFor="tasks">Task limit</label>
            <select id="tasks" value={maxTasks} disabled={running} onChange={(event) => setMaxTasks(Number(event.target.value))}>
              <option value={1}>1</option>
              <option value={2}>2</option>
            </select>
            {/* Separate keys stop a double click on Run from landing on a reused Cancel button. */}
            {running
              ? <button key="cancel" type="button" className="primary ml-auto" onClick={() => controller.current?.abort()}>Cancel</button>
              : <button key="run" type="submit" className="primary ml-auto" disabled={!objective.trim()}>Run research</button>}
          </div>
          <p className="text-soft">Parts of the objective beyond the task limit are left out.</p>
        </form>

        <section className="bg-panel p-5" aria-label="Progress">
          <div className="flex flex-wrap items-end justify-between gap-x-6 gap-y-2">
            <p className="text-3xl font-bold leading-tight" role="status" data-testid="status">{status}</p>
            {run.phase !== "idle" && (
              <p className="text-soft tabular-nums">
                {seconds(run.result?.duration_ms ?? elapsed)}, {run.modelCalls} model calls
              </p>
            )}
          </div>
          {run.phase === "idle" && <p className="mt-1 text-soft">One task usually takes about two minutes on a local model.</p>}
          <Flow steps={run.steps} />
        </section>
      </div>

      <Failure run={run} />

      {run.steps.length > 0 && (
        <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
          <div className="space-y-4">
            {run.result && (
              <section className="bg-panel p-5 sm:p-8" aria-label="Report">
                <ReportView report={run.result.final_report} numbers={numbers} />
              </section>
            )}
            {run.evidence.length > 0 && <Panel title="Evidence"><EvidenceList evidence={run.evidence} numbers={numbers} /></Panel>}
            {run.tasks.length > 0 && <Panel title="Plan"><Plan tasks={run.tasks} reviews={run.reviews} /></Panel>}
          </div>
          <Panel title="Steps"><Steps steps={run.steps} /></Panel>
        </div>
      )}
    </main>
  );
}
