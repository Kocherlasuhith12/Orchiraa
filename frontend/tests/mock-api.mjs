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

function createRun(objective, max_tasks) {
  const run = {
    summary: { run_id: randomUUID(), objective, max_tasks, status: "running",
      created_at: new Date().toISOString(), finished_at: null },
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
  if (FINAL[type]) run.summary.status = FINAL[type];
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
    report();
    calls += 1;
    send(run, "step_completed", { agent_name, task_id, duration_ms: 1500, model_calls: calls, token_usage: usage(calls) });
  };

  send(run, "run_started");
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
  await step("supervisor", 1);
  await step("research_select", 1);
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
  await step("report");
  await step("finalizer");
  send(run, "run_completed", { result: { ...result, token_usage: usage(calls) } });
}

createServer(async (request, response) => {
  // Credentialed requests need the exact origin, like the real backend's CORS settings.
  response.setHeader("Access-Control-Allow-Origin", request.headers.origin ?? "*");
  response.setHeader("Access-Control-Allow-Credentials", "true");
  response.setHeader("Access-Control-Allow-Headers", "Content-Type");
  response.setHeader("Access-Control-Allow-Methods", "GET, POST, DELETE");
  if (request.method === "OPTIONS") return response.end();

  const json = (status, body) => {
    response.writeHead(status, { "Content-Type": "application/json" });
    response.end(JSON.stringify(body));
  };
  const refuse = (status, code, message) => json(status, { error: { code, message, request_id: ID } });
  const url = new URL(request.url, "http://mock");
  let raw = "";
  for await (const chunk of request) raw += chunk;
  if (url.pathname === "/api/v1/session") {
    if (request.method === "DELETE") session = "";
    else if (JSON.parse(raw).token === "locked") return refuse(429, "too_many_attempts", "Too many wrong tokens. Wait before trying again.");
    else if (JSON.parse(raw).token !== TOKEN) return refuse(401, "invalid_token", "The access token is not correct.");
    else session = randomUUID();
    response.writeHead(204, { "Set-Cookie": `session=${session}; HttpOnly; SameSite=Strict; Path=/` });
    return response.end();
  }
  if (!session || !(request.headers.cookie ?? "").includes(`session=${session}`)) {
    return refuse(401, "authentication_required", "Sign in or send the API token.");
  }
  if (url.pathname === "/api/v1/system/status") {
    return json(200, { model: "mock:4b", provider_status: "available", model_status: "installed" });
  }
  if (url.pathname === "/api/v1/tools") {
    return json(200, { tools: [{ name: "calculator", available: true }, { name: "web_search", available: false }] });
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
    const { objective, max_tasks } = JSON.parse(raw);
    if (objective.includes("reject")) return refuse(422, "invalid_request", "Supply an objective.");
    if (objective.includes("busy")) return refuse(409, "run_limit_reached", "Another run is still active.");
    const run = createRun(objective, max_tasks);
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
