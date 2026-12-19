export type Task = { task_id: number; title: string; instruction: string; completion_criteria: string };

export type Evidence = {
  evidence_id: string;
  task_id: number;
  source_type: string;
  source_title: string;
  source_url?: string | null;
  excerpt: string;
  retrieved_at: string;
  content_hash?: string;
};

export type Review = {
  task_id: number;
  verdict: "accepted" | "revision_required";
  issues: string[];
};

export type Report = {
  title: string;
  executive_summary: string;
  sections: { heading: string; content: string; evidence_ids: string[] }[];
  key_findings: string[];
  conclusion: string;
  limitations: string[];
  review_limitations: string[];
  sources?: Evidence[];
  basis?: string[];
};

// Counts the provider reported. Calls it did not report are counted separately, never estimated.
export type TokenUsage = {
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  reported_calls: number;
  unreported_calls: number;
};

export type RunResult = {
  final_report: Report; duration_ms: number; token_usage?: TokenUsage; model_calls?: number; tool_calls?: number;
};

export type ApiError = { code: string; message: string; request_id?: string };

export type Finding = {
  task_id: number; summary: string; key_points: string[]; evidence_ids: string[]; limitations: string[];
};
// What a failed run had finished and a reviewer accepted before it stopped.
export type PartialResult = { plan: { tasks: Task[] }; findings: Finding[]; evidence: Evidence[] };

export type SavedRun = {
  run_id: string;
  objective: string;
  max_tasks: number | null;
  status: "running" | "completed" | "failed" | "cancelled" | "interrupted";
  created_at: string;
  finished_at?: string | null;
  token_usage?: TokenUsage | null;
  template_id?: string | null;
  template_name?: string | null;
};

export type ApprovalPolicy = "none" | "network" | "always";
export type TemplateBody = {
  name: string; description: string; objective: string; max_tasks: number | null; tools: string[] | null;
  max_revisions: number; approval: ApprovalPolicy;
};
export type Template = TemplateBody & { template_id: string; created_at: string; updated_at: string };

export type AgentProfile = {
  name: string; title: string; description: string; steps: string[]; guidance: string;
  updated_at: string | null; updated_by: string | null;
};

export type RequestedCall = { tool_name: string; arguments: Record<string, unknown>; network: boolean };
export type Approval = {
  approval_id: string; run_id: string; task_id: number; calls: RequestedCall[];
  status: "pending" | "approved" | "rejected" | "expired"; created_at: string; decided_at: string | null;
  decided_by: string | null;
};

export type StoredDocument = {
  document_id: string;
  kind: "upload" | "run";
  title: string;
  media_type: string;
  run_id: string | null;
  characters: number;
  chunk_count: number;
  searchable: boolean;
  created_at: string;
};

export type DocumentList = { enabled: boolean; embed_model: string | null; documents: StoredDocument[] };

export type Role = "viewer" | "operator" | "admin";
const RANK: Record<Role, number> = { viewer: 0, operator: 1, admin: 2 };
export const can = (me: Me, role: Role) => RANK[me.role] >= RANK[role];

export type Me = { kind: "token" | "user"; user_id: string | null; username: string | null; role: Role };
export type Account = { user_id: string; username: string; role: Role; disabled: boolean; created_at: string };
export type AuditEvent = {
  id: number; at: string; event: string; outcome: "success" | "failure" | "denied";
  actor: string | null; client: string | null; request_id: string | null; target: string | null;
  detail: Record<string, unknown> | null;
};

type Base = { sequence: number; execution_id: string; timestamp: string };
type StepFields = { agent_name: string; task_id?: number; model_calls: number; token_usage?: TokenUsage };

export type StreamEvent = Base &
  (
    | { type: "run_started" }
    | ({ type: "step_started" } & StepFields)
    | ({ type: "step_completed"; duration_ms: number } & StepFields)
    | { type: "plan"; plan: { tasks: Task[] } }
    | { type: "evidence"; task_id: number; evidence: Evidence[] }
    | { type: "review"; task_id: number; review: Review }
    | { type: "approval_requested" | "approval_decided"; task_id: number; approval: Approval }
    | { type: "run_completed"; result: RunResult }
    | { type: "run_failed"; error: ApiError; token_usage?: TokenUsage; partial?: PartialResult }
    | { type: "run_cancelled" }
  );
