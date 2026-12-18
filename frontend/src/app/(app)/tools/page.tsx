"use client";

import { useState } from "react";
import { Icon, type IconName } from "@/components/icons";
import { errorDetail, needsSignIn, PageHeader, Panel, useSession } from "@/components/shell";
import { setTool, type ToolInfo } from "@/lib/api";
import { toolLabel } from "@/lib/run";

const ICONS: Record<string, IconName> = {
  calculator: "chart", datetime: "clock", wikipedia_search: "globe", web_search: "search",
  document_search: "book", run_memory_search: "history",
};

const WHY_OFF: Record<string, string> = {
  web_search: "Set ORCHIRAA_SEARCH_PROVIDER=brave and a Brave API key on the backend.",
  document_search: "Upload a document, with ORCHIRAA_EMBED_MODEL set on the backend.",
  run_memory_search: "Finish a research run, with ORCHIRAA_EMBED_MODEL set on the backend.",
};

/** On, off, or on but missing what it needs to run. */
function state(tool: ToolInfo): { label: string; tone?: string } {
  if (tool.enabled === false) return { label: "Off" };
  return tool.available ? { label: "On", tone: "accent" } : { label: "Needs setup" };
}

export default function ToolRegistry() {
  const { backend, admin, lock } = useSession();
  const [changed, setChanged] = useState<Record<string, ToolInfo>>({});
  const [saving, setSaving] = useState("");
  const [result, setResult] = useState<{ ok: boolean; text: string }>();
  const tools = (typeof backend === "object" ? backend.tools : []).map((tool) => changed[tool.name] ?? tool);
  const on = tools.filter((tool) => tool.enabled !== false).length;

  async function toggle(tool: ToolInfo) {
    const enabled = tool.enabled === false;
    setSaving(tool.name);
    setResult(undefined);
    try {
      const saved = await setTool(tool.name, enabled);
      setChanged((current) => ({ ...current, [saved.name]: saved }));
      setResult({ ok: true, text: `${toolLabel(tool.name)} is ${enabled ? "on" : "off"} for new runs.` });
    } catch (problem) {
      if (needsSignIn(problem)) return lock();
      setResult({ ok: false, text: errorDetail(problem).message });
    } finally {
      setSaving("");
    }
  }

  return (
    <>
      <PageHeader title="Tool registry"
        description="The read-only tools research agents may call. Each has validated inputs, a time limit and a per-run budget." />
      {backend === "checking" && <p className="text-soft">Reading tools</p>}
      {tools.length > 0 && (
        <div className="flex flex-wrap items-center gap-3 text-sm text-soft">
          <span className="chip" data-tone="ink" data-testid="tools-on">{on} of {tools.length} on</span>
          <span>{admin ? "Switch a tool off to keep it out of every run that starts later. Runs already going keep their tools."
            : "Only an administrator can switch tools on or off."}</span>
        </div>
      )}
      {result && <p role={result.ok ? "status" : "alert"} className="text-sm">{result.text}</p>}
      <ul className="grid gap-4 md:grid-cols-2 xl:grid-cols-3" aria-label="Tools">
        {tools.map((tool) => {
          const inputs = Object.entries(tool.input_schema?.properties ?? {});
          const current = state(tool);
          const enabled = tool.enabled !== false;
          return (
            <li key={tool.name} className="card flex flex-col gap-3 p-5" data-enabled={enabled}
              style={enabled ? undefined : { opacity: 0.72 }}>
              <div className="flex items-start gap-3">
                <span className="grid h-11 w-11 shrink-0 place-items-center rounded-xl border border-line bg-raised">
                  <Icon name={ICONS[tool.name] ?? "wrench"} size={22} />
                </span>
                <div className="min-w-0 flex-1">
                  <h2 className="font-bold">{toolLabel(tool.name)}</h2>
                  <p className="font-mono text-sm text-soft">{tool.name}</p>
                </div>
                <button type="button" role="switch" className="switch mt-1" aria-checked={enabled}
                  aria-label={`${toolLabel(tool.name)} on`} disabled={!admin || saving === tool.name}
                  title={admin ? undefined : "Only an administrator can switch tools"} onClick={() => toggle(tool)} />
              </div>
              {tool.description && <p>{tool.description}</p>}
              <div className="flex flex-wrap gap-2">
                <span className="chip" data-tone={current.tone} data-testid="tool-state">{current.label}</span>
                <span className="chip"><Icon name="lock" size={14} /> Read-only</span>
                <span className="chip" data-tone={tool.network ? "accent" : undefined}>
                  <Icon name={tool.network ? "globe" : "check"} size={14} />{tool.network ? "Internet" : "Local"}
                </span>
              </div>
              {inputs.length > 0 && (
                <div>
                  <h3 className="text-sm font-semibold text-soft">Inputs</h3>
                  <ul className="text-sm">
                    {inputs.map(([name, spec]) => (
                      <li key={name}>
                        <span className="font-mono">{name}</span>{spec.type && ` (${spec.type})`}
                        {tool.input_schema?.required?.includes(name) && ", required"}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              {enabled && !tool.available && WHY_OFF[tool.name] && <p className="text-sm text-soft">{WHY_OFF[tool.name]}</p>}
              {!enabled && <p className="text-sm text-soft">Switched off. New runs will not use it.</p>}
            </li>
          );
        })}
      </ul>
      <Panel title="Adding tools">
        <p className="text-soft">
          Tools are registered in the backend&apos;s code, with a typed input schema and read-only access. A workflow template
          can narrow which of them a run may use, and can require approval before they run.
        </p>
      </Panel>
    </>
  );
}
