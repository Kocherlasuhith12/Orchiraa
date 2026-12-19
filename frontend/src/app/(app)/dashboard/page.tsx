"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState, useSyncExternalStore, type ChangeEvent, type FormEvent,
  type KeyboardEvent } from "react";
import { Answer } from "@/components/chat";
import { Icon } from "@/components/icons";
import { Failure } from "@/components/results";
import { RunList } from "@/components/runs";
import { errorDetail, needsSignIn, Panel, Stat, useSession } from "@/components/shell";
import { listAgents, listRuns, listTemplates, startRun, uploadDocument } from "@/lib/api";
import { initialRun } from "@/lib/run";
import type { AgentProfile, ApiError, SavedRun, Template } from "@/lib/types";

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
  const { backend, me, operate, admin, pending, lock } = useSession();
  // Every tool switched off or not set up: a run would have nothing to search with, so the backend refuses it.
  const noTools = typeof backend === "object" && backend.tools.length > 0
    && !backend.tools.some((tool) => tool.available);
  const turns = useSyncExternalStore(subscribeChat, readChat, () => EMPTY);
  const [settled, setSettled] = useState<Set<string>>(new Set());
  const [runs, setRuns] = useState<SavedRun[] | null>(null);
  const [agents, setAgents] = useState<AgentProfile[] | null>(null);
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
    listAgents().then(setAgents, () => setAgents([]));
    listTemplates().then(setTemplates, () => {});
  }, []);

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
  const stopped = count("cancelled") + count("interrupted");
  const running = runs?.filter((item) => item.status === "running") ?? [];
  const name = me?.username ? me.username.split("@")[0] : "";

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
      <div className="mx-auto flex max-w-[780px] flex-col gap-8">
        <div className="flex items-center justify-between gap-3">
          <h1 className="text-lg font-semibold">Research chat</h1>
          <button type="button" className="quiet min-h-9! text-sm" onClick={newChat} disabled={answering}
            title={answering ? "Wait for the answer, or stop it" : undefined}>
            <span className="flex items-center gap-2"><Icon name="plus" size={15} /> New chat</span>
          </button>
        </div>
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
    );
  }

  return (
    <>
      <section className="mx-auto flex max-w-[780px] flex-col gap-5 pt-6 text-center sm:pt-12">
        <div>
          <h1 className="text-3xl font-semibold tracking-tight sm:text-4xl">Welcome back{name ? `, ${name}` : ""}</h1>
          <p className="mt-2 text-soft">What should the agent team research today?</p>
        </div>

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

      <div className="grid grid-cols-2 gap-3 pt-6 lg:grid-cols-4" aria-label="Totals">
        <Stat label="Total runs" value={runs?.length ?? "–"} icon="history" note="Saved on this server" />
        <Stat label="Completed" value={count("completed")} icon="check" note="With a verified report" />
        <Stat label="Failed" value={count("failed")} icon="alert" tone={count("failed") ? "alarm" : undefined}
          note={stopped ? `Plus ${stopped} cancelled or interrupted` : "None cancelled or interrupted"} />
        <Stat label="Success rate" value={finished ? `${Math.round((count("completed") / finished) * 100)}%` : "–"}
          icon="chart" note="Of finished runs" />
      </div>

      <div className="grid gap-3 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <Panel title="Recent runs" className="min-w-0" actions={<Link href="/history" className="text-sm">View all</Link>}>
          {runs ? <RunList runs={runs.slice(0, 6)} label="Recent runs" /> : (
            <div className="space-y-3" aria-label="Reading runs">
              {[0, 1, 2, 3].map((index) => <div key={index} className="skeleton h-11" />)}
            </div>
          )}
        </Panel>
        <div className="flex min-w-0 flex-col gap-3">
          <Panel title="Agent team" actions={<Link href="/agents" className="text-sm">Studio</Link>}>
            {agents ? (
              <ul className="space-y-3" aria-label="Agent team">
                {agents.map((agent) => (
                  <li key={agent.name} className="flex items-center gap-3">
                    <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg border border-line bg-raised text-sm font-semibold" aria-hidden="true">
                      {agent.title[0]}
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="block text-sm font-medium">{agent.title}</span>
                      <span className="block truncate text-xs text-soft">{agent.description}</span>
                    </span>
                    {agent.guidance && <span className="chip text-xs">Guided</span>}
                  </li>
                ))}
              </ul>
            ) : <div className="skeleton h-40" />}
          </Panel>
          <Panel title="Needs attention">
            {pending > 0 ? (
              <Link href="/approvals" className="flex items-center gap-2 font-medium">
                <Icon name="shield" size={18} /> {pending} {pending === 1 ? "request waits" : "requests wait"} for approval
              </Link>
            ) : <p className="text-sm text-soft">No tool calls wait for approval.</p>}
            {running.map((item) => (
              <Link key={item.run_id} href={`/monitor?run=${item.run_id}`} className="mt-3 flex items-center gap-2 text-sm">
                <span className="dot" data-status="running" aria-hidden="true" /> Watch “{item.objective}”
              </Link>
            ))}
          </Panel>
        </div>
      </div>
    </>
  );
}
