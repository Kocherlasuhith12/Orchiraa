"use client";

import { Icon, type IconName } from "@/components/icons";
import { PageHeader, Panel, useSession } from "@/components/shell";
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

export default function ToolRegistry() {
  const { backend } = useSession();
  const tools = typeof backend === "object" ? backend.tools : [];
  return (
    <>
      <PageHeader title="Tool registry"
        description="The read-only tools research agents may call. Each has validated inputs, a time limit and a per-run budget." />
      {backend === "checking" && <p className="text-soft">Reading tools</p>}
      <ul className="grid gap-4 md:grid-cols-2 xl:grid-cols-3" aria-label="Tools">
        {tools.map((tool) => {
          const inputs = Object.entries(tool.input_schema?.properties ?? {});
          return (
            <li key={tool.name} className="card flex flex-col gap-3 p-5">
              <div className="flex items-start gap-3">
                <span className="grid h-11 w-11 shrink-0 place-items-center rounded-xl border border-line bg-raised">
                  <Icon name={ICONS[tool.name] ?? "wrench"} size={22} />
                </span>
                <div className="min-w-0 flex-1">
                  <h2 className="font-bold">{toolLabel(tool.name)}</h2>
                  <p className="font-mono text-sm text-soft">{tool.name}</p>
                </div>
                <span className="chip" data-tone={tool.available ? "accent" : undefined}>{tool.available ? "Enabled" : "Off"}</span>
              </div>
              {tool.description && <p>{tool.description}</p>}
              <div className="flex flex-wrap gap-2">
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
              {!tool.available && WHY_OFF[tool.name] && <p className="text-sm text-soft">{WHY_OFF[tool.name]}</p>}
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
