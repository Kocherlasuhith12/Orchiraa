// Stands in for the backend. The objective text picks the scenario, so each test controls its own run.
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

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
let disconnects = 0;

createServer(async (request, response) => {
  response.setHeader("Access-Control-Allow-Origin", "*");
  response.setHeader("Access-Control-Allow-Headers", "Content-Type");
  if (request.method === "OPTIONS") return response.end();

  const json = (status, body) => {
    response.writeHead(status, { "Content-Type": "application/json" });
    response.end(JSON.stringify(body));
  };
  if (request.url === "/api/v1/system/status") {
    return json(200, { model: "mock:4b", provider_status: "available", model_status: "installed" });
  }
  if (request.url === "/api/v1/tools") {
    return json(200, { tools: [{ name: "calculator", available: true }, { name: "web_search", available: false }] });
  }
  if (request.url === "/disconnects") return json(200, { disconnects });

  let raw = "";
  for await (const chunk of request) raw += chunk;
  const { objective } = JSON.parse(raw);
  if (objective.includes("reject")) {
    return json(422, { error: { code: "invalid_request", message: "Supply an objective.", request_id: ID } });
  }

  let sequence = 0;
  let calls = 0;
  const send = (type, fields = {}) => {
    sequence += 1;
    const data = { type, sequence, execution_id: ID, timestamp: "2026-12-18T00:00:00Z", ...fields };
    response.write(`id: ${sequence}\nevent: ${type}\ndata: ${JSON.stringify(data)}\n\n`);
  };
  const step = async (agent_name, task_id, report = () => {}) => {
    send("step_started", { agent_name, task_id, model_calls: calls });
    await sleep(150);
    report();
    calls += 1;
    send("step_completed", { agent_name, task_id, duration_ms: 1500, model_calls: calls });
  };

  response.writeHead(200, { "Content-Type": "text/event-stream" });
  response.on("close", () => { if (!response.writableFinished) disconnects += 1; });
  send("run_started");
  await step("planner", undefined, () => send("plan", { plan: { objective, tasks: [
    { task_id: 1, title: "Add the numbers", instruction: "Add", completion_criteria: "The sum is reported" },
  ] } }));
  if (objective.includes("drop")) return response.destroy();
  response.write(": keep-alive\n\n");
  await step("supervisor", 1);
  await step("research_select", 1);
  if (objective.includes("hang")) return send("step_started", { agent_name: "executor", task_id: 1, model_calls: calls });
  await step("executor", 1, () => send("evidence", { task_id: 1, evidence: [evidence] }));
  await step("research_summarize", 1);
  await step("analyst", 1);
  await step("verification", 1, () => send("review", { task_id: 1, review: review("revision_required", ["State the sum."]) }));
  if (objective.includes("fail")) {
    send("step_started", { agent_name: "analyst", task_id: 1, model_calls: calls });
    send("run_failed", { error: { code: "workflow_revision_exhausted", message: "A task still requires revision.", request_id: ID } });
    return response.end();
  }
  await step("analyst", 1);
  await step("verification", 1, () => send("review", { task_id: 1, review: review("accepted", []) }));
  await step("report");
  await step("finalizer");
  send("run_completed", { result });
  response.end();
}).listen(8010, "127.0.0.1");
