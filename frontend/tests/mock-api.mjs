// Stands in for the backend. The objective text picks the scenario, so each test controls its own run.
import { randomUUID } from "node:crypto";
import { createServer } from "node:http";

const ID = "11111111-2222-4333-8444-555555555555";
const evidence = {
  evidence_id: "e1", execution_id: ID, task_id: 1, tool_call_id: ID, source_type: "wikipedia_search",
  source_title: "Example article", source_url: "https://example.org/article",
  excerpt: "148 + 257 = 405 <img src=x onerror=alert(1)>", retrieved_at: "2026-12-18T00:00:00Z", content_hash: "x",
};
const review = (verdict, issues) => ({ task_id: 1, verdict, criteria_results: [], issues, limitations: [] });
const result = {
  duration_ms: 98000,
  final_report: {
    title: "The sum is 405", executive_summary: "Adding the numbers gives 405.",
    sections: [{ heading: "Sum", content: "The calculator returned 405.", evidence_ids: ["e1"] }],
    key_findings: ["The sum is 405."], conclusion: "The sum is 405.",
    limitations: ["One source"], review_limitations: ["One source"],
  },
};

// Running totals as the backend reports them: 1,200 input and 300 output tokens per model call.
const usage = (calls) => ({ input_tokens: calls * 1200, output_tokens: calls * 300, total_tokens: calls * 1500,
  reported_calls: calls, unreported_calls: 0 });

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const FINAL = { run_completed: "completed", run_failed: "failed", run_cancelled: "cancelled" };
const runs = new Map();
const documents = new Map();
const TOKEN = "mock-token-for-browser-tests-0123456789";
let session = "";
let me = null;
// One viewer exists from the start, like an account an admin made earlier.
const accounts = new Map([["v1", { user_id: "v1", username: "vera@example.com", password: "viewer-password", role: "viewer",
  disabled: false, created_at: "2026-12-18T00:00:00Z" }]]);
const audit = [];
const templates = new Map();
const tools = [
  { name: "calculator", description: "Evaluate a bounded arithmetic expression", ready: true, enabled: true, network: false,
    permission: "read_only", input_schema: { properties: { expression: { type: "string" } }, required: ["expression"] } },
  { name: "web_search", description: "Retrieve web search snippets", ready: false, enabled: true, network: true,
    permission: "read_only", input_schema: { properties: { query: { type: "string" } }, required: ["query"] } },
];
const approvals = new Map();
const waiting = new Map();
const AGENTS = [
  ["planner", "Planner", ["planner"]], ["supervisor", "Supervisor", ["supervisor"]],
  ["research", "Research", ["research_select", "executor", "research_summarize"]], ["analyst", "Analyst", ["analyst"]],
  ["verification", "Verification", ["verification"]], ["report", "Report", ["report", "finalizer"]],
].map(([name, title, steps]) => ({ name, title, description: `${title} agent.`, steps, guidance: "", updated_at: null, updated_by: null }));
const record = (event, target) => audit.push({ id: audit.length + 1, at: new Date().toISOString(), event,
  outcome: "success", actor: me?.username ?? "api-token", client: "127.0.0.1", request_id: ID, target, detail: null });

function createRun(objective, max_tasks, template) {
  const run = {
    template,
    summary: { run_id: randomUUID(), objective, max_tasks, status: "running",
      created_at: new Date().toISOString(), finished_at: null, template_id: template?.template_id ?? null,
      template_name: template?.name ?? null },
    events: [], readers: new Set(), connections: 0,
  };
  runs.set(run.summary.run_id, run);
  return run;
}

const write = (response, event) =>
  response.write(`id: ${event.sequence}\nevent: ${event.type}\ndata: ${JSON.stringify(event)}\n\n`);

function send(run, type, fields = {}) {
  if (run.summary.status !== "running") return;
  const event = { type, sequence: run.events.length + 1, execution_id: run.summary.run_id,
    timestamp: new Date().toISOString(), ...fields };
  run.events.push(event);
  if (FINAL[type]) {
    run.summary.status = FINAL[type];
    run.summary.finished_at = event.timestamp;
  }
  const tokens = fields.result?.token_usage ?? fields.token_usage;
  if (tokens) run.summary.token_usage = tokens;
  for (const reader of run.readers) {
    write(reader, event);
    if (FINAL[type]) reader.end();
  }
}

// The run does not depend on any reader, like the real backend.
async function play(run) {
  const { objective, run_id } = run.summary;
  let calls = 0;
  const step = async (agent_name, task_id, report = () => {}) => {
    send(run, "step_started", { agent_name, task_id, model_calls: calls });
    await sleep(150);
    await report();
    calls += 1;
    send(run, "step_completed", { agent_name, task_id, duration_ms: 1500, model_calls: calls, token_usage: usage(calls) });
  };

  // The page opens the monitor after starting a run. Waiting for it keeps each scenario's timing the same.
  for (let tries = 0; tries < 150 && run.readers.size === 0; tries += 1) await sleep(20);
  send(run, "run_started");
  if (/^\s*\d+\s*[-+*/]\s*\d+\s*$/.test(objective)) {
    // Plain arithmetic: the backend answers with the calculator alone, without model calls.
    send(run, "plan", { plan: { objective, tasks: [
      { task_id: 1, title: "Calculate", instruction: "Evaluate it with the calculator.", completion_criteria: "State the value." },
    ] } });
    send(run, "step_started", { agent_name: "executor", task_id: 1, model_calls: 0 });
    await sleep(150);
    send(run, "evidence", { task_id: 1, evidence: [evidence] });
    send(run, "step_completed", { agent_name: "executor", task_id: 1, duration_ms: 2, model_calls: 0, token_usage: usage(0) });
    return send(run, "run_completed", { result: { ...result, model_calls: 0, token_usage: usage(0) } });
  }
  await step("planner", undefined, () => send(run, "plan", { plan: { objective, tasks: [
    { task_id: 1, title: "Add the numbers", instruction: "Add", completion_criteria: "The sum is reported" },
  ] } }));
  if (objective.includes("expire")) {
    session = "";
    for (const reader of run.readers) reader.destroy();
  }
  if (objective.includes("drop")) {
    for (const reader of run.readers) reader.destroy();
    await sleep(300);
  }
  for (const reader of run.readers) reader.write(": keep-alive\n\n");
  // "Reload" holds the run at this step until the page reconnects, so the test never depends on a 150 ms window.
  await step("supervisor", 1, async () => {
    if (!objective.includes("Reload")) return;
    for (let tries = 0; tries < 500 && run.connections < 2; tries += 1) await sleep(20);
  });
  await step("research_select", 1);
  if (run.template && run.template.approval !== "none") {
    const approval = { approval_id: randomUUID(), run_id, task_id: 1, status: "pending", created_at: new Date().toISOString(),
      decided_at: null, decided_by: null, calls: [{ tool_name: "calculator", arguments: { expression: "148+257" }, network: false }] };
    approvals.set(approval.approval_id, approval);
    send(run, "approval_requested", { task_id: 1, approval });
    const decided = await new Promise((resolve) => waiting.set(approval.approval_id, resolve));
    send(run, "approval_decided", { task_id: 1, approval: decided });
    if (decided.status !== "approved") {
      return send(run, "run_failed", { error: { code: "approval_rejected", message: "An operator rejected the run's tool calls.", request_id: run_id } });
    }
  }
  if (objective.includes("hang")) return send(run, "step_started", { agent_name: "executor", task_id: 1, model_calls: calls });
  await step("executor", 1, () => send(run, "evidence", { task_id: 1, evidence: [evidence] }));
  await step("research_summarize", 1);
  await step("analyst", 1);
  await step("verification", 1, () => send(run, "review", { task_id: 1, review: review("revision_required", ["State the sum."]) }));
  if (objective.includes("fail")) {
    send(run, "step_started", { agent_name: "analyst", task_id: 1, model_calls: calls });
    return send(run, "run_failed", { error: { code: "workflow_revision_exhausted", message: "A task still requires revision.", request_id: run_id },
      token_usage: usage(calls + 1) });
  }
  await step("analyst", 1);
  await step("verification", 1, () => send(run, "review", { task_id: 1, review: review("accepted", []) }));
  if (objective.includes("stuck")) {
    // The second task fails after the first was accepted, so the failure carries what was found.
    send(run, "step_started", { agent_name: "research_select", task_id: 2, model_calls: calls });
    return send(run, "run_failed", { error: { code: "provider_timeout", message: "The model provider exceeded the time limit.", request_id: run_id },
      token_usage: usage(calls), partial: {
        plan: { objective, tasks: [
          { task_id: 1, title: "Add the numbers", instruction: "Add", completion_criteria: "The sum is reported" },
          { task_id: 2, title: "Check the sum", instruction: "Check", completion_criteria: "The check is reported" }] },
        findings: [{ task_id: 1, summary: "148 plus 257 is 405.", key_points: ["The sum is 405"],
          evidence_ids: [evidence.evidence_id], limitations: [], criteria_met: true }],
        evidence: [evidence] } });
  }
  await step("report");
  await step("finalizer");
  // A task the reviewer never accepted is published with its open issue as a caveat.
  const doubt = objective.includes("doubt") ? { final_report: { ...result.final_report, review_limitations: [
    "Not fully verified, the reviewer still questioned Add the numbers: The source is old"] } } : {};
  send(run, "run_completed", { result: { ...result, ...doubt, token_usage: usage(calls) } });
}

createServer(async (request, response) => {
  // Credentialed requests need the exact origin, like the real backend's CORS settings.
  response.setHeader("Access-Control-Allow-Origin", request.headers.origin ?? "*");
  response.setHeader("Access-Control-Allow-Credentials", "true");
  response.setHeader("Access-Control-Allow-Headers", "Content-Type");
  response.setHeader("Access-Control-Allow-Methods", "GET, POST, PUT, PATCH, DELETE");
  if (request.method === "OPTIONS") return response.end();

  const json = (status, body) => {
    response.writeHead(status, { "Content-Type": "application/json" });
    response.end(JSON.stringify(body));
  };
  const refuse = (status, code, message) => json(status, { error: { code, message, request_id: ID } });
  const url = new URL(request.url, "http://mock");
  let raw = "";
  for await (const chunk of request) raw += chunk;
  if (url.pathname === "/health") return json(200, { status: "ok", version: "0.14.0", registration: true });
  if (url.pathname === "/api/v1/register") {
    const body = JSON.parse(raw);
    const username = String(body.username ?? "").trim().toLowerCase();
    const password = body.password;
    if (!/^[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$/.test(username)) {
      return refuse(422, "invalid_request", "Enter a valid email address and a password of up to 256 characters.");
    }
    if (password.length < 8 || password.length > 100) return refuse(422, "weak_password", "Use a password of 8 to 100 characters that differs from the email address.");
    if ([...accounts.values()].some((item) => item.username === username)) {
      return refuse(409, "username_taken", "Another account already uses this email address.");
    }
    // The first account becomes an admin; later ones are operators, as in the backend's default.
    const role = accounts.size === 0 ? "admin" : "operator";
    const item = { user_id: randomUUID(), username, password, role, disabled: false, created_at: new Date().toISOString() };
    accounts.set(item.user_id, item);
    session = randomUUID();
    me = { kind: "user", user_id: item.user_id, username, role };
    response.writeHead(204, { "Set-Cookie": `session=${session}; HttpOnly; SameSite=Strict; Path=/` });
    return response.end();
  }
  if (url.pathname === "/api/v1/session") {
    const body = request.method === "POST" ? JSON.parse(raw) : {};
    if (request.method === "DELETE") session = "";
    else if (body.token === "locked") return refuse(429, "too_many_attempts", "Too many wrong tokens. Wait before trying again.");
    else if (body.username !== undefined) {
      const account = [...accounts.values()].find((item) => item.username === String(body.username).trim().toLowerCase());
      if (!account || account.password !== body.password || account.disabled) {
        return refuse(401, "invalid_credentials", "The email or password is not correct.");
      }
      session = randomUUID();
      me = { kind: "user", user_id: account.user_id, username: account.username, role: account.role };
    } else if (body.token !== TOKEN) return refuse(401, "invalid_token", "The access token is not correct.");
    else {
      session = randomUUID();
      me = { kind: "token", user_id: null, username: null, role: "admin" };
    }
    response.writeHead(204, { "Set-Cookie": `session=${session}; HttpOnly; SameSite=Strict; Path=/` });
    return response.end();
  }
  if (!session || !(request.headers.cookie ?? "").includes(`session=${session}`)) {
    return refuse(401, "authentication_required", "Sign in or send the API token.");
  }
  const forbidden = () => refuse(403, "forbidden", "Your role does not allow this action.");
  if (url.pathname === "/api/v1/me") return json(200, me);
  if (url.pathname === "/api/v1/session/revoke") {
    session = "";
    response.writeHead(204);
    return response.end();
  }
  if (url.pathname.startsWith("/api/v1/users") || url.pathname === "/api/v1/audit") {
    if (me.role !== "admin") return forbidden();
    if (url.pathname === "/api/v1/audit") return json(200, { events: audit.slice().reverse() });
    const id = url.pathname.split("/")[4];
    const shown = (item) => ({ ...item, password: undefined });
    if (request.method === "GET") return json(200, { users: [...accounts.values()].map(shown) });
    if (request.method === "POST") {
      const { username, password, role } = JSON.parse(raw);
      if (password.length < 8 || password.length > 100) return refuse(422, "weak_password", "Use a password of 8 to 100 characters that differs from the email address.");
      const item = { user_id: randomUUID(), username, password, role, disabled: false, created_at: new Date().toISOString() };
      accounts.set(item.user_id, item);
      record("user.created", item.user_id);
      return json(201, item);
    }
    const item = accounts.get(id);
    if (!item) return refuse(404, "user_not_found", "No account has this ID.");
    if (request.method === "DELETE") {
      accounts.delete(id);
      response.writeHead(204);
      return response.end();
    }
    Object.assign(item, JSON.parse(raw));
    record("user.updated", id);
    return json(200, item);
  }
  if (me.role === "viewer" && request.method !== "GET") return forbidden();
  if (url.pathname === "/api/v1/system/status") {
    return json(200, { provider: "ollama", model: "mock:4b", provider_status: "available", model_status: "installed" });
  }
  if (url.pathname.startsWith("/api/v1/tools")) {
    const shown = (tool) => ({ ...tool, ready: undefined, available: tool.ready && tool.enabled });
    if (request.method === "GET") return json(200, { tools: tools.map(shown) });
    if (me.role !== "admin") return forbidden();
    const tool = tools.find((item) => item.name === url.pathname.split("/")[4]);
    if (!tool) return refuse(404, "tool_not_found", "No research tool has this name.");
    tool.enabled = JSON.parse(raw).enabled;
    record("tool.switched", tool.name);
    return json(200, shown(tool));
  }
  if (url.pathname.startsWith("/api/v1/templates")) {
    const id = url.pathname.split("/")[4];
    if (request.method === "GET") return json(200, { templates: [...templates.values()] });
    // Templates are shared, so only an admin changes them.
    if (me.role !== "admin") return forbidden();
    if (request.method === "DELETE") {
      templates.delete(id);
      response.writeHead(204);
      return response.end();
    }
    const body = JSON.parse(raw);
    if ([...templates.values()].some((item) => item.name === body.name && item.template_id !== id)) {
      return refuse(409, "template_name_taken", "Another workflow template already uses this name.");
    }
    const now = new Date().toISOString();
    const item = { ...body, template_id: id ?? randomUUID(), created_at: templates.get(id)?.created_at ?? now, updated_at: now };
    templates.set(item.template_id, item);
    return json(id ? 200 : 201, item);
  }
  if (url.pathname.startsWith("/api/v1/agents")) {
    if (request.method === "GET") return json(200, { agents: AGENTS });
    if (me.role !== "admin") return forbidden();
    const agent = AGENTS.find((item) => item.name === url.pathname.split("/")[4]);
    Object.assign(agent, { guidance: JSON.parse(raw).guidance.trim(), updated_at: new Date().toISOString(),
      updated_by: me.username ?? "api-token" });
    return json(200, agent);
  }
  if (url.pathname.startsWith("/api/v1/approvals")) {
    if (request.method === "GET") {
      const status = url.searchParams.get("status");
      return json(200, { approvals: [...approvals.values()].filter((item) => !status || item.status === status).reverse() });
    }
    const item = approvals.get(url.pathname.split("/")[4]);
    if (item.status !== "pending") return refuse(409, "approval_not_pending", "This approval request was already decided.");
    Object.assign(item, { status: JSON.parse(raw).decision === "approve" ? "approved" : "rejected",
      decided_at: new Date().toISOString(), decided_by: me.username ?? "api-token" });
    waiting.get(item.approval_id)?.(item);
    return json(200, item);
  }

  if (url.pathname.startsWith("/api/v1/documents")) {
    const id = url.pathname.split("/")[4];
    if (request.method === "DELETE") {
      if (!documents.delete(id)) return refuse(404, "document_not_found", "No document has this ID.");
      response.writeHead(204);
      return response.end();
    }
    if (request.method === "POST") {
      const type = request.headers["content-type"];
      if (!raw.trim()) return refuse(422, "document_empty", "The document contains no text.");
      const item = { document_id: randomUUID(), kind: "upload", title: url.searchParams.get("title"), media_type: type,
        run_id: null, characters: raw.length, chunk_count: Math.ceil(raw.length / 1000), searchable: true,
        created_at: new Date().toISOString() };
      documents.set(item.document_id, item);
      return json(201, item);
    }
    return json(200, { enabled: true, embed_model: "mock-embed", documents: [...documents.values()].reverse() });
  }

  const [, , , , id, action] = url.pathname.split("/");
  if (!id && request.method === "GET") return json(200, { runs: [...runs.values()].map((run) => run.summary).reverse() });
  if (!id) {
    const { objective, max_tasks, template_id } = JSON.parse(raw);
    if (objective.includes("reject")) return refuse(422, "invalid_request", "Supply an objective.");
    if (objective.includes("busy")) {
      return refuse(409, "run_limit_reached", "The model is answering another question. Try again in a few minutes.");
    }
    if (objective.includes("quota")) {
      return refuse(429, "run_quota_reached", "You have used this hour's questions. Try again in 42 minutes.");
    }
    if (!tools.some((tool) => tool.ready && tool.enabled)) {
      return refuse(409, "no_tools_available", "Every research tool is off or needs setup. Turn one on in the Tool registry.");
    }
    const run = createRun(objective, max_tasks, templates.get(template_id));
    void play(run);
    return json(202, run.summary);
  }

  const run = runs.get(id);
  if (!run) return refuse(404, "run_not_found", "No saved run has this ID.");
  if (action === "cancel") {
    send(run, "run_cancelled");
    return json(200, run.summary);
  }
  if (action !== "events") return json(200, run.summary);

  run.connections += 1;
  if (run.summary.objective.includes("unreachable") && run.connections > 1) return response.destroy();
  response.writeHead(200, { "Content-Type": "text/event-stream" });
  for (const event of run.events.slice(Number(url.searchParams.get("after")))) write(response, event);
  if (run.summary.status !== "running") return response.end();
  run.readers.add(response);
  response.on("close", () => run.readers.delete(response));
  if (run.summary.objective.includes("unreachable")) setTimeout(() => response.destroy(), 100);
}).listen(8010, "127.0.0.1");
