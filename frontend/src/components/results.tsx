import { advice, agentLabel, seconds, toolLabel, type Run, type Step } from "@/lib/run";
import type { Evidence, Report, Review, Task } from "@/lib/types";

// Source addresses come from outside, so only ordinary web links become clickable.
export const isWebLink = (url?: string | null): url is string => !!url && /^https?:\/\//i.test(url);

export function Steps({ steps }: { steps: Step[] }) {
  return (
    <ol className="divide-y divide-line" aria-label="Steps">
      {steps.map((step, index) => (
        <li key={index} className="step" data-state={step.state}>
          <span className="flex min-w-0 items-center gap-3">
            <span className="dot" aria-hidden="true"
              data-status={step.state === "active" ? "running" : step.state === "failed" ? "failed" : "completed"} />
            {agentLabel(step.agent)}{step.taskId ? `, task ${step.taskId}` : ""}
          </span>
          <span className="shrink-0 text-soft tabular-nums">
            {step.state === "active" ? "working" : step.state === "failed" ? "stopped" : seconds(step.durationMs ?? 0)}
          </span>
        </li>
      ))}
    </ol>
  );
}

export function Plan({ tasks, reviews }: { tasks: Task[]; reviews: Review[] }) {
  return (
    <ul className="space-y-4">
      {tasks.map((task) => {
        const history = reviews.filter((review) => review.task_id === task.task_id);
        const last = history.at(-1);
        return (
          <li key={task.task_id}>
            <h3 className="font-semibold">{task.task_id}. {task.title}</h3>
            <p className="text-soft">{task.completion_criteria}</p>
            {last && (
              <p className="mt-1">
                {last.verdict === "accepted" ? "Accepted" : "Revision requested"}
                {history.length > 1 && ` after ${history.length} reviews`}
                {last.issues.length > 0 && `: ${last.issues.join(" ")}`}
              </p>
            )}
          </li>
        );
      })}
    </ul>
  );
}

export function EvidenceList({ evidence, numbers }: { evidence: Evidence[]; numbers: Map<string, number> }) {
  return (
    <ul className="space-y-4">
      {evidence.map((item) => (
        <li key={item.evidence_id} id={`evidence-${item.evidence_id}`} className="scroll-mt-4">
          <h3 className="font-semibold">
            [{numbers.get(item.evidence_id)}]{" "}
            {isWebLink(item.source_url)
              ? <a href={item.source_url} target="_blank" rel="noopener noreferrer">{item.source_title}</a>
              : item.source_title}
          </h3>
          <p className="text-soft">{toolLabel(item.source_type)}, task {item.task_id}</p>
          <p className="mt-1 whitespace-pre-line">{item.excerpt}</p>
        </li>
      ))}
    </ul>
  );
}

/** The reviewer's open issues, when a task closed without its acceptance. The backend leads them with this phrase. */
export function Unverified({ report }: { report: Report }) {
  const open = report.review_limitations.filter((text) => text.startsWith("Not fully verified"));
  if (!open.length) return null;
  return (
    <section aria-label="Not fully verified" data-testid="unverified" className="mt-3 border-l-2 border-alarm pl-3">
      <p className="font-semibold text-alarm">The reviewer did not accept every part of this answer.</p>
      <ul className="list-disc pl-5">{open.map((text, index) => <li key={index}>{text}</li>)}</ul>
    </section>
  );
}

export function ReportView({ report, numbers }: { report: Report; numbers: Map<string, number> }) {
  const caveats = [...new Set([...report.limitations, ...report.review_limitations])];
  return (
    <article className="max-w-[68ch] space-y-6">
      <header>
        <h2 className="text-3xl font-bold leading-tight">{report.title}</h2>
        <Unverified report={report} />
        <p className="mt-3 text-lg">{report.executive_summary}</p>
      </header>
      {report.sections.map((section, index) => (
        <section key={index}>
          <h3 className="text-lg font-semibold">{section.heading}</h3>
          <p>
            {section.content}{" "}
            {section.evidence_ids.map((id) => (
              <a key={id} href={`#evidence-${id}`} aria-label={`Evidence ${numbers.get(id)}`}>[{numbers.get(id)}]</a>
            ))}
          </p>
        </section>
      ))}
      <section>
        <h3 className="text-lg font-semibold">Key findings</h3>
        <ul className="list-disc pl-5">{report.key_findings.map((text, index) => <li key={index}>{text}</li>)}</ul>
      </section>
      <section>
        <h3 className="text-lg font-semibold">Conclusion</h3>
        <p>{report.conclusion}</p>
      </section>
      <section>
        <h3 className="text-lg font-semibold">Limitations</h3>
        <ul className="list-disc pl-5">{caveats.map((text, index) => <li key={index}>{text}</li>)}</ul>
      </section>
      <p className="text-soft">A local model wrote this report. Check important facts against the evidence.</p>
    </article>
  );
}

export function Failure({ run }: { run: Run }) {
  if (!run.error) return null;
  const stopped = run.steps.findLast((step) => step.state === "failed");
  const title = run.phase === "lost" ? "Connection lost"
    : run.error.code === "run_not_found" ? "Saved run not found"
    : stopped ? `Stopped at “${agentLabel(stopped.agent)}”`
    : run.steps.length ? "Stopped between steps" : "The run did not start";
  return (
    <div role="alert" className="card border-2 border-alarm! bg-alarm-wash p-5">
      <h2 className="text-xl font-bold text-alarm">{title}</h2>
      <p className="mt-1">{run.error.message} {advice(run.error.code)}</p>
      <p className="mt-2 text-sm text-soft">
        {run.error.code}{run.error.request_id && `, request ${run.error.request_id}`}
      </p>
    </div>
  );
}

/** The tasks a failed run had finished and a reviewer accepted, so the work done is not lost. */
export function FoundBeforeStop({ run }: { run: Run }) {
  const partial = run.partial;
  if (!partial?.findings.length) return null;
  const titles = new Map(partial.plan.tasks.map((task) => [task.task_id, task.title]));
  const sources = new Map(partial.evidence.map((item) => [item.evidence_id, item]));
  const done = partial.findings.length;
  const planned = partial.plan.tasks.length;
  return (
    <section className="card space-y-3 p-5" aria-label="Found before it stopped" data-testid="partial">
      <div>
        <h2 className="text-lg font-semibold">Found before it stopped</h2>
        <p className="text-sm text-soft">
          {done} of {planned} {planned === 1 ? "task was" : "tasks were"} finished and checked by the reviewer.
          No final report was written.
        </p>
      </div>
      {partial.findings.map((finding) => (
        <div key={finding.task_id}>
          <h3 className="font-semibold">{titles.get(finding.task_id) ?? `Task ${finding.task_id}`}</h3>
          <p className="leading-relaxed">{finding.summary}</p>
          {finding.key_points.length > 0 && (
            <ul className="mt-1 list-disc space-y-0.5 pl-5">
              {finding.key_points.map((point, index) => <li key={index}>{point}</li>)}
            </ul>
          )}
          <p className="mt-1 text-sm text-soft">
            Sources: {finding.evidence_ids.map((id) => sources.get(id)?.source_title ?? id).join(", ")}
          </p>
        </div>
      ))}
    </section>
  );
}
