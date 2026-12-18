"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState } from "react";
import { Icon } from "@/components/icons";
import { Failure, isWebLink } from "@/components/results";
import { RunPicker } from "@/components/runs";
import { PageHeader, Panel } from "@/components/shell";
import { toolLabel, when } from "@/lib/run";
import { useChosenRun, useRun } from "@/lib/use-run";

export function EvidenceExplorer() {
  const { runId, checked } = useChosenRun(useSearchParams().get("run"));
  const { run, summary } = useRun(runId);
  const [source, setSource] = useState("");
  const [task, setTask] = useState("");
  const [query, setQuery] = useState("");
  const [chosen, setChosen] = useState<string>();

  const numbers = new Map(run.evidence.map((item, index) => [item.evidence_id, index + 1]));
  const words = query.trim().toLowerCase();
  const shown = run.evidence.filter((item) => (!source || item.source_type === source)
    && (!task || String(item.task_id) === task)
    && (!words || `${item.source_title} ${item.excerpt}`.toLowerCase().includes(words)));
  const selected = run.evidence.find((item) => item.evidence_id === chosen) ?? shown[0];
  const sections = run.result?.final_report.sections.filter((section) =>
    selected && section.evidence_ids.includes(selected.evidence_id)) ?? [];
  const sources = [...new Set(run.evidence.map((item) => item.source_type))];
  const tasks = [...new Set(run.evidence.map((item) => item.task_id))];

  return (
    <>
      <PageHeader title="Evidence explorer" description={summary?.objective ?? "Every source the agents retrieved, and where the report cites it."}>
        <RunPicker current={runId} page="/evidence" version={run.phase} />
      </PageHeader>
      {!runId && checked && <Panel><p className="text-soft">No runs yet. <Link href="/playground">Start one</Link>.</p></Panel>}
      <Failure run={run} />
      {runId && (
        <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
          <Panel title={`Sources (${shown.length} of ${run.evidence.length})`}>
            <div className="mb-3 grid gap-2 sm:grid-cols-3 lg:grid-cols-1 xl:grid-cols-3">
              <input aria-label="Search evidence" placeholder="Search" value={query} onChange={(event) => setQuery(event.target.value)} />
              <select aria-label="Source type" value={source} onChange={(event) => setSource(event.target.value)}>
                <option value="">All sources</option>
                {sources.map((name) => <option key={name} value={name}>{toolLabel(name)}</option>)}
              </select>
              <select aria-label="Task" value={task} onChange={(event) => setTask(event.target.value)}>
                <option value="">All tasks</option>
                {tasks.map((id) => <option key={id} value={id}>Task {id}</option>)}
              </select>
            </div>
            {run.evidence.length === 0 ? <p className="text-soft">{run.phase === "running" ? "No evidence yet." : "This run collected no evidence."}</p> : (
              <ul className="space-y-2" aria-label="Evidence">
                {shown.map((item) => (
                  <li key={item.evidence_id}>
                    <button type="button" aria-pressed={item.evidence_id === selected?.evidence_id}
                      onClick={() => setChosen(item.evidence_id)}
                      className="node">
                      <span className="flex w-full items-center justify-between gap-2">
                        <span className="font-semibold">[{numbers.get(item.evidence_id)}] {item.source_title}</span>
                        <span className="chip">{toolLabel(item.source_type)}</span>
                      </span>
                      <span className="line-clamp-2 text-sm text-soft">{item.excerpt}</span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </Panel>
          {selected && (
            <Panel title="Source details">
              <article className="space-y-4" aria-label="Selected evidence">
                <h3 className="text-xl font-bold">
                  [{numbers.get(selected.evidence_id)}]{" "}
                  {isWebLink(selected.source_url)
                    ? <a href={selected.source_url} target="_blank" rel="noopener noreferrer">{selected.source_title}</a>
                    : selected.source_title}
                </h3>
                <div className="flex flex-wrap gap-2">
                  <span className="chip" data-tone="accent">{toolLabel(selected.source_type)}</span>
                  <span className="chip">Task {selected.task_id}</span>
                  <span className="chip" data-tone={sections.length ? "ink" : undefined}>
                    <Icon name={sections.length ? "check" : "clock"} size={14} />
                    {sections.length ? "Cited in the report" : run.result ? "Not cited" : run.phase === "running" ? "Report not written yet" : "No report"}
                  </span>
                </div>
                <blockquote className="border-l-4 border-accent bg-raised p-4 whitespace-pre-line">{selected.excerpt}</blockquote>
                <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
                  <dt className="text-soft">Retrieved</dt><dd>{when(selected.retrieved_at)}</dd>
                  {selected.content_hash && <><dt className="text-soft">SHA-256</dt><dd className="font-mono break-all">{selected.content_hash}</dd></>}
                </dl>
                {sections.length > 0 && (
                  <div>
                    <h4 className="font-semibold">Report sections that cite it</h4>
                    <ul className="list-disc pl-5">{sections.map((section) => <li key={section.heading}>{section.heading}</li>)}</ul>
                  </div>
                )}
                <p className="text-sm text-soft">Retrieved text is shown as plain text. It came from outside and may be wrong.</p>
              </article>
            </Panel>
          )}
        </div>
      )}
    </>
  );
}
