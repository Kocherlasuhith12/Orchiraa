"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Icon } from "@/components/icons";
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
          <div className="flex flex-wrap gap-1.5" role="group" aria-label="Status">
            {FILTERS.map(([label], index) => (
              <button key={label} type="button" aria-pressed={filter === index} onClick={() => setFilter(index)}
                className={`pill ${filter === index ? "border-ink! bg-accent! text-on-accent!" : ""}`}>{label}</button>
            ))}
          </div>
          <div className="relative w-full sm:ml-auto sm:max-w-[20rem]">
            <Icon name="search" size={16} className="pointer-events-none absolute top-1/2 left-3.5 -translate-y-1/2 text-soft" />
            <input aria-label="Search runs" placeholder="Search objectives" className="rounded-full! pl-10!"
              value={query} onChange={(event) => setQuery(event.target.value)} />
          </div>
        </div>
        {!runs ? (
          <div className="space-y-3" aria-label="Reading runs">{[0, 1, 2, 3].map((index) => <div key={index} className="skeleton h-12" />)}</div>
        ) : shown.length === 0 ? <p className="text-soft">No runs match.</p> : (
          <ul className="divide-y divide-line" aria-label="Saved runs">
            {shown.map((run) => (
              <li key={run.run_id} className="flex flex-wrap items-center gap-x-4 gap-y-2 py-3">
                <span className="dot" data-status={run.status} aria-hidden="true" />
                <div className="min-w-0 flex-1 basis-64">
                  <Link href={`/monitor?run=${run.run_id}`} className="font-medium text-ink no-underline hover:underline">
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
