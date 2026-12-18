"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { listRuns } from "@/lib/api";
import { seconds, tokens, when } from "@/lib/run";
import type { SavedRun } from "@/lib/types";

const STATUS: Record<SavedRun["status"], [string, "accent" | "alarm" | "ink" | undefined]> = {
  running: ["Running", "accent"], completed: ["Finished", "ink"], failed: ["Failed", "alarm"],
  cancelled: ["Cancelled", undefined], interrupted: ["Interrupted", "alarm"],
};

export function StatusChip({ status }: { status: SavedRun["status"] }) {
  const [label, tone] = STATUS[status];
  return <span className="chip" data-tone={tone}>{label}</span>;
}

export const duration = (run: SavedRun) =>
  run.finished_at ? seconds(Date.parse(run.finished_at) - Date.parse(run.created_at)) : null;

/** A list of runs. Each opens in the given page. */
export function RunList({ runs, page = "/monitor", current, label = "Runs" }: {
  runs: SavedRun[]; page?: string; current?: string | null; label?: string;
}) {
  if (runs.length === 0) return <p className="text-soft">Runs appear here and stay after a reload.</p>;
  return (
    <ul className="-mx-2" aria-label={label}>
      {runs.map((run) => {
        const meta = [when(run.created_at), duration(run), run.template_name, tokens(run.token_usage)].filter(Boolean).join(" · ");
        return (
          <li key={run.run_id}>
            <Link href={`${page}?run=${run.run_id}`} aria-current={run.run_id === current ? "true" : undefined}
              className="flex items-center gap-3 rounded-xl px-2 py-2.5 text-ink no-underline hover:bg-raised aria-[current=true]:bg-accent-wash">
              <span className="dot" data-status={run.status} aria-hidden="true" />
              <span className="min-w-0 flex-1">
                <span className="block truncate font-medium">{run.objective}</span>
                <span className="block truncate text-xs text-soft">{meta}</span>
              </span>
              <StatusChip status={run.status} />
            </Link>
          </li>
        );
      })}
    </ul>
  );
}

/** Chooses which run a page shows. The address keeps the choice. */
export function RunPicker({ current, page, version }: { current: string | null; page: string; version?: string }) {
  const router = useRouter();
  const [runs, setRuns] = useState<SavedRun[]>([]);
  // version changes when the shown run ends, so its status here stays current.
  useEffect(() => void listRuns(50).then(setRuns, () => {}), [current, version]);
  return (
    <select aria-label="Run" value={current ?? ""} className="max-w-full sm:max-w-[28rem]"
      onChange={(event) => router.push(`${page}?run=${event.target.value}`)}>
      {!current && <option value="">Choose a run</option>}
      {runs.map((run) => (
        <option key={run.run_id} value={run.run_id}>
          {run.objective.slice(0, 70)} ({STATUS[run.status][0]})
        </option>
      ))}
    </select>
  );
}
