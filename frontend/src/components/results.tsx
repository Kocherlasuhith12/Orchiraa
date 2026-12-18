import { advice, agentLabel, seconds, tokens, type Run, type Step } from "@/lib/run";
import type { Evidence, Report, Review, SavedRun, Task } from "@/lib/types";

const SOURCES: Record<string, string> = {
  calculator: "Calculator", datetime: "Clock", wikipedia_search: "Wikipedia", web_search: "Web search",
  document_search: "Your documents", run_memory_search: "Earlier runs",
};

// Source addresses come from outside, so only ordinary web links become clickable.
const isWebLink = (url?: string | null): url is string => !!url && /^https?:\/\//i.test(url);

export function Steps({ steps }: { steps: Step[] }) {
  return (
    <ol className="divide-y divide-line" aria-label="Steps">
      {steps.map((step, index) => (
        <li key={index} className="step" data-state={step.state}>
          <span>{agentLabel(step.agent)}{step.taskId ? `, task ${step.taskId}` : ""}</span>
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
          <p className="text-soft">{SOURCES[item.source_type] ?? item.source_type}, task {item.task_id}</p>
          <p className="mt-1 whitespace-pre-line">{item.excerpt}</p>
        </li>
      ))}
    </ul>
  );
}

export function ReportView({ report, numbers }: { report: Report; numbers: Map<string, number> }) {
  const caveats = [...new Set([...report.limitations, ...report.review_limitations])];
  return (
    <article className="max-w-[68ch] space-y-6">
      <header>
        <h2 className="text-3xl font-bold leading-tight">{report.title}</h2>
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

const OUTCOMES: Record<SavedRun["status"], string> = {
  running: "Running", completed: "Finished", failed: "Failed", cancelled: "Cancelled", interrupted: "Interrupted",
};

export function SavedRuns({ runs, current, onOpen }: {
  runs: SavedRun[]; current?: string; onOpen: (run: SavedRun) => void;
}) {
  if (runs.length === 0) return <p className="text-soft">Runs appear here and stay after a reload.</p>;
  return (
    <ul className="divide-y divide-line" aria-label="Saved runs">
      {runs.map((run) => (
        <li key={run.run_id}>
          <button type="button" className="saved" aria-current={run.run_id === current} onClick={() => onOpen(run)}>
            <span className="truncate">{run.objective}</span>
            <span className="shrink-0 text-soft">
              {OUTCOMES[run.status]}, {new Date(run.created_at).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })}
              {tokens(run.token_usage) && `, ${tokens(run.token_usage)}`}
            </span>
          </button>
        </li>
      ))}
    </ul>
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
    <div role="alert" className="border-4 border-alarm bg-panel p-5">
      <h2 className="text-xl font-bold">{title}</h2>
      <p className="mt-1">{run.error.message} {advice(run.error.code)}</p>
      <p className="mt-2 text-sm text-soft">
        {run.error.code}{run.error.request_id && `, request ${run.error.request_id}`}
      </p>
    </div>
  );
}
