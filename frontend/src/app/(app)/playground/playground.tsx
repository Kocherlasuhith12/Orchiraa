"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { Icon } from "@/components/icons";
import { Failure } from "@/components/results";
import { errorDetail, needsSignIn, PageHeader, Panel, useSession } from "@/components/shell";
import { listTemplates, startRun } from "@/lib/api";
import { initialRun, toolLabel } from "@/lib/run";
import type { ApiError, Template } from "@/lib/types";

const EXAMPLES = [
  { label: "Calculation", tasks: 1, text: "Use the calculator to add 148 and 257." },
  { label: "Wikipedia", tasks: 1, text: "Search Wikipedia for the Eiffel Tower. Report one fact stated in the retrieved excerpt." },
  { label: "Two tasks", tasks: 2, text: "Task 1: use the calculator to add 148 and 257. Task 2: search Wikipedia for FastAPI and report one detail from the excerpt." },
];

const POLICY = { none: "No approval", network: "Approve internet calls", always: "Approve every tool call" };

export function Playground() {
  const router = useRouter();
  const preset = useSearchParams().get("template");
  const { operate, lock, backend } = useSession();
  const [objective, setObjective] = useState(EXAMPLES[0].text);
  const [maxTasks, setMaxTasks] = useState<number | null>(1);
  const [templates, setTemplates] = useState<Template[]>([]);
  const [templateId, setTemplateId] = useState(preset ?? "");
  const [error, setError] = useState<ApiError>();
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    listTemplates().then((items) => {
      setTemplates(items);
      const chosen = items.find((item) => item.template_id === preset);
      if (chosen) {
        if (chosen.objective) setObjective(chosen.objective);
        setMaxTasks(chosen.max_tasks);
      }
    }, () => {});
  }, [preset]);

  const template = templates.find((item) => item.template_id === templateId);

  async function start(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(undefined);
    try {
      const run = await startRun(objective.trim(), maxTasks, templateId || null);
      router.push(`/monitor?run=${run.run_id}`);
    } catch (problem) {
      if (needsSignIn(problem)) return lock();
      setError(errorDetail(problem));
      setBusy(false);
    }
  }

  const tools = typeof backend === "object" ? backend.tools : [];
  return (
    <>
      <PageHeader title="AI playground" description="Turn an objective into a multi-agent research run." />
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <div className="flex flex-col gap-4">
          <form onSubmit={start} className="composer flex flex-col gap-3 p-4">
            <label htmlFor="objective" className="px-1.5 text-sm font-medium text-soft">Research objective</label>
            <textarea id="objective" rows={6} maxLength={8000} required value={objective} disabled={busy}
              onChange={(event) => setObjective(event.target.value)} />
            <div className="flex flex-wrap items-end gap-3 border-t border-line pt-3">
              <div className="flex flex-col gap-1">
                <label htmlFor="template" className="px-1 text-xs text-soft">Workflow template</label>
                <select id="template" value={templateId} disabled={busy} onChange={(event) => setTemplateId(event.target.value)}
                  className="min-h-10! rounded-full! py-0! text-sm">
                  <option value="">Standard research</option>
                  {templates.map((item) => <option key={item.template_id} value={item.template_id}>{item.name}</option>)}
                </select>
              </div>
              <div className="flex flex-col gap-1">
                <label htmlFor="tasks" className="px-1 text-xs text-soft">Task limit</label>
                <select id="tasks" value={maxTasks ?? ""} disabled={busy} className="min-h-10! rounded-full! py-0! text-sm"
                  onChange={(event) => setMaxTasks(event.target.value ? Number(event.target.value) : null)}>
                  <option value="">{template?.max_tasks ? `Template, ${template.max_tasks}` : "Backend default"}</option>
                  {[1, 2, 3, 4].map((value) => <option key={value} value={value}>{value}</option>)}
                </select>
              </div>
              <button type="submit" className="primary ml-auto rounded-full!" disabled={!objective.trim() || !operate || busy}>
                <span className="flex items-center gap-2"><Icon name="play" /> Run research</span>
              </button>
            </div>
          </form>
          <p className="px-2 text-sm text-soft">
            {operate ? "Parts of the objective beyond the task limit are left out."
              : "Your account can read runs. Ask an admin for the operator role to start them."}
          </p>
          <div className="flex flex-wrap items-center gap-2 px-1">
            <span className="text-sm text-soft">Examples</span>
            {EXAMPLES.map((example) => (
              <button key={example.label} type="button" className="pill" disabled={busy}
                onClick={() => { setObjective(example.text); setMaxTasks(example.tasks); }}>
                {example.label}
              </button>
            ))}
          </div>
        </div>

        <div className="space-y-6">
          {error && <Failure run={{ ...initialRun, phase: "failed", error }} />}
          <Panel title={template ? template.name : "Standard research"}>
            {template ? (
              <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2">
                {template.description && <><dt className="text-soft">About</dt><dd>{template.description}</dd></>}
                <dt className="text-soft">Tools</dt>
                <dd>{template.tools ? template.tools.map(toolLabel).join(", ") || "None" : "Every available tool"}</dd>
                <dt className="text-soft">Revisions</dt><dd>Up to {template.max_revisions} per task</dd>
                <dt className="text-soft">Approval</dt><dd>{POLICY[template.approval]}</dd>
              </dl>
            ) : (
              <p className="text-soft">
                Uses every available tool: {tools.filter((tool) => tool.available).map((tool) => toolLabel(tool.name)).join(", ")
                  || "none reported yet"}. <Link href="/builder">Build a template</Link> to choose tools or require approval.
              </p>
            )}
          </Panel>
          <Panel title="What happens next">
            <ol className="space-y-3 text-soft">
              {["The planner splits the objective into tasks.", "Research agents call read-only tools and collect evidence.",
                "The analyst and verifier check every finding.",
                "The report agent writes a cited report. One task takes about two minutes on a local model."].map((text, index) => (
                <li key={text} className="flex gap-3">
                  <span className="grid h-6 w-6 shrink-0 place-items-center rounded-full border border-line-strong font-mono text-xs text-ink">{index + 1}</span>
                  <span>{text}</span>
                </li>
              ))}
            </ol>
          </Panel>
        </div>
      </div>
    </>
  );
}
