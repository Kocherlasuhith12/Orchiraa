"use client";

import { useEffect, useReducer, useState } from "react";
import { followRun, getRun, listRuns } from "./api";
import { initialRun, reducer } from "./run";
import type { SavedRun } from "./types";
import { errorDetail, needsSignIn, useSession } from "@/components/shell";

/** Replays one saved run's events, then follows it live until it ends. */
export function useRun(runId: string | null) {
  const { lock } = useSession();
  const [run, dispatch] = useReducer(reducer, initialRun);
  // Kept with its run ID, so a page never shows one run's summary over another's events.
  const [saved, setSaved] = useState<SavedRun>();
  const summary = saved?.run_id === runId ? saved : undefined;

  useEffect(() => {
    if (!runId) return;
    const abort = new AbortController();
    dispatch({ type: "start" });
    (async () => {
      try {
        setSaved(await getRun(runId));
        for await (const item of followRun(runId, abort.signal)) {
          if (abort.signal.aborted) return;
          dispatch(item === "reconnecting" ? { type: "reconnecting" } : { type: "event", event: item });
        }
        // The final status, as the list and history show it.
        setSaved(await getRun(runId));
      } catch (error) {
        if (abort.signal.aborted) return;
        if (needsSignIn(error)) return lock();
        dispatch({ type: "fail", error: errorDetail(error) });
      }
    })();
    return () => abort.abort();
  }, [runId, lock]);

  return { run, summary };
}

/** The run named in the address, or the newest one when none is named. */
export function useChosenRun(fromAddress: string | null) {
  const [latest, setLatest] = useState<string | null>(null);
  const [checked, setChecked] = useState(false);
  useEffect(() => {
    if (fromAddress) return;
    listRuns(1).then((runs) => setLatest(runs[0]?.run_id ?? null), () => {}).finally(() => setChecked(true));
  }, [fromAddress]);
  return { runId: fromAddress ?? latest, checked: !!fromAddress || checked };
}
