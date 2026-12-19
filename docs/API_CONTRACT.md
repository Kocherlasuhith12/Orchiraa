# HTTP API · 0.18.0

Default base URL is `http://127.0.0.1:8000`. Interactive docs are at `/docs`; machine-readable OpenAPI is at `/openapi.json`. The application generates a UUID and returns it as `X-Request-ID` on endpoint responses. Requests are stateless, except saved runs (0.6.0).

## Authentication (0.7.0, accounts in 0.11.0)

Every route except `GET /health` and `/api/v1/session` needs credentials. The API docs depend on `ORCHIRAA_API_DOCS`, below. Send one of:

* `Authorization: Bearer <ORCHIRAA_API_TOKEN>`, for scripts. The token acts as an admin without an account.
* The `orchiraa_session` cookie from `POST /api/v1/session`, for browsers.

`POST /api/v1/session` takes `{"token": "..."}` or `{"username": "<email>", "password": "..."}` as JSON. Success returns **204** and sets a session cookie: HttpOnly, SameSite=Strict, Path=/, for `ORCHIRAA_SESSION_HOURS` (default 12), and Secure over HTTPS. A wrong token returns **401** `invalid_token`; a wrong username, password or a disabled account returns **401** `invalid_credentials`. Both count toward the sign-in lockout. Sessions are random values kept on the server as SHA-256 hashes, so they survive restarts and can be ended.

| Route | Role | Result |
| --- | --- | --- |
| `DELETE /api/v1/session` | any | **204**. Ends this session on the server and clears the cookie |
| `POST /api/v1/session/revoke` | viewer | Send `{}`. **204**. Ends every session of this account, or of the token |
| `GET /api/v1/me` | viewer | `{"kind": "token"\|"user", "user_id", "username", "role"}` |
| `POST /api/v1/me/password` | viewer, accounts only | `{"current_password", "new_password"}`. **204**. Ends all the account's sessions and signs this browser in again |
| `GET /api/v1/users` | admin | `{"users": [{"user_id", "username", "role", "disabled", "created_at"}]}` |
| `POST /api/v1/users` | admin | `{"username", "password", "role"}`. **201** with the account. **409** `username_taken`, case-insensitive |
| `PATCH /api/v1/users/{user_id}` | admin | Any of `role`, `disabled`, `password`. Ends that account's sessions, so the change applies at once |
| `DELETE /api/v1/users/{user_id}` | admin | **204**. **404** `user_not_found` |
| `GET /api/v1/audit?limit=100&before=<id>` | admin | `{"events": [...]}`, newest first, limit 1–500 |

Since 0.13.0 the `username` of a new account is its email address: up to 64 letters, digits or `._%+-`, an `@`, then a domain with at least one dot, at most 254 characters in all. Surrounding spaces are removed and it is stored in lower case. Sign-in matches it without regard to case, and still accepts the plain usernames of accounts made before 0.13.0. New and changed passwords are 8–100 characters (12–256 before 0.18.0) and differ from the email address, else **422** `weak_password`. Sign-in still accepts up to 256, so older passwords keep working. Passwords are stored as salted scrypt hashes.

Roles, each including the one before: **viewer** reads runs, events, documents, tools and status. **operator** also starts and cancels runs, runs the model routes, and uploads or deletes documents. **admin** also manages accounts and reads the audit log. A role too low returns **403** `forbidden`. Every route declares its role, and a test fails if one does not.

Audit events have `id, at, event, outcome (success|failure|denied), actor, client, request_id, target, detail`. Events: `sign_in`, `sign_out`, `sessions.revoked`, `authentication` (a wrong Bearer token), `access` (denied), `password.changed`, `user.created`, `user.updated`, `user.deleted`, `run.started`, `run.cancelled`, `document.uploaded`, `document.deleted`. They hold IDs, names, roles and counts, never passwords, tokens, objectives or document text. A failed sign-in names the account only when it exists. The oldest events go past `ORCHIRAA_AUDIT_MAX_EVENTS`.

`ORCHIRAA_API_DOCS` is `public` (no sign-in), `admin` (administrators only: 401 without credentials, 403 for other roles) or `off` (404). Unset, it follows `ORCHIRAA_ENVIRONMENT`: `public` in `development`, `off` in `production`. `public` is refused in production. Docs settings change no API route.

Every response carries `Content-Security-Policy`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `Cross-Origin-Opener-Policy`, `Cross-Origin-Resource-Policy: same-site` and `Permissions-Policy`. `/api/` responses add `Cache-Control: no-store`, and HTTPS adds `Strict-Transport-Security`.

Missing or wrong credentials return **401** `authentication_required` with `WWW-Authenticate: Bearer`. The backend checks credentials before reading the request body. A Host header whose name is not in `ORCHIRAA_ALLOWED_HOSTS` returns **400** `host_denied`, on every route. Browsers send credentials only from origins listed in `ORCHIRAA_CORS_ORIGINS`.

## Limits (0.8.0)

Limits are counted per client IP address in memory and reset when the backend restarts.

| Limit | Default setting | Response when exceeded |
| --- | --- | --- |
| Requests per client, every route including /health | `ORCHIRAA_RATE_LIMIT_PER_MINUTE=120`, bursts up to that number | **429** `rate_limited` with `Retry-After` in seconds |
| Wrong tokens per client, from sign-in and Bearer headers | `ORCHIRAA_SIGN_IN_ATTEMPTS=5` in `ORCHIRAA_SIGN_IN_WINDOW_MINUTES=15` | **429** `too_many_attempts` with `Retry-After`, for every token check by that client until the oldest counted failure is older than the window, even with the correct token |
| Model work in progress, across saved runs and the five model routes | `ORCHIRAA_MODEL_MAX_ACTIVE=1` | **409** `run_limit_reached` |

Requests without any credential do not count as wrong tokens. A session cookie keeps working during a lockout, unless the request also carries a Bearer header. When a Bearer header is present, it alone decides. The model routes are `/api/v1/agents/run`, `/api/v1/workflows/run`, `/api/v1/workflows/supervised/run`, `/api/v1/workflows/research/run` and `/api/v1/workflows/research/stream`. Before 0.8.0 these accepted concurrent requests. Browsers can read `Retry-After` through CORS.

## Token usage (0.9.0)

Every execution response carries `token_usage`: the agent, sequential, supervised and research routes, the research `run_completed` result, and saved run summaries.

```json
{"input_tokens":2233,"output_tokens":1256,"total_tokens":3489,"reported_calls":9,"unreported_calls":0}
```

The counts are what the provider reported for each model call: Ollama's `prompt_eval_count` and `eval_count`, or the OpenAI-compatible `usage.prompt_tokens` and `usage.completion_tokens`. A call whose reply lacks either count, or has a malformed one, adds to `unreported_calls` and nothing to the totals. Orchiraa never estimates tokens. A total is therefore exact for `reported_calls` and silent about the rest. A failed model call returns no counts and is not included.

Research `step_completed` events and each `agent_execution_trace` entry carry the running total after that step. `run_failed` carries the total spent before the failure. A saved run summary holds the latest total: `null` before its first step finishes and for runs saved before 0.9.0. Cancelled and interrupted runs keep the total of their last finished step.

## GET /health

No body. Returns **200** while the application can answer HTTP requests. This endpoint performs no model I/O.

```json
{"status":"ok","version":"0.18.0","registration":true}
```

`registration` (0.12.0) says whether `POST /api/v1/register` accepts new accounts. It is true unless `ORCHIRAA_SELF_REGISTRATION=false` (0.13.0).

## GET /api/v1/system/status

No body. Probes the configured server's model list and returns **200** with its observations. The configured model and provider are the only configuration values exposed. `provider` is `ollama` or, since 0.9.0, `openai_compatible`; the latter probes `GET {ORCHIRAA_OPENAI_URL}/models`.

```json
{"provider":"ollama","model":"qwen3:4b","provider_status":"available","model_status":"installed"}
```

| provider_status | model_status | Interpretation |
| --- | --- | --- |
| available | installed or missing | Model list fetched and parsed |
| unavailable | unknown | Connection could not be established |
| timeout | unknown | Probe exceeded the deadline |
| error | unknown | Other transport, HTTP or payload failure |

## POST /api/v1/agents/run

Send `application/json` with exactly one field. `objective` is a strict string, trimmed, of 1–8000 characters. The raw body limit applies separately in bytes, including JSON syntax and encoding. Client-supplied model overrides and tool names are rejected.

```json
{"objective":"In one sentence, explain the role of a planner in a research workflow."}
```

**200** returns a completed execution. This response was observed during the Phase 1 HTTP smoke test.

```json
{
  "execution_id": "8f624832-8871-43f4-8112-92f42c5cdc89",
  "status": "completed",
  "output": "The planner strategically designs the research pathway to ensure efficient execution, resource alignment, and avoidance of critical missteps before the research begins.",
  "model": "qwen3:4b",
  "duration_ms": 32421
}
```

Since 0.9.0 the response also carries `token_usage`, described in Token usage above. This Phase 1 example predates it.

The execution UUID equals the response's request ID. Output is the final assistant message text. Model is the serving tag in the provider reply. Duration is a nonnegative integer in milliseconds measured around generation. A repeat POST is a new execution. There is no idempotency key or lookup endpoint.

Generation settings belong to the operator. Supplying a token cap, thinking mode or timeout in the public JSON request produces a 422. The adapter selects only `message.content` for output. Empty or whitespace-only final text, or inline Qwen thinking tags in that field, produce a sanitized 502 even when Ollama marks the response done. Separate thinking fields are discarded. The OpenAI-compatible adapter applies the same rules to `choices[0].message.content`, and maps a 404 from the server to `model_missing`.

## POST /api/v1/workflows/run

Send an objective (trimmed, 1–8000 characters) and optionally an integer max_tasks (1–16, within the configured server ceiling). Extra fields are rejected. A lower provider-call budget can further reduce the effective cap. The plan can contain fewer tasks than requested.

```json
{"objective":"Explain the purpose of AI agents in one task.","max_tasks":1}
```

A 200 response contains execution_id (also X-Request-ID), status, objective, plan, findings, steps_executed, model_calls and total duration_ms. The plan repeats the objective and contains tasks with task_id, title, instruction and completion_criteria. A finding carries task_id, title, summary, 1–5 key_points, criteria_met, basis, serving model and duration_ms. The basis is model_generated_analysis. A false completion assessment stops the workflow. Schema limits and required fields are available at /openapi.json. [Recorded responses](PROGRESS.md)

Observed one-task response from the local model.

```json
{
  "execution_id": "9739feaa-fedb-4ac9-b12d-3f89b6921ac6",
  "status": "completed",
  "objective": "Explain the purpose of AI agents in one task.",
  "plan": {
    "objective": "Explain the purpose of AI agents in one task.",
    "tasks": [
      {
        "task_id": 1,
        "title": "Define AI agents",
        "instruction": "Identify the core definition of AI agents based on standard knowledge.",
        "completion_criteria": "The definition is clear, concise, and matches widely accepted understanding of AI agents."
      }
    ]
  },
  "findings": [
    {
      "task_id": 1,
      "summary": "AI agents are software systems that autonomously perform tasks by observing their environment and taking actions to achieve specific goals, using reasoning and decision-making capabilities to interact with the world effectively.",
      "key_points": [
        "Autonomous operation without human intervention",
        "Perceive and respond to environmental changes",
        "Goal-oriented behavior through reasoning",
        "Ability to adapt and learn from interactions",
        "Designed to solve problems in dynamic environments"
      ],
      "criteria_met": true,
      "title": "Define AI agents",
      "model": "qwen3:4b",
      "duration_ms": 12030,
      "basis": "model_generated_analysis"
    }
  ],
  "steps_executed": 3,
  "model_calls": 2,
  "duration_ms": 19553
}
```

| HTTP | Workflow error code | Meaning |
| --- | --- | --- |
| 422 | workflow_budget_exceeded | Request exceeds the server cap or remaining budget cannot cover dispatch |
| 422 | workflow_context_exceeded | Required prompt and schema exceed the input character cap |
| 422 | workflow_incomplete | Analyst reports unmet criteria |
| 502 | plan_invalid | Invalid plan JSON, schema, ordering, objective or effective task count |
| 502 | analyst_output_invalid | Invalid finding JSON, schema or assigned ID |
| 504 | workflow_timeout | Total workflow deadline expired |
| 500 | workflow_state_invalid | Inconsistent state, counters or coverage |

All workflow failures use the existing correlated error envelope. Provider errors retain their existing codes, including provider_timeout for a single slow call.

## POST /api/v1/workflows/supervised/run

Send the same strict objective and optional max_tasks fields as the sequential route. The independent supervised task ceiling applies. Request IDs correlate successful executions, errors and server-side trace events.

```json
{"objective":"Explain why structured outputs are useful in AI systems.","max_tasks":1}
```

HTTP 200 carries execution_id, status, objective, plan, findings, verification_results, final_report, execution_trace, steps_executed, model_calls, revisions_performed and duration_ms. Findings follow plan order. Reviews are grouped by task, with all attempts in order. The trace gives the actual chronological order. Each event includes an application-generated sequence number, agent, optional task ID, outcome, status, UTC timestamp, duration and cumulative model calls. Only successful responses carry the full trace. Error responses retain the original envelope. [Captured live results](PROGRESS.md)

For example, the one-task live run returned execution ID `941841bc-8d67-4a67-a1c2-7ae9aa1f061a`, status `completed`, seven model calls, eight trace events and duration_ms 86518. Its final report was titled “Why Structured Outputs Are Useful in AI Systems”. The complete JSON response is in the Phase 3 verification record.

A final report includes title, executive_summary, sections with task references, key_findings, conclusion and limitations. The application adds basis=model_generated_analysis and retains accepted reviewers' limitations in review_limitations. Report sections must collectively cover all accepted IDs. The response never treats model assessments as external evidence.

| HTTP | Additional error | Meaning |
| --- | --- | --- |
| 502 | supervisor_decision_invalid | Invalid decision JSON, action, fields or target shape |
| 502 | workflow_transition_invalid | Well-formed decision is ineligible in this state |
| 502 | verification_output_invalid | Invalid review, contradictory assessment or mismatched task |
| 502 | report_output_invalid | Invalid report or incomplete/unknown task references |
| 422 | workflow_revision_exhausted | Task still requires changes after the configured revision count |

Existing workflow budget, context, state, timeout, validation and provider errors apply.

## Errors

All application errors share an `error` object with three required fields.

| Field | Type | Meaning |
| --- | --- | --- |
| code | string | Stable identifier for client handling |
| message | string | Sanitized public explanation |
| request_id | UUID string | Correlates with the response header |

| HTTP | Code | Trigger |
| --- | --- | --- |
| 400 | invalid_length | Invalid Content-Length reaching the application |
| 400 | cors_denied | Rejected preflight when an origin allowlist is configured |
| 400 | host_denied | Host name is not in ORCHIRAA_ALLOWED_HOSTS |
| 401 | authentication_required | No valid token or session cookie |
| 401 | invalid_token | Wrong token sent to POST /api/v1/session |
| 409 | run_limit_reached | Another run or model request is using the model |
| 429 | rate_limited | Too many requests from this client |
| 429 | too_many_attempts | Too many wrong tokens from this client |
| 408 | upload_timeout | Upload exceeded the configured deadline |
| 413 | body_too_large | Declared or received bytes exceed the configured cap |
| 415 | unsupported_media_type | POST without application/json |
| 422 | invalid_request | Invalid JSON, missing, invalid or extra fields |
| 404 / 405 | http_error | Unknown path or unsupported method |
| Other application HTTP exception | http_error | Retains the original status and headers. For a non-standard status the message is "HTTP request failed." |
| 500 | internal_error | Unexpected application failure |
| 502 | provider_failure | Invalid upstream response, status or transport failure |
| 503 | provider_unavailable | Connection to Ollama failed |
| 503 | model_missing | Ollama returned 404 on chat |
| 504 | provider_timeout | Generation exceeded the configured deadline |

The HTTP server can reject invalid network traffic before the application receives it. A format error at that boundary follows the server's protocol handling. Invalid operator settings fail startup before routes become available.

## Research tools and workflows (0.4.0)

`GET /api/v1/tools` returns a `tools` array with name, description, input_schema, available, network, enabled and permission for each registration. `enabled`, since 0.15.0, is false only when an administrator switched the tool off; `available` is false then too, or when the tool lacks its configuration. An illustrative catalog entry, projected to three fields, is `{"name":"calculator","available":true,"permission":"read_only"}`.

| Tool | Accepted arguments | Returned evidence |
| --- | --- | --- |
| calculator | expression, up to 160 characters: decimal numbers, spaces, parentheses and + - * / % ** | Bounded numeric result and expression |
| datetime | timezone (default UTC), format (iso or date) | Actual timestamp or local date |
| wikipedia_search | query, limit (1–3, default 1) | Title, canonical page-ID link and the start of the article introduction |
| web_search | Same search schema | Actual provider title, URL and snippet when configured |
| document_search (0.10.0) | Same search schema | Up to `limit` uploaded passages: title "<document> · part N", the passage, no URL |
| run_memory_search (0.10.0) | Same search schema | Up to `limit` passages of earlier run reports: title "Earlier run: <objective>", no URL |

The two document tools are available only when an embedding model is set and something of their kind is stored. When no passage reaches `ORCHIRAA_KNOWLEDGE_MIN_SCORE`, they return one record titled "Document search" or "Run memory" that says so. A report citing them gets `stored_document_assisted_analysis` in `basis`.

`POST /api/v1/workflows/research/run` accepts `{"objective":"Use the calculator to multiply 17 by 23.","max_tasks":1}`. The response carries execution_id, status, objective, plan, research_findings, evidence, analysis_findings, verification_results, final_report, tool_execution_trace, agent_execution_trace, model_calls, tool_calls, steps_executed and duration_ms. Each report section cites evidence_ids. The server resolves those IDs into the report's sources. OpenAPI at /openapi.json gives the complete property types. The execution ID matches X-Request-ID.

Since 0.14.0 the research workflow, through this route, its stream and `POST /api/v1/runs`, saves model calls in two ways:

* **Arithmetic objectives.** When the whole objective is arithmetic, such as `add 2 + 3`, `What's 6 x 7?` or `10 divided by 4`, the run makes one calculator call and no model calls. The response keeps its shape: a one-task plan titled "Calculate", the calculator's evidence, a research and an analysis finding that repeat its excerpt, and a report with `basis` `["deterministic_tool_results"]` and a limitation saying no agent reviewed it. `verification_results` is empty, `model_calls` is 0, and `agent_execution_trace` and the stream carry one `executor` step. The objective may start with what is, calculate, compute, evaluate, work out, solve, how much is or add, use plus, minus, times, x, multiplied by, divided by, × or ÷, and end in `?`, `.`, `!` or `=`. Any other word, an expression the calculator refuses, a template without the calculator, or `ORCHIRAA_RESEARCH_QUICK_ANSWERS=false` gets the full workflow. A template's approval rule still applies to the calculator call.
* **One pending task.** When only one task is left, the supervisor takes it without a model call. Its step still appears in the trace and the stream. A one-task run makes one call fewer than before.

For example, the evidence projection from a successful calculator call contains `{"source_type":"calculator","source_title":"Calculator","source_url":null,"excerpt":"17*23 = 391"}`. A full record also includes the generated evidence, execution, task and tool call IDs, captured timestamp and SHA-256 hash. A written report or published review limitation containing a model-authored link is not published; since 0.16.0 the run then publishes its findings instead, as described below, with each link replaced by `[link removed]`. Links in intermediate findings are not sources. Consumers should render model content and excerpts as plain text.

Errors use the existing correlated ErrorResponse. Unknown tools, invalid arguments, denied destinations, exceeded budgets and exhausted evidence capacity return 422. Unconfigured web search returns 503 if requested. Invalid upstream results, citations or model outputs return 502. Tool and workflow timeouts return 504. Existing provider-specific errors retain their codes.

### Private work and an hourly allowance for visitors (0.18.0)

* **Owners.** Each saved run and uploaded document records the account that created it; the API token records none. A run's memory belongs to the run's owner. Rows saved before 0.18.0 have no owner.
* **Who sees what.** Administrators, including the API token, see everything. Every other account sees only its own runs and documents: `GET /api/v1/runs` and `GET /api/v1/documents` list only those, and another account's run or document answers **404** `run_not_found` or `document_not_found` on every route, including events, cancel and delete. `document_search` and `run_memory_search` search only the caller's own documents and runs, and `GET /api/v1/tools` reports them available only when the caller has something to search. Approvals follow their run: other accounts' requests are left out of `GET /api/v1/approvals`, and deciding one answers **404** `approval_not_found`.
* **Templates.** Creating, changing and deleting templates needs the admin role. Every account can still list templates and run them.
* **Hourly allowance.** With `ORCHIRAA_VISITOR_RUNS_PER_HOUR` above 0 (default 0, no limit), each account that is not an administrator may start that many pieces of model work in a rolling hour: saved runs, the stream and run routes, `POST /api/v1/agents/run`, the workflow routes and uploads. One more answers **429** `run_quota_reached`, "You have used this hour's questions. Try again in N minutes.", with `Retry-After` in seconds. A request the busy model refuses costs nothing. The count is kept in memory, so a restart resets it.
* **Busy model.** `run_limit_reached` (409) now says "The model is answering another question. Try again in a few minutes."

### Dates and unverified findings (0.17.0)

* **Today's date.** The planner, analyst and verification prompts carry `current_utc_date`, and `years_asked` when the objective names years. The planner keeps those years in its tasks and plans no task that only checks a date.
* **A finding the reviewer never accepts.** When the reviewer still requests a revision after the run's last permitted one, the run no longer fails with `workflow_revision_exhausted`. The task closes, the run continues, and the report publishes the finding. `review_limitations` then starts with one entry per open issue, each beginning "Not fully verified, the reviewer still questioned" followed by the task title and the issue. `verification_results` keeps the final `revision_required` review. The log records `research.unverified`. The supervised workflow still fails with `workflow_revision_exhausted`.

### Report fallback, partial results and no tools (0.16.0)

* **The report's own time limit.** The final report is the longest answer a run asks for, so its model call may take up to `ORCHIRAA_RESEARCH_REPORT_TIMEOUT_SECONDS` (default 300, at most 1800) instead of `ORCHIRAA_TIMEOUT_SECONDS`. It never runs into the last 5 seconds of the run's deadline.
* **Findings as the report.** Every task is accepted before the report step starts. If the report call then fails for any reason except cancellation (a timeout, the model budget, invalid output, wrong citations or a link), the run still completes. `final_report` then holds the accepted findings: the objective as the title, one section per task with the task title as the heading, the analyst's summary and citations, its key points as key findings, and a first limitation that starts "The model did not finish writing this report". The log records `research.report_fallback` with the error code.
* **Partial results.** `run_failed` carries `partial` when at least one task was accepted before the failure: `{"plan": …, "findings": [CitedFinding, …], "evidence": [Evidence, …]}`, with only the accepted findings and the evidence they cite. It is omitted otherwise. The synchronous research route returns its error without it.
* **No tool to call.** A research run needs at least one available tool. When every tool is switched off, needs setup, or is left out by the run's template, `POST /api/v1/runs`, the stream route and the research route refuse it with **409** `no_tools_available` before taking the model slot, so no run is saved.

### Live progress (0.5.0)

`POST /api/v1/workflows/research/stream` takes the same request as the research run route and returns `text/event-stream`. Each event has an `id`, an `event` name and one JSON `data` line. Every data object carries type, sequence, execution_id and timestamp. Sequence starts at 1 and has no gaps. Absent optional fields are omitted.

| Event | Additional fields |
| --- | --- |
| run_started | none |
| step_started | agent_name, model_calls, and task_id when known |
| plan | plan |
| evidence | task_id, evidence: the records this step added |
| review | task_id, review |
| step_completed | agent_name, model_calls, duration_ms, token_usage (0.9.0), and task_id when known |
| run_completed | result: the complete research response |
| run_failed | error: code, message and request_id; token_usage (0.9.0) when the workflow had started; partial (0.16.0) when a task was accepted before the failure |
| approval_requested (0.12.0) | task_id, approval: the pending request. Saved runs from a template with an approval rule only |
| approval_decided (0.12.0) | task_id, approval: the same request with its status approved, rejected or expired |

Agent names are planner, supervisor, research_select, executor, research_summarize, analyst, verification, report and finalizer. Exactly one of run_completed or run_failed ends a stream that finishes. Validation and body errors still return an HTTP error before streaming. Later failures, including an excessive max_tasks, arrive as run_failed with HTTP 200. Comment lines keep an idle connection open. Closing the connection cancels the run. A run cannot be resumed or replayed, so a client that loses its connection must start again. Use fetch to read the stream, because browser EventSource cannot send POST. This route still cancels on disconnect. Saved runs below continue instead.

### Saved runs (0.6.0)

A saved run executes the same research workflow in the background. Closing a connection does not stop it. The backend saves the run and every progress event in a local SQLite file, so a client can leave, return and replay. The run ID equals the X-Request-ID of the request that started it.

| Route | Result |
| --- | --- |
| `POST /api/v1/runs` | Same body as the research routes. **202** with a run summary. **409** `run_limit_reached` when the model is in use |
| `GET /api/v1/runs?limit=20` | `{"runs": [...]}`, newest first. limit 1–100 |
| `GET /api/v1/runs/{run_id}` | One run summary. **404** `run_not_found` |
| `GET /api/v1/runs/{run_id}/events?after=0` | `text/event-stream`. Saved events with a sequence above `after`, then live ones until the run ends. A finished run's stream closes after its last event |
| `POST /api/v1/runs/{run_id}/cancel` | Send `{}` as JSON. Stops an active run and returns its summary. A finished run is returned unchanged |

```json
{"run_id":"97e130ce-5b94-461e-9802-17772b8460e1","objective":"Use the calculator to add 148 and 257.","max_tasks":1,"status":"completed","created_at":"2026-12-17T21:09:40.594926Z","finished_at":"2026-12-17T21:11:31.343771Z","token_usage":null}
```

Since 0.9.0 a summary includes `token_usage`. This example run predates it, so its value is `null`.

Status is running, completed, failed, cancelled or interrupted. Events use the StreamEvent format above with one addition: `run_cancelled`, with no extra fields. Every saved run ends with one of run_completed, run_failed or run_cancelled. A run that the backend could not finish, because it stopped or crashed, gets status interrupted and a final run_failed event with code `run_interrupted`. The backend adds that event when it shuts down or, after a crash, at its next start.

To follow a run, remember the last sequence received and reconnect with `after` set to it. Events are never repeated or skipped. Invalid run IDs and query values return 422 `invalid_request`. A cancel request without `Content-Type: application/json` returns 415, so a cross-site form cannot cancel a run.

The oldest finished runs are removed when the saved count passes `ORCHIRAA_RUNS_MAX_SAVED`. There is no delete route. To remove all saved runs, stop the backend and delete the database file.

## Documents and run memory (0.10.0)

| Route | Result |
| --- | --- |
| `POST /api/v1/documents?title=<1–200 characters>` | Body is the raw file with `Content-Type` `text/plain`, `text/markdown` or `application/pdf`, up to `ORCHIRAA_KNOWLEDGE_MAX_UPLOAD_BYTES`. **201** with a document summary. Holds a model slot while embedding, so **409** `run_limit_reached` while a run is active |
| `GET /api/v1/documents?limit=100&kind=upload\|run` | `{"enabled", "embed_model", "documents": [...]}`, newest first. limit 1–500. Answers with `enabled: false` and no documents when no embedding model is set |
| `DELETE /api/v1/documents/{document_id}` | **204**. Removes the document or memory and its passages. **404** `document_not_found` |

```json
{"document_id":"0b7c…","kind":"upload","title":"Kestrel memo","media_type":"text/plain","run_id":null,"characters":212,"chunk_count":1,"embed_model":"nomic-embed-text","searchable":true,"created_at":"2026-12-18T11:30:02Z"}
```

`kind` is `upload` or `run`. A run memory has `run_id` and `media_type` `text/plain`. It is added after a saved run completes, from the report's title, summary, sections, findings, conclusion and limitations. Memory indexing failures are logged and do not change the run's status. `searchable` is false when the document was embedded with a different model than the configured one; it is kept but not searched.

| Code | Status | Meaning |
| --- | --- | --- |
| knowledge_disabled | 503 | No `ORCHIRAA_EMBED_MODEL` |
| embedding_model_missing | 503 | The embedding model is not installed |
| unsupported_media_type | 415 | Upload with another content type |
| body_too_large | 413 | Upload over the byte limit |
| document_unreadable | 422 | Not UTF-8 text, or an encrypted or broken PDF |
| document_empty | 422 | No text, as in a scanned PDF |
| document_too_long | 422 | Over 250,000 characters of text |
| knowledge_capacity_reached | 409 | No room, even after removing old memories |

## Templates, agent guidance, approvals and sign-up (0.12.0)

Schema version 5. Templates and guidance apply to saved runs only. The direct workflow routes run as before.

| Route | Role | Result |
| --- | --- | --- |
| `GET /api/v1/templates` | viewer | `{"templates": [...]}`, by name |
| `GET /api/v1/templates/{id}` | viewer | One template. **404** `template_not_found` |
| `POST /api/v1/templates` | operator | **201** with the template. **409** `template_name_taken`, names compared without case. **422** `template_tools_invalid` for a tool this backend does not have |
| `PUT /api/v1/templates/{id}` | operator | Replaces every field. Same errors |
| `DELETE /api/v1/templates/{id}` | operator | **204**. Runs keep the name they started with |
| `GET /api/v1/agents` | viewer | `{"agents": [...]}`: the six agents, the graph steps each runs, and its guidance |
| `PUT /api/v1/agents/{name}` | admin | `{"guidance": "..."}`, up to 600 characters. An empty string removes it. **404** `agent_not_found` |
| `PUT /api/v1/tools/{name}` | admin | Since 0.15.0. `{"enabled": true \| false}`, a JSON boolean. Returns the tool's catalog entry. A tool switched off has `enabled: false` and `available: false` in `GET /api/v1/tools`, and runs that start later cannot call it; runs already going keep their tools. The setting is saved, schema version 6, and audited as `tool.switched` with `{"enabled": ...}`. **404** `tool_not_found` |
| `GET /api/v1/approvals?status=pending&limit=50` | viewer | `{"approvals": [...]}`, newest first. status pending, approved, rejected or expired; limit 1–200 |
| `POST /api/v1/approvals/{id}` | operator | `{"decision": "approve" \| "reject"}`. Returns the decided request. **409** `approval_not_pending` once decided |
| `POST /api/v1/register` | none | `{"username": "<email>", "password"}`. Creates an account and returns **204** with a session cookie. Since 0.13.0 the first account of all becomes an admin and later ones get `ORCHIRAA_REGISTRATION_ROLE`, operator by default or viewer; the audit event records the role. An address that is not an email returns **422** `invalid_request`. **409** `username_taken` when the email is already used, case-insensitive. **403** `registration_disabled` when `ORCHIRAA_SELF_REGISTRATION=false`. Every attempt counts against the client's sign-in limit, so **429** `too_many_attempts` follows after `ORCHIRAA_SIGN_IN_ATTEMPTS` attempts. Same email and password rules as accounts |

A template body:

```json
{"name":"Checked sums","description":"Arithmetic only","objective":"","max_tasks":1,"tools":["calculator"],"max_revisions":0,"approval":"always"}
```

`tools` null offers every available tool; a list offers only those. `max_revisions` is 0–2 and the backend's `ORCHIRAA_RESEARCH_MAX_REVISIONS` still caps it. `approval` is `none`, `network` (before any call to a tool that uses the internet) or `always`. `objective` is a default the dashboard fills in; the run uses the objective in its own request.

`POST /api/v1/runs` accepts an optional `template_id`. Without `max_tasks`, the run takes the template's. **404** `template_not_found`. Run summaries add `template_id` and `template_name`, both null without a template.

Guidance is read when a run starts and added after the matching agent's instruction as "Operator guidance for the <agent> agent". It cannot change the schema, budgets or checks. The audit log records its length, never its text.

An approval request:

```json
{"approval_id":"…","run_id":"…","task_id":1,"calls":[{"tool_name":"calculator","arguments":{"expression":"17*23"},"network":false}],"status":"pending","created_at":"…","decided_at":null,"decided_by":null}
```

A run that needs approval pauses after choosing its tool calls and before running them. The wait does not count against the run's deadline, and it holds the run's model slot, so other runs get 409 until it ends. A rejection fails the run with `approval_rejected` (409). No decision within `ORCHIRAA_APPROVAL_TIMEOUT_SECONDS` fails it with `approval_expired` (408). Cancelling the run, or a backend restart, marks the request expired.
