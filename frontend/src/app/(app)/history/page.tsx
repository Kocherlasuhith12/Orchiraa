"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { duration, StatusChip } from "@/components/runs";
import { PageHeader, Panel } from "@/components/shell";
import { listRuns } from "@/lib/api";
import { tokens, when } from "@/lib/run";
import type { SavedRun } from "@/lib/types";

const FILTERS: [string, SavedRun["status"][] | null][] = [
  ["All", null], ["Running", ["running"]], ["Finished", ["completed"]], ["Failed", ["failed", "interrupted"]],
  ["Cancelled", ["cancelled"]],
];

export default function History() {
  const [runs, setRuns] = useState<SavedRun[] | null>(null);
  const [filter, setFilter] = useState(0);
  const [query, setQuery] = useState("");

  useEffect(() => void listRuns(100).then(setRuns, () => setRuns([])), []);

  const statuses = FILTERS[filter][1];
  const words = query.trim().toLowerCase();
  const shown = (runs ?? []).filter((run) => (!statuses || statuses.includes(run.status))
    && (!words || `${run.objective} ${run.template_name ?? ""}`.toLowerCase().includes(words)));

  return (
    <>
      <PageHeader title="Execution history" description="Saved runs, newest first. The backend keeps the latest 100 by default." />
      <Panel>
        <div className="mb-4 flex flex-wrap items-center gap-2">
          <div className="flex flex-wrap gap-1" role="group" aria-label="Status">
            {FILTERS.map(([label], index) => (
              <button key={label} type="button" aria-pressed={filter === index} onClick={() => setFilter(index)}
                className={filter === index ? "primary" : "quiet"}>{label}</button>
            ))}
          </div>
          <input aria-label="Search runs" placeholder="Search objectives" className="sm:ml-auto sm:max-w-[20rem]"
            value={query} onChange={(event) => setQuery(event.target.value)} />
        </div>
        {!runs ? <p className="text-soft">Reading runs</p> : shown.length === 0 ? <p className="text-soft">No runs match.</p> : (
          <ul className="divide-y divide-line" aria-label="Saved runs">
            {shown.map((run) => (
              <li key={run.run_id} className="flex flex-wrap items-center gap-x-4 gap-y-2 py-3">
                <div className="min-w-0 flex-1 basis-64">
                  <Link href={`/monitor?run=${run.run_id}`} className="font-semibold text-ink no-underline hover:text-accent">
                    {run.objective}
                  </Link>
                  <p className="text-sm text-soft">
                    {when(run.created_at)}{duration(run) && `, ${duration(run)}`}
                    {tokens(run.token_usage) && `, ${tokens(run.token_usage)}`}
                    {run.template_name && `, template ${run.template_name}`}
                  </p>
                </div>
                <StatusChip status={run.status} />
                {run.status === "completed" && <Link href={`/report?run=${run.run_id}`} className="text-sm">Report</Link>}
              </li>
            ))}
          </ul>
        )}
      </Panel>
    </>
  );
}
