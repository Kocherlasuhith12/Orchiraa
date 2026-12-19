"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { cancelRun } from "@/lib/api";
import { agentLabel, runStatus, seconds, tokens, toolLabel, type Run } from "@/lib/run";
import { useRun } from "@/lib/use-run";
import { ApprovalCard } from "./approvals";
import { Icon, Logo } from "./icons";
import { Failure, isWebLink, FoundBeforeStop, Plan, Steps, Unverified } from "./results";
import { errorDetail, useSession } from "./shell";

/** The report as plain text, for the clipboard. */
function reportText(run: Run): string {
  const report = run.result?.final_report;
  if (!report) return "";
  const numbers = new Map(run.evidence.map((item, index) => [item.evidence_id, index + 1]));
  const cite = (ids: string[]) => ids.map((id) => `[${numbers.get(id)}]`).join("");
  return [
    report.title, "", report.executive_summary, "",
    ...report.sections.flatMap((section) => [section.heading, `${section.content} ${cite(section.evidence_ids)}`, ""]),
    "Key findings", ...report.key_findings.map((text) => `- ${text}`), "",
    "Conclusion", report.conclusion, "",
    "Sources", ...run.evidence.map((item, index) => `${index + 1}. ${item.source_title}${item.source_url ? ` ${item.source_url}` : ""}`),
  ].join("\n");
}

/** What the agents are doing, shown while the answer is being worked out and folded away after. */
function Working({ run, open }: { run: Run; open: boolean }) {
  const running = run.phase === "running";
  const current = run.steps.at(-1);
  return (
    <details className="group rounded-2xl border border-line bg-panel" open={open}>
      <summary className="flex cursor-pointer list-none items-center gap-2 px-4 py-2.5 text-sm">
        <span className="dot" aria-hidden="true" data-status={running ? "running" : run.phase === "failed" ? "failed" : "completed"} />
        <span className={running ? "thinking font-medium" : "text-soft"}>
          {running ? `${runStatus(run)}…` : `Worked through ${run.steps.length} steps`}
        </span>
        {run.evidence.length > 0 && (
          <span className="text-soft">· {run.evidence.length} {run.evidence.length === 1 ? "source" : "sources"}</span>
        )}
        <span className="ml-auto text-soft transition-transform group-open:rotate-90" aria-hidden="true">›</span>
      </summary>
      <div className="space-y-4 border-t border-line px-4 py-3 text-sm">
        {run.tasks.length > 0 && (
          <div>
            <h4 className="mb-1 font-semibold text-soft">Plan</h4>
            <Plan tasks={run.tasks} reviews={run.reviews} />
          </div>
        )}
        {run.evidence.length > 0 && (
          <div>
            <h4 className="mb-1 font-semibold text-soft">Sources found</h4>
            <ul className="flex flex-wrap gap-2">
              {run.evidence.map((item) => (
                <li key={item.evidence_id} className="chip max-w-full text-xs">
                  <span className="truncate">{item.source_title}</span>
                </li>
              ))}
            </ul>
          </div>
        )}
        {run.steps.length > 0 ? <Steps steps={run.steps} />
          : <p className="text-soft">{current ? agentLabel(current.agent) : "Starting the agent team"}</p>}
      </div>
    </details>
  );
}

/** One answer in the dashboard chat: live progress, then the cited report in place. */
export function Answer({ runId, onSettled }: { runId: string; onSettled?: (runId: string) => void }) {
  const { run, summary } = useRun(runId);
  const { operate } = useSession();
  const [now, setNow] = useState(0);
  const [notice, setNotice] = useState("");
  const [copied, setCopied] = useState(false);
  const running = run.phase === "running";
  const result = run.result;
  const numbers = new Map(run.evidence.map((item, index) => [item.evidence_id, index + 1]));
  const anchor = (id: string) => `source-${runId}-${id}`;

  useEffect(() => {
    if (!running) return;
    const timer = setInterval(() => setNow(Date.now()), 500);
    return () => clearInterval(timer);
  }, [running]);

  useEffect(() => {
    if (run.phase !== "idle" && !running) onSettled?.(runId);
  }, [run.phase, running, runId, onSettled]);

  async function stop() {
    setNotice("");
    try {
      await cancelRun(runId);
    } catch (error) {
      setNotice(`Stop failed. ${errorDetail(error).message}`);
    }
  }

  async function copy() {
    await navigator.clipboard.writeText(reportText(run));
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  }

  const { startedAt = 0, lastAt = 0 } = run;
  const elapsed = startedAt ? Math.max(0, (running ? now || lastAt : lastAt) - startedAt) : 0;
  const waiting = run.approval?.status === "pending" ? run.approval : null;
  const report = result?.final_report;

  return (
    <article className="answer flex gap-3" aria-label="Answer" data-phase={run.phase}>
      <span className="mt-1 grid h-8 w-8 shrink-0 place-items-center rounded-full border border-line bg-raised" aria-hidden="true">
        <Logo size={18} />
      </span>
      <div className="min-w-0 flex-1 space-y-4">
        <Working run={run} open={running} />
        {waiting && <ApprovalCard approval={waiting} objective={summary?.objective} />}
        <Failure run={run} />
        <FoundBeforeStop run={run} />
        {run.phase === "cancelled" && <p className="text-soft">Stopped before the answer was written.</p>}
        {notice && <p role="alert">{notice}</p>}

        {report && (
          <div className="space-y-4 leading-relaxed" data-testid="answer-report">
            <h2 className="text-xl font-semibold tracking-tight">{report.title}</h2>
            <Unverified report={report} />
            <p>{report.executive_summary}</p>
            {report.sections.map((section, index) => (
              <section key={index}>
                <h3 className="font-semibold">{section.heading}</h3>
                <p>
                  {section.content}{" "}
                  {section.evidence_ids.map((id) => (
                    <a key={id} href={`#${anchor(id)}`} className="text-sm" aria-label={`Source ${numbers.get(id)}`}>[{numbers.get(id)}]</a>
                  ))}
                </p>
              </section>
            ))}
            {report.key_findings.length > 0 && (
              <ul className="list-disc space-y-1 pl-5">{report.key_findings.map((text, index) => <li key={index}>{text}</li>)}</ul>
            )}
            <p>{report.conclusion}</p>
            {run.evidence.length > 0 && (
              <div>
                <h3 className="mb-2 text-sm font-semibold text-soft">Sources</h3>
                <ol className="space-y-1 text-sm">
                  {run.evidence.map((item) => (
                    <li key={item.evidence_id} id={anchor(item.evidence_id)} className="flex gap-2">
                      <span className="text-soft">{numbers.get(item.evidence_id)}.</span>
                      {isWebLink(item.source_url)
                        ? <a href={item.source_url} target="_blank" rel="noopener noreferrer">{item.source_title}</a>
                        : <span>{item.source_title}</span>}
                      <span className="text-soft">· {toolLabel(item.source_type)}</span>
                    </li>
                  ))}
                </ol>
              </div>
            )}
            <p className="text-xs text-soft">A local model wrote this answer. Check important facts against the sources.</p>
          </div>
        )}

        <div className="flex flex-wrap items-center gap-2 text-sm text-soft">
          <span className="font-mono tabular-nums">
            {seconds(result?.duration_ms ?? elapsed)} · {run.modelCalls} model calls{tokens(run.tokens) && ` · ${tokens(run.tokens)}`}
          </span>
          <span className="flex-1" />
          {running && operate && (
            <button type="button" className="icon-button" aria-label="Stop" title="Stop" onClick={stop}>
              <Icon name="stop" size={16} />
            </button>
          )}
          {report && (
            <button type="button" className="icon-button" aria-label={copied ? "Copied" : "Copy answer"} title="Copy" onClick={copy}>
              <Icon name={copied ? "check" : "copy"} size={16} />
            </button>
          )}
          {report && <Link href={`/report?run=${runId}`} className="pill min-h-8! text-xs">Full report</Link>}
          <Link href={`/evidence?run=${runId}`} className="pill min-h-8! text-xs">Evidence</Link>
          <Link href={`/monitor?run=${runId}`} className="pill min-h-8! text-xs">Workflow</Link>
        </div>
      </div>
    </article>
  );
}
