export type Task = { task_id: number; title: string; instruction: string; completion_criteria: string };

export type Evidence = {
  evidence_id: string;
  task_id: number;
  source_type: string;
  source_title: string;
  source_url?: string | null;
  excerpt: string;
  retrieved_at: string;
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
};

// Counts the provider reported. Calls it did not report are counted separately, never estimated.
export type TokenUsage = {
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  reported_calls: number;
  unreported_calls: number;
};

export type RunResult = { final_report: Report; duration_ms: number; token_usage?: TokenUsage };

export type ApiError = { code: string; message: string; request_id?: string };

export type SavedRun = {
  run_id: string;
  objective: string;
  max_tasks: number | null;
  status: "running" | "completed" | "failed" | "cancelled" | "interrupted";
  created_at: string;
  token_usage?: TokenUsage | null;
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
    | { type: "run_completed"; result: RunResult }
    | { type: "run_failed"; error: ApiError; token_usage?: TokenUsage }
    | { type: "run_cancelled" }
  );
