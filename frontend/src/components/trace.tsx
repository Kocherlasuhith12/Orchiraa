"use client";

import Link from "next/link";
import { useState } from "react";
import { agentLabel, runStatus, seconds, type Run } from "@/lib/run";
import type { SavedRun } from "@/lib/types";
import { STATE_TEXT, STATE_TONE } from "./flow";
import { Icon, type IconName } from "./icons";
import { isWebLink } from "./results";

type Tab = "trace" | "evidence" | "report";
const TABS: [Tab, string, IconName][] = [["trace", "Live Trace", "clock"], ["evidence", "Evidence", "search"], ["report", "Report", "report"]];
const DOT = { active: "running", done: "completed", failed: "failed" } as const;

/** One run, as a timeline of its agents, the evidence they gathered and the report they wrote. */
export function RunTrace({ runId, run, summary, onClose }: {
  runId: string | null; run: Run; summary?: SavedRun; onClose: () => void;
}) {
  const [tab, setTab] = useState<Tab>("trace");
  const report = run.result?.final_report;

  return (
    <section className="flex h-full min-h-0 flex-col" aria-label="Run trace">
      <div className="flex items-start gap-2 border-b border-line px-4 py-3">
        <div className="min-w-0 flex-1">
          <h2 className="truncate text-base font-semibold" title={summary?.objective}>
            Run Trace{summary ? `: ${summary.objective}` : ""}
          </h2>
          {runId && <p className="text-xs text-soft" data-testid="trace-status">{runStatus(run)}</p>}
        </div>
        <button type="button" className="icon-button h-8! min-h-8! w-8!" aria-label="Close run trace" title="Close" onClick={onClose}>
          <Icon name="cross" size={16} />
        </button>
      </div>

      <div role="tablist" aria-label="Run trace views" className="flex gap-1 px-3 pt-3">
        {TABS.map(([id, label, icon]) => (
          <button key={id} type="button" role="tab" aria-selected={tab === id} onClick={() => setTab(id)}
            className={`flex min-h-8! items-center gap-1.5 rounded-lg px-2.5! text-sm font-medium ${
              tab === id ? "bg-accent-wash text-ink" : "text-soft hover:text-ink"}`}>
            <Icon name={icon} size={14} /> {label}
          </button>
        ))}
      </div>

      <div role="tabpanel" className="min-h-0 flex-1 overflow-y-auto px-4 py-4">
        {!runId && <p className="text-sm text-soft">No runs yet. Ask a question and its agents appear here as they work.</p>}

        {runId && tab === "trace" && (run.steps.length ? (
          <ol className="space-y-4" aria-label="Trace">
            {run.steps.map((step, index) => {
              const failed = step.state === "failed";
              const detail = { agent: step.agent, task_id: step.taskId ?? null, state: step.state,
                duration_ms: step.durationMs ?? null, ...(failed && run.error ? { error: run.error } : {}) };
              return (
                <li key={index} className="trace-step">
                  <span className="dot" data-status={DOT[step.state]} aria-hidden="true" />
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <p className="text-xs text-soft">Agent {index + 1}</p>
                      <p className="text-sm font-semibold">{agentLabel(step.agent)}</p>
                    </div>
                    <span className="chip text-xs" data-tone={STATE_TONE[step.state]}>{STATE_TEXT[step.state]}</span>
                  </div>
                  <p className={`mt-1 text-sm ${failed ? "text-alarm" : "text-soft"}`}>
                    {failed ? `Failed at step ${index + 1}${run.error ? `: ${run.error.message}` : ""}`
                      : step.state === "active" ? `Working on step ${index + 1}${step.taskId ? `, task ${step.taskId}` : ""}`
                      : `Completed step ${index + 1}${step.taskId ? `, task ${step.taskId}` : ""}`}
                  </p>
                  {step.durationMs !== undefined && (
                    <p className="mt-1 flex items-center gap-1.5 text-xs text-soft"><Icon name="clock" size={12} />{seconds(step.durationMs)}</p>
                  )}
                  <details className="mt-1.5">
                    <summary className="cursor-pointer text-xs text-soft">Step details</summary>
                    <pre className="mt-2 overflow-x-auto rounded-lg border border-line bg-raised p-3 font-mono text-xs leading-relaxed">
                      {JSON.stringify(detail, null, 2)}
                    </pre>
                  </details>
                </li>
              );
            })}
          </ol>
        ) : <p className="text-sm text-soft">{run.phase === "running" ? "Starting the agents." : "No steps recorded."}</p>)}

        {runId && tab === "evidence" && (run.evidence.length ? (
          <ol className="space-y-3" aria-label="Trace evidence">
            {run.evidence.map((item, index) => (
              <li key={item.evidence_id} className="rounded-xl border border-line p-3 text-sm">
                <p className="font-medium">
                  [{index + 1}] {isWebLink(item.source_url)
                    ? <a href={item.source_url} target="_blank" rel="noreferrer noopener">{item.source_title}</a>
                    : item.source_title}
                </p>
                <p className="mt-1 line-clamp-4 text-soft">{item.excerpt}</p>
              </li>
            ))}
          </ol>
        ) : <p className="text-sm text-soft">No evidence yet.</p>)}

        {runId && tab === "report" && (report ? (
          <article className="space-y-3 text-sm">
            <h3 className="text-base font-semibold">{report.title}</h3>
            <p>{report.executive_summary}</p>
            {report.key_findings.length > 0 && (
              <ul className="list-disc space-y-1 pl-5">{report.key_findings.map((item) => <li key={item}>{item}</li>)}</ul>
            )}
          </article>
        ) : (
          <p className="text-sm text-soft">
            {run.phase === "running" ? "The report appears when the run finishes."
              : "No report. The run stopped before writing one."}
          </p>
        ))}
      </div>

      {runId && (
        <div className="flex flex-wrap gap-x-4 gap-y-1 border-t border-line px-4 py-3 text-sm">
          <Link href={`/monitor?run=${runId}`}>Live monitor</Link>
          <Link href={`/evidence?run=${runId}`}>Evidence explorer</Link>
          {report && <Link href={`/report?run=${runId}`}>Full report</Link>}
        </div>
      )}
    </section>
  );
}
