"use client";

import {
  Background, BackgroundVariant, Handle, MarkerType, Position, ReactFlow, ReactFlowProvider, useReactFlow, useViewport,
  type Edge, type Node, type NodeProps,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { memo, type ReactNode } from "react";
import { agentLabel, seconds, type Step } from "@/lib/run";
import { Icon, type IconName } from "./icons";

const ICONS: Record<string, IconName> = {
  planner: "flow", supervisor: "agents", research_select: "search", executor: "wrench",
  research_summarize: "evidence", analyst: "chart", verification: "shield", report: "report",
};

const ROLES: Record<string, string> = {
  planner: "Breaks the objective into tasks",
  supervisor: "Picks the next task",
  research_select: "Chooses tools for the task",
  executor: "Calls the chosen tools",
  research_summarize: "Condenses what the tools found",
  analyst: "Writes findings from evidence",
  verification: "Checks each finding",
  report: "Writes the cited report",
};

type State = Step["state"] | "waiting" | "skipped";
type StageData = { id: string; label: string; state: State; count: number; ms: number; task?: number };
type StageNode = Node<StageData, "stage">;

// The path runs right along the top row, then back left along the bottom row.
const PLACES: [string, number, number][] = [
  ["planner", 0, 0], ["supervisor", 1, 0], ["research_select", 2, 0], ["executor", 3, 0],
  ["research_summarize", 3, 1], ["analyst", 2, 1], ["verification", 1, 1], ["report", 0, 1],
];

export const STATE_TEXT: Record<State, string> = {
  waiting: "Waiting", active: "Working", done: "Done", failed: "Failed", skipped: "Skipped",
};
export const STATE_TONE: Record<State, string | undefined> = {
  waiting: undefined, active: "accent", done: "ok", failed: "alarm", skipped: undefined,
};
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
      <div className="flex items-center justify-between gap-2">
        <strong className="flex min-w-0 items-center gap-2"><Icon name={ICONS[data.id] ?? "agents"} size={15} />{data.label}</strong>
        <span className="chip text-[11px]!" data-tone={STATE_TONE[data.state]}>{STATE_TEXT[data.state]}</span>
      </div>
      <p className="truncate text-soft">
        {data.state === "active" && data.task ? `Working on task ${data.task}` : ROLES[data.id]}
      </p>
      <p className="flex items-center gap-1.5 text-soft">
        <Icon name="clock" size={12} />
        {data.ms ? seconds(data.ms) : "--"}{data.count > 1 ? `, ${data.count} times` : ""}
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

const EDGE_COLOR: Partial<Record<State, string>> = { done: "var(--ok)", failed: "var(--alarm)", active: "var(--ink)" };

function Zoom() {
  const flow = useReactFlow();
  const { zoom } = useViewport();
  return (
    <div className="no-print flex items-center gap-0.5 rounded-xl border border-line bg-panel p-0.5">
      <button type="button" className="icon-button h-8! min-h-8! w-8!" aria-label="Zoom in" onClick={() => flow.zoomIn()}>
        <Icon name="plus" size={15} />
      </button>
      <button type="button" className="icon-button h-8! min-h-8! w-8!" aria-label="Zoom out" onClick={() => flow.zoomOut()}>
        <Icon name="minus" size={15} />
      </button>
      <button type="button" className="icon-button h-8! min-h-8! w-8!" aria-label="Fit the map" onClick={() => flow.fitView({ padding: 0.08 })}>
        <Icon name="fit" size={15} />
      </button>
      <span className="w-12 text-center font-mono text-xs text-soft tabular-nums" aria-label="Zoom">{Math.round(zoom * 100)}%</span>
    </div>
  );
}

/** finished: the run completed, so stages it never visited were skipped, as in a calculator-only answer.
 * toolbar: extra controls shown left of the zoom buttons. */
export const Flow = memo(function Flow({ steps, finished = false, title, toolbar, className = "h-72" }: {
  steps: Step[]; finished?: boolean; title?: ReactNode; toolbar?: ReactNode; className?: string;
}) {
  const nodes: StageNode[] = PLACES.map(([id, column, row]) => {
    const visits = steps.filter((step) => step.agent === id);
    const idle = finished ? "skipped" : "waiting";
    const last = visits.at(-1);
    return {
      id, type: "stage", position: { x: column * 270, y: row * 150 },
      // A fixed size shows the node at once. Otherwise it stays hidden until it is measured.
      width: 220, height: 96,
      data: {
        id, label: agentLabel(id), state: last?.state ?? idle, count: visits.length, task: last?.taskId,
        ms: visits.reduce((sum, step) => sum + (step.durationMs ?? 0), 0),
      },
    };
  });
  const state = new Map(nodes.map((node) => [node.id, node.data.state]));
  // An arrow takes the colour of where it leads: done, stopped there, or moving into the working stage.
  const shown = edges.map((item) => {
    const into = state.get(item.target)!;
    const from = state.get(item.source)!;
    const color = into === "active" || into === "failed" ? EDGE_COLOR[into]
      : into === "done" && from === "done" ? EDGE_COLOR.done : undefined;
    if (!color) return item;
    return { ...item, animated: into === "active", style: { ...item.style, stroke: color, strokeWidth: 1.8 },
      markerEnd: { type: MarkerType.ArrowClosed, color } };
  });
  return (
    <ReactFlowProvider>
      <div className="flex flex-wrap items-center justify-between gap-2">
        {title}
        <div className="ml-auto hidden flex-wrap items-center gap-2 sm:flex"><Zoom />{toolbar}</div>
      </div>
      <div className={`topology mt-3 hidden overflow-hidden rounded-xl border border-line sm:block ${className}`} role="img"
        aria-label="Workflow map. The step list gives the same progress as text.">
        <ReactFlow nodes={nodes} edges={shown} nodeTypes={nodeTypes} fitView fitViewOptions={{ padding: 0.08 }}
          minZoom={0.2} maxZoom={1.5} nodesDraggable={false} nodesConnectable={false} nodesFocusable={false} edgesFocusable={false}
          elementsSelectable={false} zoomOnScroll={false} zoomOnPinch zoomOnDoubleClick={false} preventScrolling={false}
          proOptions={{ hideAttribution: true }}>
          <Background variant={BackgroundVariant.Dots} gap={18} size={1} color="var(--line-strong)" />
        </ReactFlow>
      </div>
    </ReactFlowProvider>
  );
});
