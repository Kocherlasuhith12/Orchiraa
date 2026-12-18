"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { ApprovalCard } from "@/components/approvals";
import { errorDetail, PageHeader, Panel } from "@/components/shell";
import { listApprovals, listRuns } from "@/lib/api";
import { toolLabel, when } from "@/lib/run";
import type { Approval } from "@/lib/types";

export default function Approvals() {
  const [approvals, setApprovals] = useState<Approval[] | null>(null);
  const [objectives, setObjectives] = useState(new Map<string, string>());
  const [problem, setProblem] = useState("");

  const refresh = useCallback(() => {
    listApprovals().then(setApprovals, (error) => setProblem(errorDetail(error).message));
    listRuns(100).then((runs) => setObjectives(new Map(runs.map((run) => [run.run_id, run.objective]))), () => {});
  }, []);
  useEffect(() => {
    refresh();
    const timer = setInterval(refresh, 5000);
    return () => clearInterval(timer);
  }, [refresh]);

  const pending = approvals?.filter((item) => item.status === "pending") ?? [];
  const decided = approvals?.filter((item) => item.status !== "pending") ?? [];

  return (
    <>
      <PageHeader title="Human approval center"
        description="Runs from a template with an approval rule stop here before their tools run. Approve to continue, reject to stop the run." />
      {problem && <p role="alert">{problem}</p>}
      <section aria-label="Pending approvals" className="space-y-4">
        {approvals && pending.length === 0 && <Panel><p className="text-soft">Nothing waits for approval.</p></Panel>}
        {pending.map((item) => (
          <ApprovalCard key={item.approval_id} approval={item} objective={objectives.get(item.run_id)} onDecided={refresh} />
        ))}
      </section>
      <Panel title="Decided">
        {decided.length === 0 ? <p className="text-soft">No decisions yet.</p> : (
          <ul className="divide-y divide-line" aria-label="Decided approvals">
            {decided.map((item) => (
              <li key={item.approval_id} className="flex flex-wrap items-center gap-x-4 gap-y-1 py-2">
                <Link href={`/monitor?run=${item.run_id}`} className="min-w-0 flex-1 truncate">
                  {objectives.get(item.run_id) ?? item.run_id}
                </Link>
                <span className="text-sm text-soft">{item.calls.map((call) => toolLabel(call.tool_name)).join(", ")}</span>
                <span className="chip" data-tone={item.status === "approved" ? "ink" : "alarm"}>{item.status}</span>
                <span className="text-sm text-soft">{item.decided_at && when(item.decided_at)}{item.decided_by && `, ${item.decided_by}`}</span>
              </li>
            ))}
          </ul>
        )}
      </Panel>
    </>
  );
}
