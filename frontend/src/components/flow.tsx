"use client";

import { Handle, MarkerType, Position, ReactFlow, type Edge, type Node, type NodeProps } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { memo } from "react";
import { agentLabel, type Step } from "@/lib/run";
import { Icon, type IconName } from "./icons";

const ICONS: Record<string, IconName> = {
  planner: "flow", supervisor: "agents", research_select: "search", executor: "wrench",
  research_summarize: "evidence", analyst: "chart", verification: "shield", report: "report",
};

type StageData = { id: string; label: string; state: Step["state"] | "waiting" | "skipped"; count: number };
type StageNode = Node<StageData, "stage">;

// The path runs right along the top row, then back left along the bottom row.
const PLACES: [string, number, number][] = [
  ["planner", 0, 0], ["supervisor", 1, 0], ["research_select", 2, 0], ["executor", 3, 0],
  ["research_summarize", 3, 1], ["analyst", 2, 1], ["verification", 1, 1], ["report", 0, 1],
];

const STATE_TEXT = { waiting: "Waiting", active: "Working", done: "Done", failed: "Stopped", skipped: "Skipped" };
const SIDES = [Position.Left, Position.Right, Position.Top, Position.Bottom];

function Stage({ data }: NodeProps<StageNode>) {
  return (
    <div className="stage" data-state={data.state}>
      {SIDES.map((side) => (
        <div key={side}>
          <Handle type="source" position={side} id={`${side}-out`} isConnectable={false} />
          <Handle type="target" position={side} id={`${side}-in`} isConnectable={false} />
        </div>
      ))}
      <strong className="flex items-center gap-2"><Icon name={ICONS[data.id] ?? "agents"} size={16} />{data.label}</strong>
      <p className="flex items-center gap-1">
        {data.state === "done" && <Icon name="check" size={13} strokeWidth={2.4} />}
        {STATE_TEXT[data.state]}{data.count > 1 ? `, ${data.count} times` : ""}
      </p>
    </div>
  );
}

const nodeTypes = { stage: Stage };

const edge = (source: string, from: Position, target: string, to: Position, label?: string): Edge => ({
  id: `${source}-${target}`, source, target, label,
  sourceHandle: `${from}-out`, targetHandle: `${to}-in`,
  markerEnd: { type: MarkerType.ArrowClosed, color: "var(--line-strong)" },
  ...(label ? { type: "smoothstep", style: { strokeDasharray: "5 4" } } : {}),
});

const { Left, Right, Top, Bottom } = Position;
const edges: Edge[] = [
  edge("planner", Right, "supervisor", Left),
  edge("supervisor", Right, "research_select", Left),
  edge("research_select", Right, "executor", Left),
  edge("executor", Bottom, "research_summarize", Top),
  edge("research_summarize", Left, "analyst", Right),
  edge("analyst", Left, "verification", Right),
  edge("verification", Left, "report", Right),
  edge("verification", Top, "supervisor", Bottom, "next task"),
  edge("verification", Bottom, "analyst", Bottom, "revise"),
];

/** finished: the run completed, so stages it never visited were skipped, as in a calculator-only answer. */
export const Flow = memo(function Flow({ steps, finished = false }: { steps: Step[]; finished?: boolean }) {
  const nodes: StageNode[] = PLACES.map(([id, column, row]) => {
    const visits = steps.filter((step) => step.agent === id);
    const idle = finished ? "skipped" : "waiting";
    return {
      id, type: "stage", position: { x: column * 210, y: row * 130 },
      // A fixed size shows the node at once. Otherwise it stays hidden until it is measured.
      width: 160, height: 68,
      data: { id, label: agentLabel(id), state: visits.at(-1)?.state ?? idle, count: visits.length },
    };
  });
  // The arrows into the working stage move, so the eye finds it.
  const active = new Set(nodes.filter((node) => node.data.state === "active").map((node) => node.id));
  const shown = edges.map((item) => active.has(item.target) ? { ...item, animated: true, style: { ...item.style, stroke: "var(--ink)" } } : item);
  return (
    <div className="hidden h-72 sm:block" role="img" aria-label="Workflow map. The step list gives the same progress as text.">
      <ReactFlow nodes={nodes} edges={shown} nodeTypes={nodeTypes} fitView fitViewOptions={{ padding: 0.08 }}
        minZoom={0.2} maxZoom={1} nodesDraggable={false} nodesConnectable={false} nodesFocusable={false} edgesFocusable={false}
        elementsSelectable={false} panOnDrag={false} zoomOnScroll={false} zoomOnPinch={false}
        zoomOnDoubleClick={false} preventScrolling={false} />
    </div>
  );
});
