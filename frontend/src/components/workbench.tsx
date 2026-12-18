"use client";

import { useCallback, useEffect, useReducer, useRef, useState, type FormEvent, type ReactNode } from "react";
import { cancelRun, followRun, getBackend, getRun, listRuns, RunError, signIn, signOut, signOutEverywhere, startRun, type SystemStatus, type ToolInfo } from "@/lib/api";
import { agentLabel, initialRun, reducer, seconds, tokens } from "@/lib/run";
import { can, type ApiError, type Me, type SavedRun } from "@/lib/types";
import { Audit, Password, Users } from "./admin";
import { Documents } from "./documents";
import { Flow } from "./flow";
import { EvidenceList, Failure, Plan, ReportView, SavedRuns, Steps } from "./results";

const EXAMPLES = [
  { label: "Calculation", tasks: 1, text: "Use the calculator to add 148 and 257." },
  { label: "Wikipedia", tasks: 1, text: "Search Wikipedia for the Eiffel Tower. Report one fact stated in the retrieved excerpt." },
  { label: "Two tasks", tasks: 2, text: "Task 1: use the calculator to add 148 and 257. Task 2: search Wikipedia for FastAPI and report one detail from the excerpt." },
];

type Backend = { status: SystemStatus; tools: ToolInfo[]; me: Me } | "checking" | "offline" | "locked";

function backendText(backend: Backend) {
  if (backend === "checking") return "Checking the backend";
  if (backend === "locked") return "Sign in to continue";
  if (backend === "offline") return "Backend offline. Start it on port 8000, then reload.";
  if (backend.status.provider_status !== "available") return "Backend running, but Ollama is not answering";
  if (backend.status.model_status !== "installed") return `Model ${backend.status.model} is not installed`;
  const tools = backend.tools.filter((tool) => tool.available).length;
  return `Ready. ${backend.status.model}, ${tools} of ${backend.tools.length} tools available`;
}

function errorDetail(error: unknown): ApiError {
  return error instanceof RunError ? error.detail
    : { code: "client_error", message: "The page could not read the backend's answer." };
}

const needsSignIn = (error: unknown) => error instanceof RunError && error.detail.code === "authentication_required";

function SignIn() {
  const [byToken, setByToken] = useState(false);
  const [token, setToken] = useState("");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setProblem("");
    try {
      await signIn(byToken ? { token: token.trim() } : { username: username.trim(), password });
      // A fresh load reads the backend and reopens the run in the address.
      window.location.reload();
    } catch (error) {
      const code = error instanceof RunError ? error.detail.code : "";
      setProblem(code === "invalid_token" ? "That token is not correct."
        : code === "invalid_credentials" ? "That username or password is not correct." : errorDetail(error).message);
      setBusy(false);
    }
  }

  const ready = byToken ? !!token.trim() : !!username.trim() && !!password;
  return (
    <form onSubmit={submit} className="flex max-w-[40rem] flex-col gap-3 bg-panel p-5">
      <h2 className="text-lg font-bold">Sign in</h2>
      {byToken ? <>
        <label htmlFor="token">Access token</label>
        <p className="text-soft">Use the ORCHIRAA_API_TOKEN value from the backend&apos;s .env file. It signs in as an admin.</p>
        <input id="token" type="password" autoComplete="current-password" value={token}
          onChange={(event) => setToken(event.target.value)} />
      </> : <>
        <label htmlFor="username">Username</label>
        <input id="username" autoComplete="username" value={username} onChange={(event) => setUsername(event.target.value)} />
        <label htmlFor="password">Password</label>
        <input id="password" type="password" autoComplete="current-password" value={password}
          onChange={(event) => setPassword(event.target.value)} />
      </>}
      {problem && <p role="alert">{problem}</p>}
      <div className="flex flex-wrap items-center gap-3">
        <button type="submit" className="primary" disabled={busy || !ready}>Sign in</button>
        <button type="button" className="quiet" onClick={() => { setByToken(!byToken); setProblem(""); }}>
          {byToken ? "Use a username and password" : "Use the access token"}
        </button>
      </div>
    </form>
  );
}

// The address holds the open run, so a reload returns to it.
const runInAddress = () => new URLSearchParams(window.location.search).get("run");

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
  const [runId, setRunId] = useState<string>();
  const [saved, setSaved] = useState<SavedRun[]>([]);
  const [notice, setNotice] = useState("");
  const [now, setNow] = useState(0);
  const [backend, setBackend] = useState<Backend>("checking");
  const controller = useRef<AbortController | null>(null);
  const running = run.phase === "running";
  const me = typeof backend === "object" ? backend.me : null;
  // The backend refuses these actions anyway. The page only avoids offering them.
  const operate = !me || can(me, "operator");

  /** Shows one run from its first event. Leaving an earlier run does not stop it. */
  const show = useCallback(async (find: () => Promise<SavedRun>) => {
    controller.current?.abort();
    const abort = new AbortController();
    controller.current = abort;
    setRunId(undefined);
    setNotice("");
    dispatch({ type: "start" });
    try {
      const found = await find();
      if (abort.signal.aborted) return;
      setRunId(found.run_id);
      setObjective(found.objective);
      setMaxTasks(found.max_tasks === 1 ? 1 : 2);
      window.history.replaceState(null, "", `?run=${found.run_id}`);
      for await (const item of followRun(found.run_id, abort.signal)) {
        if (abort.signal.aborted) return;
        dispatch(item === "reconnecting" ? { type: "reconnecting" } : { type: "event", event: item });
      }
    } catch (error) {
      if (abort.signal.aborted) return;
      if (needsSignIn(error)) return setBackend("locked");
      const detail = errorDetail(error);
      if (detail.code === "run_not_found") window.history.replaceState(null, "", window.location.pathname);
      dispatch({ type: "fail", error: detail });
    }
  }, []);

  useEffect(() => {
    getBackend().then((found) => {
      setBackend(found);
      const id = runInAddress();
      if (id) void show(() => getRun(id));
    }, (error) => setBackend(needsSignIn(error) ? "locked" : "offline"));
    return () => controller.current?.abort();
  }, [show]);

  useEffect(() => {
    // The header already reports an offline backend.
    listRuns().then(setSaved, () => {});
  }, [runId, run.phase]);

  useEffect(() => {
    if (!running) return;
    const timer = setInterval(() => setNow(Date.now()), 500);
    return () => clearInterval(timer);
  }, [running]);

  function start(event: FormEvent) {
    event.preventDefault();
    void show(() => startRun(objective.trim(), maxTasks));
  }

  async function cancel() {
    if (!runId) return;
    setNotice("");
    try {
      await cancelRun(runId);
    } catch (error) {
      setNotice(`Cancel failed. ${errorDetail(error).message}`);
    }
  }

  const current = run.steps.at(-1);
  const { startedAt = 0, lastAt = 0 } = run;
  const elapsed = startedAt ? Math.max(0, (running ? now : lastAt) - startedAt) : 0;
  const status = run.reconnecting ? "Reconnecting" : {
    idle: "No run yet",
    running: current ? agentLabel(current.agent) + (current.taskId ? `, task ${current.taskId}` : "") : "Starting",
    completed: "Finished",
    failed: "Stopped with an error",
    cancelled: "Cancelled",
    lost: "Connection lost",
  }[run.phase];
  const numbers = new Map(run.evidence.map((item, index) => [item.evidence_id, index + 1]));

  return (
    <main className="mx-auto max-w-[1240px] space-y-4 px-4 py-6 sm:px-6">
      <header className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1">
        <h1 className="text-2xl font-bold">Orchiraa</h1>
        <div className="flex flex-wrap items-center gap-x-4">
          <p className="text-soft" data-testid="backend">{backendText(backend)}</p>
          {typeof backend === "object" && <>
            <p data-testid="account">{backend.me.username ?? "Access token"}, {backend.me.role}</p>
            <button type="button" className="quiet"
              onClick={() => signOut().then(() => window.location.reload(), () => setNotice("Sign out failed."))}>
              Sign out
            </button>
            <button type="button" className="quiet"
              onClick={() => signOutEverywhere().then(() => window.location.reload(),
                () => setNotice("Signing out everywhere failed."))}>
              Sign out everywhere
            </button>
          </>}
        </div>
      </header>

      {backend === "locked" ? <SignIn /> : <>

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
              ? <button key="cancel" type="button" className="primary ml-auto" disabled={!runId || !operate} onClick={cancel}>Cancel</button>
              : <button key="run" type="submit" className="primary ml-auto" disabled={!objective.trim() || !operate}>Run research</button>}
          </div>
          <p className="text-soft">
            {operate ? "Parts of the objective beyond the task limit are left out."
              : "Your account can read runs. Ask an admin for the operator role to start them."}
          </p>
          {notice && <p role="alert">{notice}</p>}
        </form>

        <section className="bg-panel p-5" aria-label="Progress">
          <div className="flex flex-wrap items-end justify-between gap-x-6 gap-y-2">
            <p className="text-3xl font-bold leading-tight" role="status" data-testid="status">{status}</p>
            {run.phase !== "idle" && (
              <p className="text-soft tabular-nums">
                {seconds(run.result?.duration_ms ?? elapsed)}, {run.modelCalls} model calls
                {tokens(run.tokens) && <span data-testid="tokens">, {tokens(run.tokens)}</span>}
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

      <Panel title="Saved runs">
        <SavedRuns runs={saved} current={runId} onOpen={(item) => void show(() => getRun(item.run_id))} />
      </Panel>

      <Panel title="Documents and memory">
        <Documents version={`${runId}-${run.phase}`} editable={operate} />
      </Panel>

      {me?.kind === "user" && <Panel title="Your password"><Password me={me} /></Panel>}
      {me && can(me, "admin") && <>
        <Panel title="Accounts"><Users /></Panel>
        <Panel title="Audit log"><Audit /></Panel>
      </>}
      </>}
    </main>
  );
}
