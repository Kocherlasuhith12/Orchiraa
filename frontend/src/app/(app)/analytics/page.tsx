"use client";

import { useEffect, useState } from "react";
import { BarChart } from "@/components/bars";
import { StatusChip } from "@/components/runs";
import { PageHeader, Panel, Stat } from "@/components/shell";
import { listRuns } from "@/lib/api";
import { seconds } from "@/lib/run";
import type { SavedRun } from "@/lib/types";

const DAYS = 14;
const day = (date: Date) => date.toLocaleDateString([], { month: "short", day: "numeric" });
const length = (run: SavedRun) => run.finished_at ? Date.parse(run.finished_at) - Date.parse(run.created_at) : 0;

export default function Analytics() {
  const [runs, setRuns] = useState<SavedRun[] | null>(null);
  useEffect(() => void listRuns(100).then(setRuns, () => setRuns([])), []);

  const all = runs ?? [];
  const finished = all.filter((run) => run.status !== "running");
  const completed = all.filter((run) => run.status === "completed");
  const measured = all.filter((run) => run.token_usage && run.token_usage.reported_calls > 0);
  const totalTokens = measured.reduce((sum, run) => sum + (run.token_usage?.total_tokens ?? 0), 0);
  const average = completed.length ? completed.reduce((sum, run) => sum + length(run), 0) / completed.length : 0;

  const today = new Date();
  const perDay = Array.from({ length: DAYS }, (_, index) => {
    const date = new Date(today);
    date.setDate(today.getDate() - (DAYS - 1 - index));
    const count = all.filter((run) => new Date(run.created_at).toDateString() === date.toDateString()).length;
    return { label: day(date), value: count };
  });
  const recent = completed.slice(0, 20).reverse();
  const statuses: SavedRun["status"][] = ["completed", "failed", "interrupted", "cancelled", "running"];

  return (
    <>
      <PageHeader title="Analytics" description={`Usage and performance of the last ${all.length} saved runs. Token counts are what the model server reported.`} />
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4" aria-label="Totals">
        <Stat label="Total runs" value={runs ? all.length : "–"} icon="history" />
        <Stat label="Success rate" value={finished.length ? `${Math.round(completed.length / finished.length * 100)}%` : "None yet"} icon="check" />
        <Stat label="Average duration" value={completed.length ? seconds(average) : "None yet"} icon="clock" />
        <Stat label="Reported tokens" value={totalTokens.toLocaleString("en-US")} icon="chart" />
      </div>
      <div className="grid gap-6 xl:grid-cols-2">
        <Panel><BarChart title={`Runs started, last ${DAYS} days`} bars={perDay} unit="runs" /></Panel>
        <Panel>
          <BarChart title="Duration of recent finished runs" unit="seconds"
            bars={recent.map((run, index) => ({ label: `#${index + 1}`, value: Math.round(length(run) / 1000), detail: run.objective.slice(0, 60) }))} />
        </Panel>
        <Panel>
          <BarChart title="Tokens per finished run" unit="tokens"
            bars={recent.filter((run) => run.token_usage?.reported_calls).map((run, index) => ({
              label: `#${index + 1}`, value: run.token_usage?.total_tokens ?? 0, detail: run.objective.slice(0, 60) }))} />
        </Panel>
        <Panel title="Outcomes">
          <ul className="space-y-3" aria-label="Outcomes">
            {statuses.map((status) => {
              const count = all.filter((run) => run.status === status).length;
              return (
                <li key={status} className="grid grid-cols-[7.5rem_1fr_3rem] items-center gap-3">
                  <StatusChip status={status} />
                  <span className="h-2 rounded-full bg-raised">
                    <span className="block h-2 rounded-full bg-ink" style={{ width: `${all.length ? count / all.length * 100 : 0}%` }} />
                  </span>
                  <span className="text-right tabular-nums">{count}</span>
                </li>
              );
            })}
          </ul>
        </Panel>
      </div>
    </>
  );
}
