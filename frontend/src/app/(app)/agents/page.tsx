"use client";

import { useEffect, useState } from "react";
import { Icon, type IconName } from "@/components/icons";
import { errorDetail, PageHeader, Panel, useSession } from "@/components/shell";
import { listAgents, setGuidance } from "@/lib/api";
import { agentLabel, when } from "@/lib/run";
import type { AgentProfile } from "@/lib/types";

const ICONS: Record<string, IconName> = {
  planner: "report", supervisor: "agents", research: "search", analyst: "chart", verification: "shield", report: "evidence",
};

export default function AgentStudio() {
  const { admin } = useSession();
  const [agents, setAgents] = useState<AgentProfile[]>([]);
  const [chosen, setChosen] = useState("planner");
  const [draft, setDraft] = useState("");
  const [result, setResult] = useState("");

  useEffect(() => void listAgents().then((items) => {
    setAgents(items);
    setDraft(items[0]?.guidance ?? "");
  }, (error) => setResult(errorDetail(error).message)), []);
  const agent = agents.find((item) => item.name === chosen);

  async function save() {
    if (!agent) return;
    setResult("");
    try {
      const saved = await setGuidance(agent.name, draft);
      setAgents(agents.map((item) => item.name === saved.name ? saved : item));
      setResult("Saved. Later runs use it.");
    } catch (error) {
      setResult(errorDetail(error).message);
    }
  }

  return (
    <>
      <PageHeader title="Agent studio" description="The six agents of the research graph. Admins can give each one standing guidance." />
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,2fr)]">
        <Panel title="Agents">
          <ul className="space-y-2" aria-label="Agents">
            {agents.map((item) => (
              <li key={item.name}>
                <button type="button" className="node" aria-pressed={item.name === chosen}
                  onClick={() => { setChosen(item.name); setDraft(item.guidance); setResult(""); }}>
                  <span className="flex w-full items-center gap-3">
                    <Icon name={ICONS[item.name] ?? "agents"} className="text-accent" />
                    <span className="flex-1 font-semibold">{item.title} agent</span>
                    {item.guidance && <span className="chip" data-tone="accent">Guided</span>}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </Panel>
        {agent && (
          <Panel title={`${agent.title} agent`}>
            <div className="space-y-4">
              <p>{agent.description}</p>
              <div>
                <h3 className="text-sm font-semibold text-soft">Steps it runs</h3>
                <ul className="mt-1 flex flex-wrap gap-2">
                  {agent.steps.map((step) => <li key={step} className="chip">{agentLabel(step)}</li>)}
                </ul>
              </div>
              <div className="flex flex-col gap-2">
                <label htmlFor="guidance" className="font-semibold">Guidance</label>
                <textarea id="guidance" rows={5} maxLength={600} value={draft} readOnly={!admin}
                  placeholder={admin ? "For example: prefer primary sources, and say when evidence is thin." : "No guidance."}
                  onChange={(event) => setDraft(event.target.value)} />
                <p className="text-sm text-soft">
                  {draft.length} of 600 characters. Guidance is added to this agent&apos;s instructions in later saved runs. It cannot
                  change the output format, the budgets or the checks on each answer.
                </p>
                {agent.updated_at && <p className="text-sm text-soft">Last changed {when(agent.updated_at)} by {agent.updated_by}.</p>}
                {admin ? (
                  <div className="flex flex-wrap gap-2">
                    <button type="button" className="primary" disabled={draft === agent.guidance} onClick={() => void save()}>Save guidance</button>
                    {agent.guidance && <button type="button" className="quiet" onClick={() => setDraft("")}>Clear</button>}
                  </div>
                ) : <p className="text-soft">Only admins change guidance.</p>}
                {result && <p role="status">{result}</p>}
              </div>
            </div>
          </Panel>
        )}
      </div>
    </>
  );
}
