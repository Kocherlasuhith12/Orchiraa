"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Icon } from "@/components/icons";
import { EvidenceList, Failure, ReportView } from "@/components/results";
import { RunPicker } from "@/components/runs";
import { PageHeader, Panel } from "@/components/shell";
import { download, fileName, reportMarkdown } from "@/lib/export";
import { runStatus, seconds, tokens } from "@/lib/run";
import { useChosenRun, useRun } from "@/lib/use-run";

const BASIS: Record<string, string> = {
  model_generated_analysis: "Model analysis",
  retrieved_evidence_assisted_analysis: "Web evidence",
  stored_document_assisted_analysis: "Your documents",
  deterministic_tool_results: "Exact tool results",
};

export function ReportPage() {
  const { runId, checked } = useChosenRun(useSearchParams().get("run"));
  const { run, summary } = useRun(runId);
  const result = run.result;
  const numbers = new Map(run.evidence.map((item, index) => [item.evidence_id, index + 1]));

  return (
    <>
      <PageHeader title="Final report" description={summary?.objective}>
        <RunPicker current={runId} page="/report" version={run.phase} />
        {result && <>
          <button type="button" className="quiet"
            onClick={() => download(fileName(result.final_report.title), reportMarkdown(result.final_report, run.evidence, summary?.objective))}>
            <span className="flex items-center gap-2"><Icon name="download" /> Download Markdown</span>
          </button>
          <button type="button" className="primary" onClick={() => window.print()}>Print or save as PDF</button>
        </>}
      </PageHeader>
      {!runId && checked && <Panel><p className="text-soft">No runs yet. <Link href="/playground">Start one</Link>.</p></Panel>}
      <Failure run={run} />
      {runId && !result && run.phase !== "failed" && (
        <Panel>
          <p className="text-soft">
            {run.phase === "running" ? <>The report is not written yet: <span data-testid="status">{runStatus(run)}</span>.{" "}
              <Link href={`/monitor?run=${runId}`}>Watch it live</Link></> : run.phase === "cancelled" ? "This run was cancelled before its report."
              : "Reading the run"}
          </p>
        </Panel>
      )}
      {result && (
        <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,3fr)_minmax(0,1fr)]">
          <section className="card p-5 sm:p-10" aria-label="Report">
            <ReportView report={result.final_report} numbers={numbers} />
            <section className="mt-10 border-t border-line pt-6" aria-label="Evidence">
              <h3 className="mb-3 text-lg font-semibold">Evidence</h3>
              <EvidenceList evidence={run.evidence} numbers={numbers} />
            </section>
          </section>
          <div className="no-print space-y-6">
            <Panel title="About this run">
              <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2">
                <dt className="text-soft">Duration</dt><dd>{seconds(result.duration_ms)}</dd>
                <dt className="text-soft">Model calls</dt><dd>{run.modelCalls}</dd>
                {tokens(run.tokens) && <><dt className="text-soft">Tokens</dt><dd>{tokens(run.tokens)}</dd></>}
                <dt className="text-soft">Sources</dt><dd>{run.evidence.length}</dd>
                <dt className="text-soft">Template</dt><dd>{summary?.template_name ?? "Standard research"}</dd>
              </dl>
            </Panel>
            {result.final_report.basis && (
              <Panel title="Based on">
                <ul className="flex flex-wrap gap-2">
                  {result.final_report.basis.map((item) => <li key={item} className="chip" data-tone="accent">{BASIS[item] ?? item}</li>)}
                </ul>
              </Panel>
            )}
            <Panel title="Trace">
              <p className="text-soft">
                <Link href={`/monitor?run=${runId}`}>Steps and plan</Link> · <Link href={`/evidence?run=${runId}`}>Evidence explorer</Link>
              </p>
            </Panel>
          </div>
        </div>
      )}
    </>
  );
}
