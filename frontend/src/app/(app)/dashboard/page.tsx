"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState, useSyncExternalStore, type ChangeEvent, type FormEvent,
  type KeyboardEvent } from "react";
import { Answer } from "@/components/chat";
import { Flow } from "@/components/flow";
import { Icon } from "@/components/icons";
import { Failure } from "@/components/results";
import { errorDetail, needsSignIn, useSession } from "@/components/shell";
import { RunTrace } from "@/components/trace";
import { listRuns, listTemplates, startRun, uploadDocument } from "@/lib/api";
import { initialRun, runStatus } from "@/lib/run";
import type { ApiError, SavedRun, Template } from "@/lib/types";
import { useRun } from "@/lib/use-run";

const SUGGESTIONS = [
  ["Calculation", "Use the calculator to add 148 and 257."],
  ["Wikipedia lookup", "Search Wikipedia for the Eiffel Tower. Report one fact stated in the retrieved excerpt."],
  ["Today's date", "What is the current date and time in UTC?"],
];

// The conversation in this tab: each question is its own saved run. Kept for the tab, so a reload returns to it.
type Turn = { runId: string; objective: string };
const CHAT = "orchiraa.chat";
const chatListeners = new Set<() => void>();
let cached: { raw: string | null; turns: Turn[] } = { raw: null, turns: [] };
const EMPTY: Turn[] = [];

function readChat(): Turn[] {
  const raw = sessionStorage.getItem(CHAT);
  if (raw !== cached.raw) {
    let turns: Turn[] = [];
    try {
      const parsed = JSON.parse(raw ?? "[]");
      if (Array.isArray(parsed)) turns = parsed.filter((turn) => typeof turn?.runId === "string" && typeof turn?.objective === "string");
    } catch { /* A damaged entry starts a new chat. */ }
    cached = { raw, turns };
  }
  return cached.turns;
}

function writeChat(turns: Turn[]) {
  sessionStorage.setItem(CHAT, JSON.stringify(turns));
  chatListeners.forEach((listener) => listener());
}

function subscribeChat(listener: () => void) {
  chatListeners.add(listener);
  return () => void chatListeners.delete(listener);
}

export default function Dashboard() {
  const { backend, me, operate, admin, lock } = useSession();
  // Every tool switched off or not set up: a run would have nothing to search with, so the backend refuses it.
  const noTools = typeof backend === "object" && backend.tools.length > 0
    && !backend.tools.some((tool) => tool.available);
  const turns = useSyncExternalStore(subscribeChat, readChat, () => EMPTY);
  const [settled, setSettled] = useState<Set<string>>(new Set());
  const [runs, setRuns] = useState<SavedRun[] | null>(null);
  const [traceOpen, setTraceOpen] = useState(true);
  const [templates, setTemplates] = useState<Template[]>([]);
  const [templateId, setTemplateId] = useState("");
  const [objective, setObjective] = useState("");
  const [error, setError] = useState<ApiError>();
  const [busy, setBusy] = useState(false);
  const picker = useRef<HTMLInputElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const end = useRef<HTMLDivElement>(null);
  const [uploading, setUploading] = useState(false);
  const [attached, setAttached] = useState<string[]>([]);
  const [upload, setUpload] = useState<{ ok: boolean; text: string }>();

  const chatting = turns.length > 0;
  const last = turns.at(-1);
  // One run uses the local model at a time, so the next question waits for the current answer.
  const answering = !!last && !settled.has(last.runId);
  const onSettled = useCallback((runId: string) => {
    setSettled((current) => current.has(runId) ? current : new Set(current).add(runId));
    // The totals at the top count the run that just ended.
    listRuns(100).then(setRuns, () => {});
  }, []);

  // A chosen file goes straight to the document store, where the research agents can search it.
  async function attach(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    setUploading(true);
    setUpload(undefined);
    try {
      const stored = await uploadDocument(file, file.name.slice(0, 200));
      setAttached((titles) => [...titles.filter((title) => title !== stored.title), stored.title]);
      setUpload({ ok: true, text: `${stored.title} was added. Research runs can now search it.` });
    } catch (problem) {
      if (needsSignIn(problem)) return lock();
      setUpload({ ok: false, text: errorDetail(problem).message });
    } finally {
      setUploading(false);
    }
  }

  useEffect(() => {
    listRuns(100).then(setRuns, () => setRuns([]));
    listTemplates().then(setTemplates, () => {});
  }, []);

  // The trace and the map follow the question in this chat, or else the run still working, or else the newest.
  const latest = runs?.find((item) => item.status === "running") ?? runs?.[0];
  const traceId = last?.runId ?? latest?.run_id ?? null;
  const { run: traced, summary: tracedSummary } = useRun(traceId);

  // Follow a new question, and an answer when it finishes, which is when it is longest. The marker sits below
  // the sticky ask box, so the answer's last lines and sources end up above it rather than behind it.
  useEffect(() => {
    if (turns.length) end.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [turns.length, settled.size]);

  async function run(event?: FormEvent) {
    event?.preventDefault();
    const text = objective.trim();
    if (!text || !operate || busy || answering) return;
    setBusy(true);
    setError(undefined);
    try {
      const started = await startRun(text, null, templateId || null);
      writeChat([...turns, { runId: started.run_id, objective: text }]);
      setObjective("");
      listRuns(100).then(setRuns, () => {});
    } catch (problem) {
      if (needsSignIn(problem)) return lock();
      setError(errorDetail(problem));
    } finally {
      setBusy(false);
      input.current?.focus();
    }
  }

  function newChat() {
    writeChat([]);
    setError(undefined);
    setObjective("");
    listRuns(100).then(setRuns, () => {});
    input.current?.focus();
  }

  // Enter sends, Shift+Enter starts a new line.
  function key(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      void run();
    }
  }

  const count = (status: SavedRun["status"]) => runs?.filter((item) => item.status === status).length ?? 0;
  const finished = runs?.filter((item) => item.status !== "running").length ?? 0;
  const name = me?.username ? me.username.split("@")[0] : "";

  const header = (
    <div className="flex flex-wrap items-center justify-between gap-3">
      {chatting ? (
        <div className="flex items-center gap-3">
          <h1 className="text-xl font-semibold tracking-tight">Research chat</h1>
          <button type="button" className="quiet min-h-9! text-sm" onClick={newChat} disabled={answering}
            title={answering ? "Wait for the answer, or stop it" : undefined}>
            <span className="flex items-center gap-2"><Icon name="plus" size={15} /> New chat</span>
          </button>
        </div>
      ) : (
        <div className="min-w-0">
          <h1 className="text-xl font-semibold tracking-tight">Welcome back{name ? `, ${name}` : ""}</h1>
          <p className="text-sm text-soft">Multi-agent research dashboard</p>
        </div>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <dl className="flex items-center divide-x divide-line rounded-xl border border-line bg-panel text-sm" aria-label="Totals">
          {[
            ["Runs", runs?.length ?? "–"],
            ["Done", count("completed")],
            ["Failed", count("failed")],
            ["Success", finished ? `${Math.round((count("completed") / finished) * 100)}%` : "–"],
          ].map(([label, value]) => (
            <div key={label} className="flex items-baseline gap-1.5 px-3 py-1.5">
              <dd className={`font-mono font-semibold tabular-nums ${label === "Failed" && count("failed") ? "text-alarm" : ""}`}>{value}</dd>
              <dt className="text-soft">{label}</dt>
            </div>
          ))}
        </dl>
        <Link href="/analytics" className="pill min-h-9! rounded-xl! text-sm"><Icon name="chart" size={15} /> Analytics</Link>
        {!traceOpen && (
          <button type="button" className="pill min-h-9! rounded-xl! text-sm" onClick={() => setTraceOpen(true)}>
            <Icon name="clock" size={15} /> Run trace
          </button>
        )}
      </div>
    </div>
  );

  const trace = traceOpen && (
    <aside className="card no-print hidden min-w-0 overflow-hidden xl:sticky xl:top-6 xl:block xl:h-[calc(100vh-3rem)]">
      <RunTrace runId={traceId} run={traced} summary={tracedSummary} onClose={() => setTraceOpen(false)} />
    </aside>
  );
  const layout = traceOpen ? "xl:grid xl:grid-cols-[minmax(0,1fr)_360px] xl:items-start xl:gap-6" : "";

  const composer = (
    <form onSubmit={run} className="composer p-4 pb-3 text-left" aria-label="Ask">
      <label htmlFor="quick" className="sr-only">What would you like to research?</label>
      <textarea id="quick" ref={input} rows={chatting ? 1 : 2} maxLength={8000} value={objective} onKeyDown={key}
        placeholder={!operate ? "Your account can read runs. Ask an admin for the operator role to start them."
          : answering ? "The agents are answering. You can type your next question."
          : chatting ? "Ask a follow-up question" : "Ask anything, for example: compare the populations of Tokyo and Delhi"}
        onChange={(event) => setObjective(event.target.value)} disabled={!operate || busy} />
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <label htmlFor="quick-template" className="sr-only">Workflow template</label>
        <select id="quick-template" value={templateId} disabled={!operate || busy}
          onChange={(event) => setTemplateId(event.target.value)}
          className="min-h-9! rounded-full! border-line-strong! bg-panel! py-0! text-sm">
          <option value="">Standard research</option>
          {templates.map((item) => <option key={item.template_id} value={item.template_id}>{item.name}</option>)}
        </select>
        <input ref={picker} type="file" className="hidden" aria-label="Upload a document"
          accept=".txt,.md,.markdown,.pdf,text/plain,text/markdown,application/pdf" onChange={attach} />
        <button type="button" className="pill min-h-9 text-sm" disabled={!operate || uploading}
          onClick={() => picker.current?.click()}>
          <Icon name="attach" size={15} /> {uploading ? "Uploading" : "Documents"}
        </button>
        {attached.map((title) => (
          <span key={title} className="chip max-w-56 text-xs" title={title}>
            <Icon name="check" size={13} /> <span className="truncate">{title}</span>
          </span>
        ))}
        <button type="submit" aria-label="Run workflow" disabled={!operate || busy || answering || !objective.trim()}
          className="primary ml-auto grid h-11 w-11 place-items-center rounded-full! p-0!">
          <Icon name="send" size={18} strokeWidth={2.4} />
        </button>
      </div>
      {upload && <p role={upload.ok ? "status" : "alert"} className="mt-2 px-1 text-sm text-soft">{upload.text}</p>}
      {noTools && (
        <p className="mt-2 px-1 text-sm text-alarm" data-testid="no-tools">
          Every research tool is off, so runs cannot start. <Link href="/tools">Turn one on in the Tool registry</Link>.
        </p>
      )}
    </form>
  );

  if (chatting) {
    return (
      <div className={layout}>
      <div className="flex min-w-0 flex-col gap-6">
      {header}
      <div className="mx-auto flex w-full max-w-[780px] flex-col gap-8">
        <ol className="flex flex-col gap-8" aria-label="Conversation">
          {turns.map((turn) => (
            <li key={turn.runId} className="flex flex-col gap-5">
              <p className="bubble ml-auto max-w-[85%] whitespace-pre-wrap break-words" data-testid="question">{turn.objective}</p>
              <Answer runId={turn.runId} onSettled={onSettled} />
            </li>
          ))}
        </ol>
        {error && <Failure run={{ ...initialRun, phase: "failed", error }} />}
        <div className="sticky bottom-0 -mx-2 bg-gradient-to-t from-ground from-70% to-transparent px-2 pt-6 pb-4">
          {composer}
          <p className="mt-2 text-center text-xs text-soft">
            Each question is a new research run. The agents do not see earlier answers.
          </p>
        </div>
        <div ref={end} className="-mt-8" />
      </div>
      </div>
      {trace}
      </div>
    );
  }

  const live = traced.phase === "running";
  return (
    <div className={layout}>
    <div className="flex min-w-0 flex-col gap-6">
      {header}
      <section className="mx-auto flex w-full max-w-[640px] flex-col gap-4 pt-6 text-center sm:pt-10" aria-label="New question">
        {composer}
        <p className="-mt-2 text-xs text-soft" data-testid="pace">
          One local model answers one question at a time, so most answers take 3 to 8 minutes.
          {!admin && " Only you and the admins can see your questions and documents."}
        </p>

        <div className="flex flex-wrap justify-center gap-2">
          {SUGGESTIONS.map(([label, text]) => (
            <button key={label} type="button" className="pill" disabled={!operate || busy} onClick={() => setObjective(text)}>
              {label}
            </button>
          ))}
          <Link href="/builder" className="pill">Custom workflow</Link>
        </div>
      </section>
      {error && <Failure run={{ ...initialRun, phase: "failed", error }} />}

      <section className="card hidden p-4 sm:block" aria-label="Live agent topology">
        <Flow steps={traced.steps} finished={traced.phase === "completed"} className="h-[340px]"
          title={(
            <div>
              <h2 className="text-base font-semibold">Live Agent Topology</h2>
              <p className="flex items-center gap-1.5 text-xs text-soft">
                <span className="dot h-2! w-2!" aria-hidden="true" data-status={live ? "running" : traced.phase === "failed" ? "failed"
                  : traced.phase === "completed" ? "completed" : "cancelled"} />
                {!traceId ? "No runs yet" : live ? "Live execution" : `Last run: ${runStatus(traced).toLowerCase()}`}
              </p>
            </div>
          )}
          toolbar={(
            <Link href="/history" className="pill min-h-9! rounded-xl! text-sm">View Run History <Icon name="arrow" size={15} /></Link>
          )} />
      </section>
    </div>
    {trace}
    </div>
  );
}
