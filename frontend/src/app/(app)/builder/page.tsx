"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Icon, type IconName } from "@/components/icons";
import { errorDetail, PageHeader, Panel, useSession } from "@/components/shell";
import { deleteTemplate, listTemplates, saveTemplate } from "@/lib/api";
import { toolLabel } from "@/lib/run";
import type { ApprovalPolicy, Template, TemplateBody } from "@/lib/types";

const BLANK: TemplateBody = {
  name: "", description: "", objective: "", max_tasks: null, tools: null, max_revisions: 1, approval: "none",
};

const POLICIES: [ApprovalPolicy, string, string][] = [
  ["none", "No approval", "Tools run as soon as the research agent picks them."],
  ["network", "Internet calls", "Pause before any call that leaves this machine, such as Wikipedia or web search."],
  ["always", "Every call", "Pause before every tool call, including local ones."],
];

type NodeId = "start" | "planner" | "supervisor" | "research" | "approval" | "analyst" | "verification" | "report";

function summary(id: NodeId, body: TemplateBody): string {
  switch (id) {
    case "start": return body.objective ? "Has a default objective" : "Objective given at run time";
    case "planner": return body.max_tasks ? `Up to ${body.max_tasks} tasks` : "Backend task limit";
    case "research": return body.tools ? `${body.tools.length} ${body.tools.length === 1 ? "tool" : "tools"}` : "Every available tool";
    case "approval": return POLICIES.find(([value]) => value === body.approval)![1];
    case "verification": return `Up to ${body.max_revisions} ${body.max_revisions === 1 ? "revision" : "revisions"}`;
    default: return "Fixed step";
  }
}

const NODES: [NodeId, string, IconName][] = [
  ["start", "Start", "play"], ["planner", "Planner", "report"], ["supervisor", "Supervisor", "agents"],
  ["research", "Research", "search"], ["approval", "Approval gate", "shield"], ["analyst", "Analyst", "chart"],
  ["verification", "Verification", "check"], ["report", "Report", "evidence"],
];

export default function WorkflowBuilder() {
  const { admin, backend } = useSession();
  const tools = typeof backend === "object" ? backend.tools : [];
  const [templates, setTemplates] = useState<Template[]>([]);
  const [editing, setEditing] = useState<string | null>(null);
  const [body, setBody] = useState<TemplateBody>(BLANK);
  const [node, setNode] = useState<NodeId>("research");
  const [result, setResult] = useState("");

  const refresh = () => listTemplates().then(setTemplates, (error) => setResult(errorDetail(error).message));
  useEffect(() => void refresh(), []);

  const change = (part: Partial<TemplateBody>) => setBody({ ...body, ...part });
  function open(template: Template | null) {
    setEditing(template?.template_id ?? null);
    setBody(template ? { name: template.name, description: template.description, objective: template.objective,
      max_tasks: template.max_tasks, tools: template.tools, max_revisions: template.max_revisions, approval: template.approval } : BLANK);
    setResult("");
  }

  async function save() {
    setResult("");
    try {
      const saved = await saveTemplate({ ...body, name: body.name.trim() }, editing ?? undefined);
      setEditing(saved.template_id);
      await refresh();
      setResult(`Saved “${saved.name}”.`);
    } catch (error) {
      setResult(errorDetail(error).message);
    }
  }

  async function remove() {
    if (!editing || !window.confirm(`Delete the template “${body.name}”?`)) return;
    try {
      await deleteTemplate(editing);
      open(null);
      await refresh();
    } catch (error) {
      setResult(errorDetail(error).message);
    }
  }

  function toggleTool(name: string, on: boolean) {
    const current = body.tools ?? tools.filter((tool) => tool.available).map((tool) => tool.name);
    change({ tools: on ? [...current, name] : current.filter((item) => item !== name) });
  }

  const label = NODES.find(([id]) => id === node)![1];
  return (
    <>
      <PageHeader title="Workflow builder" description="Shape the research pipeline: which tools it may use, how often findings are revised, and when a person must approve.">
        <button type="button" className="quiet" onClick={() => open(null)}>New template</button>
      </PageHeader>
      <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_minmax(0,3fr)]">
        <Panel title="Templates">
          {templates.length === 0 ? <p className="text-soft">No templates yet.</p> : (
            <ul className="space-y-2" aria-label="Templates">
              {templates.map((item) => (
                <li key={item.template_id}>
                  <button type="button" className="node" aria-pressed={item.template_id === editing} onClick={() => open(item)}>
                    <span className="font-semibold">{item.name}</span>
                    <span className="text-sm text-soft">{item.description || summary("research", item)}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </Panel>

        <div className="space-y-6">
          <Panel title={editing ? "Edit template" : "New template"}>
            <div className="grid gap-4 md:grid-cols-2">
              <div className="flex flex-col gap-1">
                <label htmlFor="template-name">Name</label>
                <input id="template-name" maxLength={80} value={body.name} onChange={(event) => change({ name: event.target.value })} />
              </div>
              <div className="flex flex-col gap-1">
                <label htmlFor="template-description">Description</label>
                <input id="template-description" maxLength={400} value={body.description}
                  onChange={(event) => change({ description: event.target.value })} />
              </div>
            </div>
          </Panel>

          <Panel title="Pipeline">
            <ol className="grid grid-cols-2 gap-3 sm:grid-cols-4" aria-label="Pipeline steps">
              {NODES.map(([id, name, icon], index) => (
                <li key={id} className="relative">
                  <button type="button" className="node" aria-pressed={node === id} onClick={() => setNode(id)}
                    data-off={id === "approval" && body.approval === "none"}>
                    <span className="flex items-center gap-2 font-semibold"><Icon name={icon} size={18} className="text-accent" />{name}</span>
                    <span className="text-sm text-soft">{summary(id, body)}</span>
                  </button>
                  {index < NODES.length - 1 && (
                    <span className="absolute top-1/2 -right-3 hidden -translate-y-1/2 text-soft sm:block" aria-hidden="true">›</span>
                  )}
                </li>
              ))}
            </ol>
            <p className="mt-3 text-sm text-soft">
              Verification sends a finding back to the analyst until it is accepted or the revisions run out, then the supervisor picks
              the next task. The order of the steps is fixed; their settings are yours.
            </p>
          </Panel>

          <Panel title={`${label} settings`}>
            <div className="space-y-3">
              {node === "start" && <>
                <label htmlFor="template-objective">Default objective</label>
                <textarea id="template-objective" rows={4} maxLength={8000} value={body.objective}
                  onChange={(event) => change({ objective: event.target.value })} />
                <p className="text-sm text-soft">The playground fills this in when someone picks the template.</p>
              </>}
              {node === "planner" && <>
                <label htmlFor="template-tasks">Task limit</label>
                <select id="template-tasks" value={body.max_tasks ?? ""}
                  onChange={(event) => change({ max_tasks: event.target.value ? Number(event.target.value) : null })}>
                  <option value="">Backend default</option>
                  {[1, 2, 3, 4].map((value) => <option key={value} value={value}>{value}</option>)}
                </select>
                <p className="text-sm text-soft">The backend refuses a limit above its own ORCHIRAA_RESEARCH_MAX_TASKS.</p>
              </>}
              {node === "research" && (
                <fieldset className="space-y-2">
                  <legend className="mb-2 font-semibold">Tools this workflow may use</legend>
                  <label className="flex items-center gap-2">
                    <input type="checkbox" checked={body.tools === null} onChange={(event) => change({ tools: event.target.checked ? null
                      : tools.filter((tool) => tool.available).map((tool) => tool.name) })} />
                    Every available tool, including ones added later
                  </label>
                  {tools.map((tool) => (
                    <label key={tool.name} className="flex items-center gap-2 pl-6">
                      <input type="checkbox" disabled={body.tools === null}
                        checked={body.tools === null ? tool.available : body.tools.includes(tool.name)}
                        onChange={(event) => toggleTool(tool.name, event.target.checked)} />
                      {toolLabel(tool.name)}
                      {tool.network && <span className="chip" data-tone="accent">Internet</span>}
                      {!tool.available && <span className="chip">Off on this backend</span>}
                    </label>
                  ))}
                </fieldset>
              )}
              {node === "approval" && (
                <fieldset className="space-y-2">
                  <legend className="mb-2 font-semibold">When must a person approve tool calls?</legend>
                  {POLICIES.map(([value, name, text]) => (
                    <label key={value} className="flex items-start gap-2">
                      <input type="radio" name="approval" className="mt-1" checked={body.approval === value}
                        onChange={() => change({ approval: value })} />
                      <span><span className="font-semibold">{name}</span><span className="block text-sm text-soft">{text}</span></span>
                    </label>
                  ))}
                  <p className="text-sm text-soft">A waiting run keeps its model slot, so other runs wait too. Requests expire after the backend&apos;s approval time limit.</p>
                </fieldset>
              )}
              {node === "verification" && <>
                <label htmlFor="template-revisions">Revisions per task</label>
                <select id="template-revisions" value={body.max_revisions}
                  onChange={(event) => change({ max_revisions: Number(event.target.value) })}>
                  {[0, 1, 2].map((value) => <option key={value} value={value}>{value}</option>)}
                </select>
                <p className="text-sm text-soft">The backend&apos;s own limit applies when it is lower.</p>
              </>}
              {["supervisor", "analyst", "report"].includes(node) && (
                <p className="text-soft">This step has no template settings. <Link href="/agents">Give it guidance in the agent studio</Link>.</p>
              )}
            </div>
          </Panel>

          <div className="flex flex-wrap items-center gap-3">
            <button type="button" className="primary" disabled={!admin || !body.name.trim()} onClick={() => void save()}>Save template</button>
            {editing && <>
              <Link href={`/playground?template=${editing}`} className="button-link quiet text-ink">Run with this template</Link>
              <button type="button" className="quiet" disabled={!admin} onClick={() => void remove()}>Delete</button>
            </>}
            {!admin && <p className="text-soft">Only an admin can save or delete templates. You can run any saved template from the dashboard.</p>}
            {result && <p role="status">{result}</p>}
          </div>
        </div>
      </div>
    </>
  );
}
