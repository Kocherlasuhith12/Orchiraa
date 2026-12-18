"use client";

import { useState } from "react";
import { decideApproval } from "@/lib/api";
import { toolLabel, when } from "@/lib/run";
import type { Approval } from "@/lib/types";
import { Icon } from "./icons";
import { errorDetail, useSession } from "./shell";

const DECIDED: Record<Approval["status"], string> = {
  pending: "Waiting for a decision", approved: "Approved", rejected: "Rejected", expired: "Expired",
};

/** One request to run tool calls. Operators decide; everyone else sees what was asked. */
export function ApprovalCard({ approval, objective, onDecided }: {
  approval: Approval; objective?: string; onDecided?: (approval: Approval) => void;
}) {
  const { operate, refreshPending } = useSession();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const open = approval.status === "pending";

  async function decide(decision: "approve" | "reject") {
    setBusy(true);
    setProblem("");
    try {
      const decided = await decideApproval(approval.approval_id, decision);
      onDecided?.(decided);
      refreshPending();
    } catch (error) {
      setProblem(errorDetail(error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <article className={`card space-y-3 p-5 ${open ? "border-accent!" : ""}`} aria-label={`Approval for task ${approval.task_id}`}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <h3 className="flex items-center gap-2 font-bold">
            <Icon name="shield" className="text-accent" /> Action requires approval
          </h3>
          {objective && <p className="mt-1 text-soft">{objective}</p>}
        </div>
        <span className="chip" data-tone={open ? "accent" : approval.status === "approved" ? "ink" : "alarm"}>
          {DECIDED[approval.status]}
        </span>
      </div>
      <p className="text-sm text-soft">
        Task {approval.task_id}, asked {when(approval.created_at)}
        {approval.decided_by && `, decided by ${approval.decided_by}`}
      </p>
      <ul className="space-y-2" aria-label="Requested tool calls">
        {approval.calls.map((call, index) => (
          <li key={index} className="rounded-lg border border-line bg-raised p-3">
            <p className="flex flex-wrap items-center gap-2 font-semibold">
              {toolLabel(call.tool_name)}
              <span className="chip" data-tone={call.network ? "accent" : undefined}>
                <Icon name={call.network ? "globe" : "lock"} size={14} />
                {call.network ? "Calls the internet" : "Runs locally"}
              </span>
            </p>
            <pre className="mt-2 overflow-x-auto text-sm whitespace-pre-wrap">{JSON.stringify(call.arguments, null, 2)}</pre>
          </li>
        ))}
      </ul>
      {open && operate && (
        <div className="flex flex-wrap gap-3">
          <button type="button" className="primary" disabled={busy} onClick={() => void decide("approve")}>
            <span className="flex items-center gap-2"><Icon name="check" /> Approve</span>
          </button>
          <button type="button" className="danger" disabled={busy} onClick={() => void decide("reject")}>
            <span className="flex items-center gap-2"><Icon name="cross" /> Reject</span>
          </button>
        </div>
      )}
      {open && !operate && <p className="text-soft">An operator or admin decides on this request.</p>}
      {problem && <p role="alert">{problem}</p>}
    </article>
  );
}
