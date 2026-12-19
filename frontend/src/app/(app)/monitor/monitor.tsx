"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { ApprovalCard } from "@/components/approvals";
import { Flow } from "@/components/flow";
import { Icon } from "@/components/icons";
import { Failure, FoundBeforeStop, Plan, Steps } from "@/components/results";
import { RunPicker } from "@/components/runs";
import { errorDetail, PageHeader, Panel, useSession } from "@/components/shell";
import { cancelRun } from "@/lib/api";
import { runStatus, seconds, tokens } from "@/lib/run";
import { useChosenRun, useRun } from "@/lib/use-run";

export function Monitor() {
  const { runId, checked } = useChosenRun(useSearchParams().get("run"));
  const { run, summary } = useRun(runId);
  const { operate } = useSession();
  const [now, setNow] = useState(0);
  const [notice, setNotice] = useState("");
  const running = run.phase === "running";

  useEffect(() => {
    if (!running) return;
    const timer = setInterval(() => setNow(Date.now()), 500);
    return () => clearInterval(timer);
  }, [running]);

  async function cancel() {
    if (!runId) return;
    setNotice("");
    try {
      await cancelRun(runId);
    } catch (error) {
      setNotice(`Cancel failed. ${errorDetail(error).message}`);
    }
  }

  const { startedAt = 0, lastAt = 0 } = run;
  const elapsed = startedAt ? Math.max(0, (running ? now || lastAt : lastAt) - startedAt) : 0;
  const waiting = run.approval?.status === "pending" ? run.approval : null;

  return (
    <>
      <PageHeader title="Live execution" description={summary?.objective ?? "Watch each agent plan, research and verify."}>
        <RunPicker current={runId} page="/monitor" version={run.phase} />
        {running && (
          <button type="button" className="danger" disabled={!summary || !operate} onClick={cancel}>Cancel</button>
        )}
      </PageHeader>

      {!runId && checked && (
        <Panel><p className="text-soft">No runs yet. <Link href="/playground">Start one in the playground</Link>.</p></Panel>
      )}

      {runId && <>
        <section className="card flex flex-wrap items-center justify-between gap-x-6 gap-y-3 p-5" aria-label="Progress">
          <div className="flex min-w-0 items-center gap-3">
            <span className="dot h-3! w-3!" aria-hidden="true" data-status={running ? "running" : run.phase === "completed" ? "completed"
              : run.phase === "failed" ? "failed" : "cancelled"} />
            <div className="min-w-0">
              <p className="text-sm text-soft">{summary?.template_name ? `Template ${summary.template_name}` : "Standard research"}</p>
              <p className="text-3xl leading-tight font-semibold tracking-tight" role="status" data-testid="status">{runStatus(run)}</p>
            </div>
          </div>
          {run.phase !== "idle" && (
            <p className="rounded-full border border-line bg-raised px-4 py-1.5 font-mono text-sm text-soft tabular-nums">
              {seconds(run.result?.duration_ms ?? elapsed)}, {run.modelCalls} model calls
              {tokens(run.tokens) && <span data-testid="tokens">, {tokens(run.tokens)}</span>}
            </p>
          )}
          {run.phase === "completed" && (
            <div className="flex flex-wrap gap-2">
              <Link href={`/report?run=${runId}`} className="button-link primary">Read the report <Icon name="arrow" /></Link>
              <Link href={`/evidence?run=${runId}`} className="button-link quiet text-ink">Explore evidence</Link>
            </div>
          )}
        </section>
        {notice && <p role="alert">{notice}</p>}
        {waiting && <ApprovalCard approval={waiting} objective={summary?.objective} />}
        <Failure run={run} />
        <FoundBeforeStop run={run} />
        <Panel title="Workflow map"><Flow steps={run.steps} finished={run.phase === "completed"} /></Panel>
        {run.steps.length > 0 && (
          <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
            <Panel title="Steps"><Steps steps={run.steps} /></Panel>
            <div className="space-y-6">
              {run.tasks.length > 0 && <Panel title="Plan"><Plan tasks={run.tasks} reviews={run.reviews} /></Panel>}
              {run.evidence.length > 0 && (
                <Panel title="Evidence so far">
                  <p>{run.evidence.length} {run.evidence.length === 1 ? "source" : "sources"} collected.{" "}
                    <Link href={`/evidence?run=${runId}`}>Open the evidence explorer</Link></p>
                </Panel>
              )}
            </div>
          </div>
        )}
      </>}
    </>
  );
}
