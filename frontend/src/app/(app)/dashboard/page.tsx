"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { Icon, type IconName } from "@/components/icons";
import { Failure } from "@/components/results";
import { RunList } from "@/components/runs";
import { errorDetail, needsSignIn, PageHeader, Panel, Stat, useSession } from "@/components/shell";
import { listRuns, startRun } from "@/lib/api";
import { initialRun } from "@/lib/run";
import type { ApiError, SavedRun } from "@/lib/types";

const ACTIONS: [string, string, string, IconName][] = [
  ["/playground", "Research and analysis", "Find, analyze and report with the agents", "play"],
  ["/knowledge", "Analyze documents", "Upload PDFs and notes for research to search", "book"],
  ["/builder", "Custom workflow", "Choose tools, revisions and approvals", "flow"],
];

export default function Dashboard() {
  const router = useRouter();
  const { me, operate, pending, lock } = useSession();
  const [runs, setRuns] = useState<SavedRun[] | null>(null);
  const [objective, setObjective] = useState("");
  const [error, setError] = useState<ApiError>();
  const [busy, setBusy] = useState(false);

  useEffect(() => void listRuns(100).then(setRuns, () => setRuns([])), []);

  async function run(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(undefined);
    try {
      const started = await startRun(objective.trim(), null);
      router.push(`/monitor?run=${started.run_id}`);
    } catch (problem) {
      if (needsSignIn(problem)) return lock();
      setError(errorDetail(problem));
      setBusy(false);
    }
  }

  const count = (status: SavedRun["status"]) => runs?.filter((item) => item.status === status).length ?? 0;
  const finished = runs?.filter((item) => item.status !== "running").length ?? 0;
  const rate = finished ? `${Math.round((count("completed") / finished) * 100)}%` : "None yet";

  return (
    <>
      <PageHeader title={`Welcome back${me?.username ? `, ${me.username.split("@")[0]}` : ""}`}
        description="Run multi-agent research, analyze documents and read verified reports." />

      <ul className="grid gap-4 md:grid-cols-3">
        {ACTIONS.map(([href, title, text, icon]) => (
          <li key={href}>
            <Link href={href} className="card flex h-full items-center gap-4 p-5 text-ink no-underline hover:border-accent">
              <span className="grid h-12 w-12 shrink-0 place-items-center rounded-lg bg-accent-wash text-accent">
                <Icon name={icon} size={24} />
              </span>
              <span>
                <span className="block font-bold">{title}</span>
                <span className="block text-sm text-soft">{text}</span>
              </span>
            </Link>
          </li>
        ))}
      </ul>

      <form onSubmit={run} className="card flex flex-col gap-3 p-5 sm:flex-row sm:items-center">
        <label htmlFor="quick" className="sr-only">What would you like to research?</label>
        <span className="hidden text-soft sm:block"><Icon name="search" /></span>
        <input id="quick" placeholder="What would you like to research?" maxLength={8000} value={objective}
          onChange={(event) => setObjective(event.target.value)} disabled={!operate || busy} />
        <button type="submit" className="primary shrink-0" disabled={!operate || busy || !objective.trim()}>
          <span className="flex items-center gap-2"><Icon name="play" /> Run workflow</span>
        </button>
      </form>
      {error && <Failure run={{ ...initialRun, phase: "failed", error }} />}

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-5" aria-label="Totals">
        <Stat label="Total runs" value={runs?.length ?? "–"} icon="history" />
        <Stat label="Completed" value={count("completed")} icon="check" />
        <Stat label="In progress" value={count("running")} icon="clock" />
        <Stat label="Failed" value={count("failed") + count("interrupted")} icon="alert" tone="alarm" />
        <Stat label="Success rate" value={rate} icon="chart" />
      </div>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <Panel title="Recent runs" actions={<Link href="/history">All runs</Link>}>
          {runs ? <RunList runs={runs.slice(0, 6)} label="Recent runs" /> : <p className="text-soft">Reading runs</p>}
        </Panel>
        <Panel title="Needs attention">
          {pending > 0 ? (
            <Link href="/approvals" className="flex items-center gap-3 font-semibold">
              <Icon name="shield" /> {pending} {pending === 1 ? "request waits" : "requests wait"} for approval
            </Link>
          ) : <p className="text-soft">No tool calls wait for approval.</p>}
          {runs?.filter((item) => item.status === "running").map((item) => (
            <p key={item.run_id} className="mt-3"><Link href={`/monitor?run=${item.run_id}`}>Watch “{item.objective}”</Link></p>
          ))}
        </Panel>
      </div>
    </>
  );
}
