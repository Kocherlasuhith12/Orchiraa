# Architecture decisions

## 013 · Request-scoped ownership and restart semantics

Phase 4 targets 0.4.0 on the verified 0.3.0 baseline at `53c6df059db3bd77a44aad49f948fa91819015a9`. Each research request owns its execution ID, workflow state, evidence collection, tool and model call counters, execution trace and resource budgets. Allocate mutable state per request. Use execution IDs for correlation only. Authentication and persistent accounts are outside this phase.

Keep workflow state bounded and in memory. An interrupted workflow cannot resume after application restart. Durable recovery, PostgreSQL, Redis, durable job queues and persistent LangGraph checkpoints are deferred.

## 014 · Application-owned evidence provenance

Application code creates each evidence record from a tool result. Record the evidence ID, execution ID, task ID, tool call ID, source type, source title, source URL when applicable, retrieved excerpt, retrieval timestamp and SHA-256 content hash. Resolve every cited ID against the current workflow's evidence collection. Model output may cite an existing ID but cannot register evidence. A hash supports integrity checks on captured content. Factual accuracy and source credibility require separate assessment.

## 015 · Read-only tool authorization

Register offline `calculator` and `datetime` tools, a `wikipedia_search` tool restricted to an explicitly allowed API endpoint, and a `web_search` provider abstraction. Web search stays disabled without a valid configured provider. Return only actual provider results. Implementation requires neither account creation nor a subscription purchase.

Before every invocation, application code validates the argument schema, checks authorization and enforces resource limits. Tools are read-only. Their interfaces exclude arbitrary URLs, shell commands, executable code, unrestricted filesystem access and private network destinations. Retrieved content is untrusted data throughout analysis and verification.

## 016 · Measured research integration gate

Preserve all verified 0.3.0 endpoints and tests. Exercise the first live research workflow with one task and bounded tool calls. Measure actual model dispatches, tool calls and durations. Verification remains mandatory. The Phase 3 live suite took 148.82 seconds, which provides a reference measurement for the existing routes.

## 018 · Request-scoped progress streaming

Phase 5 needs progress during runs that take minutes. A separate POST route streams server-sent events from the running request. The existing run routes are unchanged. Events are built from application state and carry only data the final response would expose. One connection owns one run, so closing it cancels the run and frees the local model. This keeps decision 013: no job store, lookup or replay. A detached run that survives a disconnect needs durable storage from Phase 6.

## 037 · Visitors see only their own work, within an hourly allowance

0.18.0. Before the public demo, a review showed that every account shared one workspace: anyone who signed up could read everyone's questions and reports, delete documents and templates, and recall other people's reports through run memory. The owner chose private work per visitor and a plain busy message over a queue.

Runs and documents now record their owner (schema 7), and accounts that are not administrators see only their own. Someone else's run or document answers as not found rather than forbidden, so its existence is not revealed. The document tools take the same scope, because they read stored text into a model's context. Templates and approval policies shape every run, so only administrators change them. Administrators keep the full view the owner needs to run the service.

One CPU-bound model serves everyone, so each visitor gets a few starts of model work an hour (`ORCHIRAA_VISITOR_RUNS_PER_HOUR`). It is counted in memory, like the sign-in guard: the direct model routes save nothing to count from, and a restart that resets it is rare and harmless. A busy model refuses with a clear message instead of queueing; a queue can come later if visitors need it.

## 036 · Agents know today's date, unaccepted findings are published as unverified, and qwen3:8b is the default

0.17.0. Asked for India's population in 2026, the planner rewrote the year as 2023 and the reviewer accepted 2021 data as current. The agents now receive the current UTC date and the years the objective names, and the reviewer asks for a revision when old data is presented as current.

That made the reviewer stricter, and a revision cannot fetch new evidence, so runs began to fail on wording the evidence could not change: with `qwen3:8b`, even "Canberra is the capital of Australia" ran out of revisions. A failed run shows the reader nothing, though the finding and its evidence exist. So the last open review no longer fails the run: the finding is published, its issues lead the reviewer's limitations as "Not fully verified", and the dashboard shows them above the answer. The reader judges with the reviewer's doubt in view, which fits the owner's rule that the product says what it does not know.

A local benchmark on this CPU-only PC (i5-1340P, 15.6 GB) compared the two models with the adapter's settings (JSON schema, temperature 0, thinking off). On 16 questions about short technical passages, 4 of them unanswerable, `qwen3:8b` answered all 16 correctly and copied all 12 supporting quotes exactly; `qwen3:4b` declined 11 answerable questions and copied no quote. Both produced valid JSON every time and declined all 4 unanswerable ones. `qwen3:8b` writes 6.2 tokens a second against 11.6 and needs 5.9 GB loaded against 3.2 GB. Accuracy is the product's aim, so `qwen3:8b` is the default; `qwen3:4b` remains a supported choice for slower machines.

## 035 · A run that cannot write its report publishes its checked findings

0.16.0. A live run on the CPU-only model ("what is the population of india") finished both tasks with accepted reviews, then failed after 6 minutes: the report call passed the 120-second limit every model call shares. All the checked work was thrown away and the owner saw only an error.

The report is the longest answer a run asks for, so it gets its own limit, `ORCHIRAA_RESEARCH_REPORT_TIMEOUT_SECONDS` (300), passed to the provider for that call only. If the report still fails, nothing is left to check: every task was already accepted. So the run completes and publishes the findings as the report, in the analyst's words, with a limitation saying so. This applies to every report failure except cancellation. The rules for published text still hold: links become `[link removed]`, and citations come only from the accepted findings. A failure earlier in the run still fails it, but `run_failed` now carries the accepted findings, so the dashboard shows what was done.

A run with no tool to call cannot produce evidence, and before this it failed only after the planner's call, with an unclear error. It is now refused before it starts, with `no_tools_available` (409) and a pointer to the Tool registry.

## 034 · Public access through Cloudflare Tunnel and one proxy

Phase 11. The owner chose Cloudflare Tunnel and sign-up as operators. The model stays on this PC's CPU, so the PC remains the server: a cloud host would need a costly machine for the model, and a tunnel needs no open router port.

A Caddy proxy becomes the single address: `/api`, `/health` and the docs go to the backend, other paths to the dashboard. The page calls the API on its own origin, so the cookie, CSP and CORS need no public names, and the server-sent event stream passes through unbuffered. cloudflared connects to the proxy only. A named tunnel gives a fixed address; a quick tunnel gives a random trycloudflare.com one for trials.

Behind a proxy every request would come from one address and share one rate limit and one sign-in lockout. The proxy therefore sends one address per request, taken from `Cf-Connecting-Ip`, which Cloudflare sets and visitors cannot; a visitor's own `X-Forwarded-For` is never used, since Cloudflare passes it through. Uvicorn trusts the forwarded headers, which only this PC can send by reaching port 8000 directly. The proxy checks the host name against `ORCHIRAA_PUBLIC_HOST` and sends `localhost` on to the backend, whose own host check stays for direct use. The forwarded scheme makes the session cookie Secure and adds HSTS over HTTPS.

Operators may start runs once signed up. The model slot already lets one run use the model and refuses others as busy, so strangers can wait in line but not overload the PC. `ORCHIRAA_REGISTRATION_ROLE=viewer` remains one setting away.

## 033 · Administrators switch research tools off

0.15.0. The owner found the tool registry read-only and asked for real switches. Tools stay registered in code (decision 015); an administrator can only take one away. A switched-off tool is unavailable in the catalog and in every run that starts later, through the direct routes and saved runs alike, so a template naming it gets it as unavailable rather than failing. Runs already going keep the registry they started with. The setting lives in SQLite (schema version 6), with no row meaning on, and each change is audited. Turning a tool on cannot make it available without its configuration, so the dashboard shows "Needs setup" for that case.

## 032 · Skip model calls that decide nothing

0.14.0. The owner saw a run answer "add 2 + 3" with 7 model calls and 1,819 tokens, and asked that simple questions skip the full workflow.

Only arithmetic skips it. An objective that is nothing but an expression, with a few lead words such as "what is", goes straight to the calculator: no model calls, the same response shape and real evidence. Any other wording runs the full workflow, so a wrong guess costs a few calls and never drops a question's review. A model that judged which questions are simple would spend a call to save calls, and its mistakes would skip the review on questions that need it. The report's limitation and the empty `verification_results` say that nothing reviewed the answer; the calculator's result needs no review. The shortcut respects the template's tools and approval rule, and `ORCHIRAA_RESEARCH_QUICK_ANSWERS=false` turns it off.

The supervisor also stops asking the model to choose when one task is pending. That saves a call on every run, and the most on one-task runs, without changing what any run does.

## 031 · Email sign-up, first account is admin

0.13.0. The owner asked to create an account with an email and password, then sign in with the same two. The `username` field of the API now holds an email address for new accounts, so the database, sessions and audit keep their shape and no migration is needed. Accounts made earlier keep their plain usernames and still sign in.

Sign-up is on by default, because Orchiraa runs on one PC and needs no shared token to get started. The first account becomes an admin, so a fresh install needs no token to manage itself. The check and the insert run with no await between them, so two sign-ups cannot both be first. Later accounts get `ORCHIRAA_REGISTRATION_ROLE`, operator by default: they run research and approve tool calls but cannot manage accounts, templates or agent guidance. Before a public deployment, set it to viewer or turn sign-up off, and create the admin account before the server is reachable.

Emails are checked by pattern only. Nothing confirms that the person owns the address, because Orchiraa sends no mail.

## 030 · Workflow templates, agent guidance and approvals

The owner's product blueprint asked for a workflow builder, an agent studio and a human approval center. Each configures the one research graph rather than adding new graphs. A template chooses the tools, the task limit, the revision allowance and an approval rule; the graph's order and its checks stay fixed, so every template keeps the evidence and verification guarantees. Guidance is text an admin adds after an agent's instruction. It cannot replace the instruction, the schema or the validation, and only admins set it because it reaches every later run.

Approval pauses a run between tool selection and execution, which is the only point where a run acts outside the model. The request is saved with the run's events, so a page can rejoin it. The run keeps its model slot while it waits: with one local model, releasing it would let another run start and then compete for the same model. Waiting does not use the run's deadline, and a separate approval time limit ends an abandoned wait. A restart expires pending requests, because their runs are interrupted anyway.

Self sign-up is off by default and creates viewers only, so it cannot grant the right to start runs. Every attempt counts against the sign-in limit, so one client cannot create accounts in bulk. Schema version 5.

## 029 · Accounts, roles and revocable sessions

The owner chose accounts with roles, which reverses the "no accounts" part of decision 020. The API token stays: scripts and the deploy checks use it, and it acts as an admin without an account, so a lost admin password can never lock the owner out.

Three roles, each including the last: viewer reads, operator runs research and manages documents, admin manages accounts and reads the audit log. Every route names its least role through a dependency, and a test walks the routers to fail on a route without one. The boundary only finds who is calling. Runs and documents stay shared, not owned per account: one machine, one team.

Sessions moved to the server. The signed-expiry cookie of 020 could not be ended before it expired; a random value stored as a SHA-256 hash can be. Sign-out, "sign out everywhere", a disabled account, a role change and a password change all end sessions at once. Passwords use scrypt from the standard library, so no new dependency. An unknown username still runs one scrypt check, so timing does not reveal which names exist.

The audit log lives in the run database, capped at `ORCHIRAA_AUDIT_MAX_EVENTS`, and follows the logging rule: metadata only. API docs follow `ORCHIRAA_ENVIRONMENT`: open in development, off in production, with `admin` as an option; compose sets production. Security headers come from the boundary for the API and from `next.config.ts` for the dashboard. Next.js inlines its startup scripts, so the dashboard's CSP needs `'unsafe-inline'` for scripts; a nonce-based policy would need dynamic rendering. CI audits the Python lock file and npm packages on every push.

## 028 · Documents and run memory as read-only research tools

The owner chose uploaded documents, embeddings from the configured provider stored in the existing SQLite file, recall of earlier saved runs as memory, and retrieval as tools rather than text added to every prompt.

Vectors live in schema version 3 of the run database, next to the runs, because the database holds an exclusive lock and one file is one backup. Search is a brute-force dot product over unit vectors in a worker thread. At the default cap of 4,000 passages that needs no vector extension or separate service; a larger store would. Embeddings come from the provider's own server through the same client, so documents stay on the machine. Documents keep the name of the model that embedded them and are only searched with that model, because vectors from different models do not compare.

Retrieval as tools keeps decision 014: the application creates each evidence record, the model can only cite it, and the verifier checks it. A prompt-injection attempt in a document reaches the model as untrusted excerpt text, like a Wikipedia introduction. Memory indexes only the published report of a completed saved run, not its evidence, and it is still model output, so it is cited as such. Uploads are never removed to make space; the oldest memories are. Uploads hold a model slot, because embedding competes with generation for the local model.

## 027 · OpenTelemetry traces to a local collector

The owner chose traces that are off by default, with an optional Jaeger container. Traces export over OTLP/HTTP only when `ORCHIRAA_OTEL_ENDPOINT` is set, and that endpoint must be loopback, `host.docker.internal` or the compose service `jaeger`, like the model servers. The HTTP exporter avoids a gRPC dependency.

FastAPI 0.168 already opens a server span per request, named by route template, once an SDK provider exists. Orchiraa adds the request ID to that span and does not open its own. Model calls are spans in the metering wrapper, so every adapter and workflow is covered in one place. Tools and research steps get spans, and a background research run starts its own trace linked to the request that started it, because it outlives that request.

Spans follow the logging rule: IDs, names, statuses, durations and measured token counts only. Exceptions are not recorded, because their messages can contain upstream text; a span carries an error code instead. Tests capture spans in memory and assert that no objective, result or tool argument reaches them. A live check against Jaeger found the run's 22 spans and no content. Metrics are not exported: Jaeger stores traces only, and the token counts already travel on spans and in the API.

## 026 · OpenAI-compatible local servers as the second provider

The owner chose an adapter for the OpenAI chat completions API, selected at startup. One adapter covers LM Studio, llama.cpp's server, vLLM, LocalAI and Ollama's own `/v1`. Destinations stay loopback or `host.docker.internal`, so prompts still never leave the machine. Per-request switching was declined: it would widen the API and the dashboard for a single operator.

Structured steps use `response_format` with a strict JSON schema and temperature 0, the counterpart of Ollama's `format`. The same output rules apply: blank content or inline thinking tags fail as `provider_failure`, and a 404 maps to `model_missing`. Thinking has no standard on switch, so `ORCHIRAA_THINKING_MODE=on` is refused for this provider, and `off` sends `reasoning_effort: "none"`. That value is sent only when configured, because some servers reject it. A live run through Ollama's `/v1` showed why: with thinking left on, the first planning call spent its budget thinking and failed; with it off, a full research run completed.

## 025 · Measured token accounting

The owner chose token totals in responses and in saved runs. Adapters pass on the counts the provider reports, and a per-execution meter wraps the provider to add them up. A call that lacks either count, or has a malformed one, is counted as unreported instead of guessed, following the rule to report only metadata a provider supplied. Malformed counts never fail a generation.

Saved runs store the latest running total in a new `token_usage` column, so failed, cancelled and interrupted runs keep what they used. That raised the database schema to version 2. A version 1 database migrates in place at startup, and its old runs keep `null`, because their use was never measured. A 0.8.0 backend refuses a version 2 database, so a rollback past 0.9.0 needs the deploy's backup restored with `restore.ps1 -To`. The drill in PROGRESS tested exactly that.

## 024 · Deployment to this PC with a tested rollback

The owner chose this PC as the deployment target, images built locally and tagged by commit, and a database backup before each deploy. No registry, cloud account or remote host is involved. Three PowerShell scripts in `infrastructure` deploy, roll back and restore. Windows PowerShell 5.1 is the documented shell, so the scripts need nothing else installed.

A deploy stops the old version before it starts the new one. The run store holds an exclusive SQLite lock, so two backends cannot share the file, and a consistent backup needs the backend stopped. The downtime is the restart, about 15 seconds. A deploy refuses while runs are active, because stopping the backend ends them as interrupted.

Rollback switches code, not data. Restoring the backup on every rollback would silently delete runs saved after the deploy. The schema version check in `RunStore` makes an older backend refuse a newer database at startup, so the rollback checks catch that case, and the operator then restores the backup on purpose. 0.9.0 raised the schema to version 2 (decision 025). `restore.ps1 -To` was added then, because restoring without starting the older version let the newer one upgrade the restored file again.

The checks after a start go beyond container health: tags, authentication, an authenticated database read and the dashboard. The token stays inside the backend container; the scripts run the authenticated check there and never read `.env`. The backup helper runs as the backend's user, without network, and refuses to run if the data volume is missing, because Docker would otherwise create an empty one and back up nothing. The volume name is fixed in compose for the same reason.

## 023 · Containers with Ollama on the host

The owner chose Docker Desktop, Debian slim base images, Ollama on the host, and two images for the backend and dashboard under one compose file. Ollama stays outside Docker, so the 2.5 GB model is not downloaded twice and GPU access needs no container setup. The backend reaches it at `host.docker.internal`. The Ollama URL check previously accepted loopback names only. It now also accepts that exact name, which container runtimes map to this machine. Other names, suffixes and credentials in the URL are still refused. Outside a container the name does not resolve, so the check stays as strict for local runs.

Uvicorn listens on 0.0.0.0 inside the container, and compose publishes both ports on 127.0.0.1 only. Requests arrive from Docker's gateway address, so rate limits and sign-in lockouts treat all local browsers as one client, as before. The SQLite file lives in a named volume, not a bind mount, because the run store's exclusive lock and SQLite's file locking work reliably on the Linux volume. Containers run as non-root on a read-only root file system, drop all capabilities and forbid privilege escalation. Base images are pinned by digest. Next.js builds its standalone output only when `NEXT_OUTPUT=standalone` is set, so the browser tests keep using `next start`. The version stays 0.8.0, because the HTTP API is unchanged.

CI builds both images and starts them with the same hardening, so a broken Dockerfile fails the push. Images are not published to a registry. Deployment and rollback remain separate work.

## 022 · GitHub Actions for the offline checks

CI runs the same commands as a developer: the offline backend suite with `pip check`, then the dashboard's typecheck, lint and browser tests. The backend runs on Windows, the documented platform, and on Linux to catch code tied to Windows. The lock file is a Windows snapshot; on Linux it acts as constraints, so Windows-only packages such as colorama are skipped. Live Ollama and external search tests stay off, so CI needs no secrets or network beyond package downloads.

The workflow has only read access to the repository and does not keep the checkout token. Third-party Actions are pinned to commit hashes, with the tag in a comment, so a moved tag cannot change what runs. Browser traces upload only when a test fails.

## 021 · In-memory limits per client address

Three limits protect the backend. A token bucket allows 120 requests per minute per client, with bursts. Five wrong tokens in 15 minutes lock that client out of all token checks, including a correct token, so guessing gains nothing; a lockout that still accepted the right token would not slow a guesser down. An existing session cookie keeps working, so a local attacker can block new sign-ins but cannot sign the owner out. A Bearer header decides authentication on its own, so a session cookie cannot hide wrong guesses.

Model routes and saved runs now share one counter of model work, default one. Before 0.8.0 the five direct model routes had no concurrency limit, and parallel calls only queued inside Ollama until they timed out. The stream route takes its slot before responding and returns it when the response ends, even if the stream never started. The setting was renamed from ORCHIRAA_RUNS_MAX_ACTIVE to ORCHIRAA_MODEL_MAX_ACTIVE because it now covers more than saved runs.

Counters live in memory and key on the client IP. That suits one local backend. Behind a proxy every client shares one address, and several backends would need a shared store such as Redis. Both are deployment work for later. Each table holds at most 10,000 clients and drops idle entries when full.

## 020 · One owner token with a browser session

Saved runs made the API worth protecting. The owner chose a single access token over user accounts. Orchiraa has one operator on one machine, and accounts would add password storage, sign-up and per-user run ownership with no second user to serve.

The token lives in `.env` and the backend refuses to start without one. Scripts send it as a Bearer header. The dashboard exchanges it once for a session cookie that page scripts cannot read, so injected script could not steal the token. The cookie value is an expiry plus an HMAC of that expiry keyed by the token. This needs no session table, survives restarts and ends when the token changes. Sign-out clears the cookie in that browser only; a copied cookie stays valid until it expires.

SameSite=Strict keeps other sites from sending the cookie. Write routes also need JSON, which forces a CORS preflight, and CORS allows only listed origins. A Host header allowlist blocks DNS rebinding, where a hostile site points its own name at 127.0.0.1. The request boundary checks host and credentials before it reads a body, so unauthenticated requests cost little. Comparisons use constant time. Tokens are never logged.

## 019 · Saved runs in SQLite

Phase 6 starts with saved runs, so a reload or a dropped connection no longer loses work. The owner chose SQLite over PostgreSQL: it ships with Python, needs no server and adds no dependency. PostgreSQL and Docker were not installed on the development machine at the time; Docker Desktop arrived with decision 023. One class, `RunStore`, holds all SQL, so PostgreSQL can replace it without touching routes or the workflow.

A new route family runs research as a background task that outlives its HTTP request. Clients replay saved events after a sequence number, then follow live ones. Cancel is an explicit request. This replaces decision 018 for the dashboard. The 0.5.0 stream route keeps its documented behavior, so existing clients are unaffected.

The store calls SQLite synchronously on the event loop. Each write is one small transaction in WAL mode with normal synchronization, so it does not wait for a disk flush. Synchronous calls also keep each write atomic with respect to the loop: a reader takes its wake-up signal, then reads, and cannot miss an event saved in between. The file is opened with an exclusive lock. A second backend on the same file fails at startup, instead of marking the first backend's active runs as interrupted.

At most one run is active by default, because runs share one local model. A run left as running by a crash is marked interrupted at the next start. There is no resume: replaying a half-finished graph would repeat model and tool calls. The newest 100 finished runs are kept. The database holds objectives, reports and evidence as plain text, and the API has no authentication yet.

## 017 · Greedy decoding for constrained JSON

The Ollama adapter sends temperature 0 whenever it sends a JSON schema. This covers the sequential, supervised and research routes. The single-agent route keeps the model's own sampling defaults. Under the installed qwen3:4b default of 0.6, sampled JSON sometimes corrupted copied values, such as "17 and 2: 391" for "17 and 23". A corrupted completion criterion cannot be repaired by the analyst, so the run exhausted its revisions. Greedy decoding reduces this variation. It does not guarantee accurate model text. Measurements are in PROGRESS.

## 011 · Model-proposed routing under deterministic authorization

Expose supervision on a separate route. Preserve the Phase 2 service for predictable sequential analysis. Treat the objective, findings and feedback as data. Use strict records, schema-constrained Ollama generation and independent action/target validation. An invalid recommendation fails closed. Fixed action names map to graph edges. Model text never selects a Python callable.

## 012 · Reserve the cost of all permitted revisions

For N tasks the minimum is 3 + 4N calls. The fixed three cover planning, selecting the final report and generating it. Each task adds a routing decision for analysis, analysis, a routing decision for verification and verification. Each revision repeats four calls. With R revisions allowed per task the worst case is 3 + 4N(1 + R) calls and one more step for finalization. A plan is admitted only if both ceilings cover that worst case. The service may reject a plan that could have finished without revision. This ensures the mandatory final stages still fit if every allowed revision is used.

The default of 27 calls supports three tasks with one revision each. The proposed 24 would reject that plan. The 32-step ceiling accommodates its 28 steps. A 600-second wall-clock deadline and the independent per-call deadline still apply. Context caps cover prompts and schemas together. Required context that cannot fit returns a controlled error. The trace contains at most one event per step. No package was added for supervision.

## 009 · Sequential LangGraph state for 0.2.0

Compile one small graph per execution to isolate provider bindings, progress counters and failure telemetry. Plan once and visit the same analyst node for each task. Derive the step ceiling from the task cap. Check the entire remaining budget before analyst dispatch. A deterministic finalizer avoids an additional generation and can enforce exact ordered coverage.

## 010 · Validate at both sides of generation

Keep the original provider protocol. An optional structured method accepts a JSON schema, while text-only providers receive the schema as part of the prompt. Accept a single raw JSON document. Pydantic validates fields, types and lengths. Application checks bind the returned objective and task ID to the request. Prompt and schema share one character budget, and prior summaries are optional. Only final answer text is parsed.

For constrained JSON in auto mode the Ollama adapter requests thinking off. Local tests found that a thinking-enabled call could spend its budget before emitting final JSON. Explicit on remains available. Single-agent auto behavior stays compatible. No automatic retries consume hidden calls. The LangSmith dependency is used locally to disable tracing during graph execution.

## 001 · A single request completes one execution

FastAPI accepts a typed objective and awaits a service method. Its generated OpenAPI schema lets a future frontend use the same contract as the tests. An asynchronous endpoint can yield while Ollama computes. A queue would add durability and polling, along with another service to operate. Revisit when runs need to survive client disconnects.

## 002 · A small provider contract

The execution service depends on two asynchronous operations, generation and model availability. An Ollama adapter owns HTTP paths and payloads. A shared HTTPX client lives from application startup to shutdown. A vendor SDK would save some mapping code but expose provider-specific types. Add adapters when a second provider has a real use case.

## 003 · Explicit local configuration

The root .env selects the model. An absent or blank model fails startup so a configuration mistake is visible before inference. Ollama defaults to loopback. Exact browser origins may be enabled individually. Phase 1 accepts objectives as text and returns text. It has no tool executor.

## 004 · Measured runs and bounded requests

Generate a UUID per request. A completed run returns that UUID and elapsed service time from a monotonic clock. Read the serving model from the provider response. Count incoming bytes before JSON parsing and apply separate upload and provider deadlines. Return stable errors, keeping prompts and upstream response bodies out of application logs.

## 005 · Introduce graph execution when there are graph edges

One agent needs one service call. Installing LangGraph now would add dependencies without exercising graph state, routing or recovery. Phase 2 will evaluate a two-step workflow against the existing execution contract.

## 006 · Repository boundaries

Keep application code in backend/app and build it as a Python package. Keep a resolved dependency snapshot for Python 3.11 on Windows. Empty reserved directories contain tracking markers so a fresh clone exposes ownership in the IDE. No distribution license was selected by the owner; LICENSE records that decision without granting redistribution rights.

## 007 · Scope shared dotenv files to Orchiraa

Use pydantic-settings' prefix filtering before validating dotenv entries. This lets other applications keep variables in the root file and preserves typo detection for Orchiraa's own dotenv keys. The package minimum matches the verified implementation. The public request model continues to forbid extra input.

## 008 · Keep generation policy in operator configuration

Send a validated token budget to the adapter. Retain the existing timeout for generation and status probes so existing installations keep their timing behavior. An explicit thinking mode sends a boolean only when selected. For the original single-agent path, auto omits the field, which preserves model-specific defaults and compatibility with models that lack this control. The installed Qwen tag advertises thinking enabled by default. Operators can inspect capabilities with Ollama's model-show endpoint. [Ollama thinking controls](https://docs.ollama.com/capabilities/thinking)

Only final content is eligible for the public response. An empty final or inline thinking delimiter fails the generation. This can reject an answer that quotes a literal delimiter. The service performs one provider call per objective, including when the model exhausts its token budget.
