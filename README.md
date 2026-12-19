# Orchiraa

[![CI](https://github.com/Kocherlasuhith12/Orchiraa/actions/workflows/ci.yml/badge.svg)](https://github.com/Kocherlasuhith12/Orchiraa/actions/workflows/ci.yml)

**Multiple Agents. One Intelligence.**

Orchiraa 0.18.0 keeps each account's runs and documents private: only their owner and administrators see them, only administrators change templates, and `ORCHIRAA_VISITOR_RUNS_PER_HOUR` gives each visitor a few questions an hour on a shared public demo. 0.17.0 tells its agents today's date and keeps the years a question names, and a finding the reviewer never accepts is published with a "not fully verified" warning instead of failing the run. The default model is now qwen3:8b, which answered 16 of 16 document questions with exact quotes in a local benchmark, against 5 of 16 for qwen3:4b. 0.16.0 gives the final report a longer time limit and, when the model still cannot write it, publishes the checked findings instead of failing. A failed run keeps the tasks it finished, and a run with every tool off is refused with a clear message. 0.15.0 lets an administrator switch research tools off and on, and uploads a document straight from the dashboard's ask box. 0.14.0 answers plain arithmetic with the calculator and no model calls, and skips the supervisor's call when one task is left. 0.13.0 added accounts made from an email and password; the first account becomes the admin. 0.12.0 added a fifteen-screen dashboard with a workflow builder, an agent studio and human approval of tool calls. 0.11.0 added accounts with viewer, operator and admin roles, revocable sessions and an audit log. It lets research cite documents you upload and recall the reports of earlier runs. It runs on Ollama or any local server with the OpenAI chat completions API, reports the tokens each run used as the provider measured them, and can send OpenTelemetry traces to a local Jaeger. It requires an access token and limits request rates, token guesses and concurrent model work. It saves research runs, so a dashboard reload or a lost connection no longer stops them. It runs research, supervised, sequential and single-agent workflows. It combines local inference with read-only tools and returns the captured evidence alongside the report.

![Inside an evidence-backed run: plan, collect, check and finish, from the objective to the published report](docs/orchiraa-research-flow.png)

## Start from the folder open in Antigravity

Use **PowerShell in the repository root**. The backend reads `.env` from the working directory. Use Python 3.11. The commands use the virtual environment's executable directly and work without PowerShell activation.

```powershell
python --version
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -c backend/requirements-win-py311.lock -e './backend[test]'
if (!(Test-Path .env)) { Copy-Item .env.example .env }
if (!(Select-String -Quiet '^ORCHIRAA_API_TOKEN=' .env)) {
  Add-Content .env "ORCHIRAA_API_TOKEN=$(.\.venv\Scripts\python.exe -c 'import secrets; print(secrets.token_urlsafe(32))')"
}
```

With the prepared workspace, start at the next block. For a fresh Ollama setup, start the Ollama Windows app, then run `ollama pull qwen3:8b` once if the model is missing (about 5 GB; `qwen3:4b` is half the size and twice as fast, but far less accurate). If PowerShell cannot find the CLI, use `& "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe" list` and substitute `pull qwen3:8b` for `list` when required. The backend talks to the HTTP server, so the CLI's PATH entry is optional.

```powershell
(Invoke-RestMethod http://127.0.0.1:11434/api/tags).models.name
.\.venv\Scripts\python.exe -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000 --no-access-log
```

Open the interactive API at [localhost on port 8000](http://127.0.0.1:8000/docs). Use a second PowerShell terminal for requests. Ctrl+C in the server terminal shuts down the backend.

```powershell
$api = 'http://127.0.0.1:8000'
$token = (Select-String '^ORCHIRAA_API_TOKEN=(.+)$' .env).Matches[0].Groups[1].Value.Trim()
$PSDefaultParameterValues['Invoke-RestMethod:Headers'] = @{ Authorization = "Bearer $token" }
Invoke-RestMethod "$api/health"
Invoke-RestMethod "$api/api/v1/system/status"
$body = @{ objective = 'Explain multi-agent AI systems in two sentences.' } | ConvertTo-Json
Invoke-RestMethod "$api/api/v1/agents/run" -Method Post -ContentType 'application/json' -Body $body
```

Every route except `/health` and the interactive docs needs the token. The second and third lines above read it from `.env` and add it to every `Invoke-RestMethod` call in that terminal. In the interactive docs, select **Authorize** and paste the token. The backend refuses to start without a token, and it answers only to the host names in `ORCHIRAA_ALLOWED_HOSTS`.

Each client may send 120 requests a minute. Five wrong tokens in 15 minutes lock that client out of token checks for the rest of the period; an existing dashboard session keeps working. Only one model task runs at a time, whether a saved run or a direct workflow request; others get 409 `run_limit_reached`. Limits reset when the backend restarts.

The first model call may spend time loading weights. If status shows `missing`, compare the configured tag with the installed list. If it shows `unavailable`, start Ollama and check its loopback port. A missing model setting fails application startup. Restart the backend after editing configuration.

## Run the sequential workflow

```powershell
$body = @{ objective = 'Explain the purpose of AI agents.'; max_tasks = 1 } | ConvertTo-Json
Invoke-RestMethod "$api/api/v1/workflows/run" -Method Post -ContentType 'application/json' -Body $body | ConvertTo-Json -Depth 10
```

The planner proposes tasks. The analyst handles them in order. A deterministic finalizer checks the recorded work before returning a completed response. Findings draw on model knowledge. [Workflow walkthrough](docs/ARCHITECTURE.md) · [Live results](docs/PROGRESS.md)

## Run the supervised workflow

```powershell
$body = @{objective='Explain why structured outputs are useful in AI systems.'; max_tasks=1} | ConvertTo-Json
Invoke-RestMethod "$api/api/v1/workflows/supervised/run" -Method Post -ContentType 'application/json' -Body $body | ConvertTo-Json -Depth 12
```

The response includes the plan, accepted findings, review history, report and a timed trace. Both generation and verification use the local model. A reviewer can request changes to a particular task. Application code checks eligibility and budgets on every dispatch. [Supervised examples and timings](docs/PROGRESS.md)

| Supervised setting | Default | Accepted range |
| --- | ---: | --- |
| ORCHIRAA_SUPERVISOR_MAX_TASKS | 3 | 1–8 |
| ORCHIRAA_SUPERVISOR_MAX_MODEL_CALLS | 27 | 1–128 |
| ORCHIRAA_SUPERVISOR_MAX_STEPS | 32 | 1–129 |
| ORCHIRAA_SUPERVISOR_MAX_REVISIONS_PER_TASK | 1 | 0–3 |
| ORCHIRAA_SUPERVISOR_TIMEOUT_SECONDS | 600 | Greater than zero through 1800 |
| ORCHIRAA_SUPERVISOR_MAX_CONTEXT_CHARS | 16000 | 2048–64000 including the schema |

The existing per-call deadline and token limit also apply. If the validated plan cannot fit its worst-case revision allowance, the service returns a budget error before dispatching an analyst. Separate settings preserve the sequential endpoint's behavior.

## Open the dashboard

You need Node.js 20.9 or later and a running Ollama. Start the backend from the repository root. The first line lets the dashboard call it.

```powershell
$env:ORCHIRAA_CORS_ORIGINS = '["http://localhost:3000","http://127.0.0.1:3000"]'
.\.venv\Scripts\python.exe -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000 --no-access-log --timeout-graceful-shutdown 5
```

The last option lets Ctrl+C stop the backend within 5 seconds while a dashboard is connected. Without it, the backend waits for open progress streams to close.

In a second terminal, start the dashboard and open http://127.0.0.1:3000. The first page introduces Orchiraa; **Open the dashboard** leads to sign-in.

```powershell
cd frontend
npm ci
npm run dev
```

The dashboard first asks for the access token, the `ORCHIRAA_API_TOKEN` value in `.env`. It keeps a session cookie for 12 hours, so a reload does not ask again. Use the same host name for the dashboard and the backend, both `127.0.0.1` or both `localhost`, because the cookie belongs to one host name.

Start runs in **Playground** and follow them in **Live monitor**. Runs continue when you close or reload the page. The address holds the open run, and **History** lists earlier ones. **Evidence** and **Reports** show a run's sources and its cited report, which downloads as Markdown or prints to PDF. Cancel stops a run. A backend restart marks its active run as interrupted. See [frontend/README.md](frontend/README.md) for every screen and the tests.

**Workflow builder** saves templates that choose a run's tools, task limit, revisions and approval rule. A template with an approval rule pauses its runs before their tool calls until an operator approves them in **Approvals** or on the live monitor. Rejecting fails the run. **Agent studio** lets admins add standing guidance to each of the six agents.

Saved runs live in `data/orchiraa.db`, which Git ignores. It holds objectives, reports and evidence as plain text. Delete it while the backend is stopped to clear all saved runs. Only one backend can use the file at a time.

## Run a research workflow

```powershell
Invoke-RestMethod "$api/api/v1/tools"
$body = @{ objective = 'Use the calculator to multiply 17 by 23 and report the product.'; max_tasks = 1 } | ConvertTo-Json
Invoke-RestMethod "$api/api/v1/workflows/research/run" -Method Post -ContentType 'application/json' -Body $body | ConvertTo-Json -Depth 14
```

Calculator and datetime execute locally. Windows uses the pinned IANA tzdata package. Wikipedia queries use English Wikipedia. To enable Brave search, set `ORCHIRAA_SEARCH_PROVIDER=brave` and supply `ORCHIRAA_BRAVE_API_KEY` through your process environment or private dotenv file. Availability indicates local configuration. The provider checks credential validity on invocation. See [.env.example](.env.example) for all research budget defaults and [the research design](docs/ARCHITECTURE.md#research-workflow) for their relationship.

## Run in Docker

The containers replace the two PowerShell windows. Ollama keeps running on this machine. Install Docker Desktop, keep the token in `.env`, stop any backend or dashboard already using ports 8000 and 3000, then run from the root:

```powershell
docker compose up --build -d
docker compose ps        # both services report (healthy)
docker compose logs -f backend
docker compose down      # stops both, keeps saved runs
```

Open http://localhost:3000 and sign in with the token. Port 3000 is a small Caddy proxy ([infrastructure/Caddyfile](infrastructure/Caddyfile)): `/api`, `/health` and the API docs go to the backend, everything else to the dashboard, so the page needs one address. Port 8000 still reaches the backend directly for scripts. Both listen on 127.0.0.1 only. [compose.yaml](compose.yaml) passes `.env` to the backend and overrides three values: the Ollama URL becomes `http://host.docker.internal:11434`, the database moves to `/data/orchiraa.db` in the volume `orchiraa_orchiraa-data`, and CORS allows the dashboard on ports 3000. Saved runs survive `down` and rebuilds. `docker compose down -v` deletes them. Plain compose commands tag images `dev`. The deploy scripts below tag them with the commit.

Both images run as non-root users on a read-only file system, without Linux capabilities, and with health checks. The base images are Debian slim, pinned by digest. The backend image installs from the lock file and fails its build if `pip check` fails. The dashboard image is a standalone Next.js build. It calls the API on its own address, through the proxy; `npm run dev` calls port 8000 instead. To point it elsewhere, rebuild with the `NEXT_PUBLIC_API_URL` build argument.

## Put it on the internet

Cloudflare Tunnel connects this PC to Cloudflare, which serves the app over HTTPS. No router port is opened, and the PC must stay on with Ollama and Docker running. Decide who may sign up first: by default anyone who creates an account can start runs (`ORCHIRAA_REGISTRATION_ROLE=viewer` makes newcomers readers, `ORCHIRAA_SELF_REGISTRATION=false` turns sign-up off). Create your own account before sharing the address, since the first account becomes the admin. One run uses the model at a time; others are told the model is busy.

**Trial, no account needed.** Add `quick-tunnel` to `COMPOSE_PROFILES` in `.env` (for example `COMPOSE_PROFILES=telemetry,quick-tunnel`), deploy, then read the address:

```powershell
docker compose logs quick-tunnel | Select-String trycloudflare.com
```

The address is random and changes whenever the tunnel restarts.

**Fixed address.** In the Cloudflare dashboard, under Zero Trust, Networks, Tunnels, create a tunnel of type cloudflared and copy its token. Add a public hostname for a domain on your Cloudflare account, for example `orchiraa.example.com`, with service `http://proxy:8080`. Then set in `.env` and deploy:

```text
COMPOSE_PROFILES=public
CLOUDFLARE_TUNNEL_TOKEN=<the token>
ORCHIRAA_PUBLIC_HOST=orchiraa.example.com
```

The proxy answers only `localhost`, `127.0.0.1` and `ORCHIRAA_PUBLIC_HOST` (any `*.trycloudflare.com` name when unset), and refuses other host names. It takes each visitor's address from Cloudflare's `Cf-Connecting-Ip` header and never from a visitor's own `X-Forwarded-For`, so rate limits and sign-in lockouts apply per visitor. Over HTTPS the session cookie is marked Secure and API responses carry HSTS. Take the app off the internet by removing the profile and deploying again.

## Switch the model provider

Ollama is the default. To use another local server with the OpenAI chat completions API, set in `.env`:

```text
ORCHIRAA_PROVIDER=openai_compatible
ORCHIRAA_OPENAI_URL=http://127.0.0.1:1234/v1
ORCHIRAA_MODEL=<the model ID the server lists under /v1/models>
ORCHIRAA_THINKING_MODE=off
```

Restart the backend, or redeploy. `/api/v1/system/status` then reports `openai_compatible`. From a container, use `http://host.docker.internal:<port>/v1`. Structured steps ask the server for JSON-schema output (`response_format` with `json_schema`), so the server must support it. LM Studio, llama.cpp's server, vLLM and Ollama do. Thinking models such as qwen3 think by default and can spend the whole token budget before answering. `ORCHIRAA_THINKING_MODE=off` sends `reasoning_effort: "none"` to stop that. Leave it at `auto` for a server that rejects that value.

## Accounts and roles

The access token always works and acts as an admin. To add people, sign in to the dashboard with the token ("Use the access token"), then add accounts in the Accounts panel:

* **viewer** reads runs, documents and status.
* **operator** also runs research and uploads or deletes documents.
* **admin** also manages accounts and reads the audit log.

The sign-in page offers **Create account**: an email address and a password of 12 or more characters. Sign in later with the same email and password. The first account created becomes an admin; later ones become operators, or viewers with `ORCHIRAA_REGISTRATION_ROLE=viewer`. Each attempt counts against the client's sign-in limit. Set `ORCHIRAA_SELF_REGISTRATION=false` to let only admins add accounts. Before the server is reachable by others, create your own account first.

Changing an account's role, password or disabled state signs it out everywhere, so the change applies at once. "Sign out everywhere" in **Settings** ends all your own sessions. Each account can change its own password. The Audit log panel shows sign-ins, failures, denied actions, account changes, runs and document changes, without any passwords, tokens or content.

API docs at `/docs` are open while `ORCHIRAA_ENVIRONMENT=development`, the default outside Docker. Compose sets `production`, which turns them off. Set `ORCHIRAA_API_DOCS=admin` to show them to signed-in admins only, or `off` anywhere. `public` is refused in production.

## Documents and run memory

Off until an embedding model is set. Pull one and add it to `.env`, then restart or redeploy:

```text
ollama pull nomic-embed-text
ORCHIRAA_EMBED_MODEL=nomic-embed-text
```

Upload text, Markdown or text PDFs in the dashboard's Documents panel, or with `POST /api/v1/documents?title=...` and the file as the raw body. Each document is cut into passages of about 1,000 characters, embedded by the same provider, and saved in the run database. Research then offers the `document_search` tool. Each saved run that completes has its report remembered the same way, and later runs can search those with `run_memory_search`. Retrieved passages are evidence like any other source: cited by ID, checked by the verifier and listed with the report. Scanned PDFs have no text and are refused. Deleting a document or memory removes its passages. Turn memory off with `ORCHIRAA_MEMORY_ENABLED=false`.

## See traces

Traces are off unless `ORCHIRAA_OTEL_ENDPOINT` is set. To view them in a local Jaeger, add to `.env`:

```text
COMPOSE_PROFILES=telemetry
ORCHIRAA_OTEL_ENDPOINT=http://jaeger:4318
```

Run `docker compose up -d` or `deploy.ps1`, then open http://127.0.0.1:16686 and choose the service `orchiraa-backend`. FastAPI traces each request by route template. Orchiraa adds one span per model call with the provider name and measured token counts, one per tool call, one per research step, and one root span per research run linked to the request that started it. Spans hold IDs, names, statuses, durations and token counts. They never hold objectives, prompts, outputs, tool arguments, excerpts or credentials. Jaeger keeps traces in memory, so a restart clears them. For a backend outside Docker, run Jaeger yourself and set `ORCHIRAA_OTEL_ENDPOINT=http://127.0.0.1:4318`.

## Deploy and roll back

Deployment targets this PC. Run the scripts from the root in Windows PowerShell:

```powershell
.\infrastructure\deploy.ps1                 # deploy the current commit
.\infrastructure\rollback.ps1               # back to the version before it
.\infrastructure\rollback.ps1 -To <tag>     # or to a kept version
.\infrastructure\restore.ps1 -Backup <file> # put back a database backup
.\infrastructure\restore.ps1 -Backup <file> -To <tag>  # and start an older version
```

`deploy.ps1` refuses uncommitted changes unless you pass `-AllowDirty`, and refuses while runs are active unless you pass `-Force`. It builds both images tagged with the short commit hash, stops the running version, and backs up the saved-runs database to `data\backups`. It then starts the new version and checks it: both containers healthy, the expected image tags running, `/health` ok, 401 without a token, the saved-runs list readable with the token, the dashboard answering, and `/health` answering through the proxy. If a check fails, the previous version starts again by itself. Exit code 0 means deployed, 1 means failed and rolled back, 2 means failed without a rollback or stopped by an error.

`rollback.ps1` only switches the code. Runs saved since the deploy stay. If an older version cannot read the database, for example after a schema change, the rollback fails its checks and prints the command to run: `restore.ps1 -Backup <the deploy's backup> -To <older tag>`. `-To` starts that older version after the restore; without it, the restore starts the deployed version, which would upgrade the database again. 0.9.0 upgrades the database to schema version 2, so a rollback from 0.9.0 to 0.8.0 needs this restore. A restore first saves the current database as another backup, and it replaces the database only after the copy passes an integrity check. Runs saved after the restored backup are lost, which is why a rollback never restores on its own.

`data\deploy\state.json` records the current and previous versions and the last 50 actions. After a successful deploy, the script keeps the images of the current version, the previous one and the last three good deploys, and removes the rest, including images of failed deploys. Backups are not removed. Both folders are git-ignored, and backups hold the same plain text as the database.

## Configuration

Process environment variables take precedence over root `.env`. Copy the example before the first start. Phase 1.1 filters dotenv entries by the `ORCHIRAA_` prefix. You can keep other applications' settings in the same file. Orchiraa validates its own entries at startup, including unknown prefixed keys in that file.

| Variable | Example or default | Purpose |
| --- | --- | --- |
| ORCHIRAA_PROVIDER | ollama | `ollama` or `openai_compatible`. Chosen at startup; restart or redeploy to switch |
| ORCHIRAA_OPENAI_URL | http://127.0.0.1:1234/v1 | Base URL of a local OpenAI-compatible server (LM Studio, llama.cpp, vLLM, Ollama's `/v1`). Loopback or `host.docker.internal` only |
| ORCHIRAA_OPENAI_API_KEY | none | Sent as a Bearer token if the local server requires one. Keep it secret |
| ORCHIRAA_OTEL_ENDPOINT | none | OTLP/HTTP collector origin, for example http://127.0.0.1:4318. Loopback, `host.docker.internal` or `jaeger` only. Empty or unset sends no telemetry |
| ORCHIRAA_MODEL | qwen3:8b | Required installed model, taken from the example |
| ORCHIRAA_OLLAMA_URL | http://127.0.0.1:11434 | Loopback HTTP(S) origin for the provider, or `host.docker.internal` from a container |
| ORCHIRAA_TIMEOUT_SECONDS | 120 | Generation deadline in seconds, above 0 through 600. Also bounds status probes and HTTPX I/O |
| ORCHIRAA_MAX_GENERATION_TOKENS | 1024 | Integer generation budget sent to Ollama as num_predict, from 1 through 32768 |
| ORCHIRAA_THINKING_MODE | auto | auto uses the model default. on and off request the corresponding Ollama boolean. With `openai_compatible`, off sends `reasoning_effort: "none"` and on is refused |
| ORCHIRAA_UPLOAD_TIMEOUT_SECONDS | 10 | Whole body upload deadline, above 0 through 60 |
| ORCHIRAA_MAX_BODY_BYTES | 32768 | Raw byte cap, configurable from 64 through 1048576 |
| ORCHIRAA_CORS_ORIGINS | [] | JSON list of exact browser origins, e.g. ["http://localhost:3000"] |
| ORCHIRAA_API_TOKEN | none, required | Access token of 32–256 printable characters without spaces. Keep it secret |
| ORCHIRAA_SESSION_HOURS | 12 | Dashboard session length, 1–168 hours |
| ORCHIRAA_ALLOWED_HOSTS | ["127.0.0.1","localhost","::1"] | Host names the backend answers to. Add a name before serving under it |
| ORCHIRAA_DATABASE_PATH | data/orchiraa.db | Saved-run database, relative to the working directory |
| ORCHIRAA_MODEL_MAX_ACTIVE | 1 | Saved runs and model requests that may execute at once, 1–4. Renamed from ORCHIRAA_RUNS_MAX_ACTIVE |
| ORCHIRAA_RATE_LIMIT_PER_MINUTE | 120 | Requests per client per minute, 10–10000, with bursts up to that number |
| ORCHIRAA_SIGN_IN_ATTEMPTS | 5 | Wrong tokens per client before a lockout, 1–100 |
| ORCHIRAA_SIGN_IN_WINDOW_MINUTES | 15 | Period for counting wrong tokens, and the lockout length, 1–1440 |
| ORCHIRAA_VISITOR_RUNS_PER_HOUR | 0 | Questions, direct model calls and uploads each non-admin account may start per rolling hour, 0–1000; 0 means no limit. Set it for a public demo |
| ORCHIRAA_RUNS_MAX_SAVED | 100 | Newest runs kept, 1–1000. Older finished runs are removed |
| ORCHIRAA_ENVIRONMENT | development | `development` or `production`. Compose sets `production`. Decides the API docs default |
| ORCHIRAA_API_DOCS | from the environment | `public`, `admin` or `off`. Unset: `public` in development, `off` in production |
| ORCHIRAA_AUDIT_MAX_EVENTS | 10000 | Audit events kept, 100–1000000 |
| ORCHIRAA_RESEARCH_QUICK_ANSWERS | true | Answer an objective that is only arithmetic, such as "what is 2 + 3", with the calculator and no model calls |
| ORCHIRAA_SELF_REGISTRATION | true | Let anyone who reaches the API create an account with an email address. The first becomes an admin |
| ORCHIRAA_REGISTRATION_ROLE | operator | Role of later sign-ups: `operator` or `viewer` |
| ORCHIRAA_APPROVAL_TIMEOUT_SECONDS | 900 | How long a run waits for approval of its tool calls, up to 86400. The wait holds the model slot |
| ORCHIRAA_EMBED_MODEL | none | Embedding model on the configured provider, such as nomic-embed-text. Unset turns documents and memory off |
| ORCHIRAA_KNOWLEDGE_MAX_UPLOAD_BYTES | 2097152 | Largest upload, 1 KiB–8 MiB |
| ORCHIRAA_KNOWLEDGE_MAX_DOCUMENTS | 200 | Documents and memories kept, 1–2000 |
| ORCHIRAA_KNOWLEDGE_MAX_CHUNKS | 4000 | Passages kept, 1–20000. The oldest memories make room; uploads are never removed for space |
| ORCHIRAA_KNOWLEDGE_MIN_SCORE | 0.3 | Lowest cosine similarity a passage needs to be returned, 0–1 |
| ORCHIRAA_MEMORY_ENABLED | true | Remember completed saved runs |

| Workflow variable | Default | Limits |
| --- | --- | --- |
| ORCHIRAA_WORKFLOW_MAX_TASKS | 5 | 1–16 tasks per plan |
| ORCHIRAA_WORKFLOW_MAX_MODEL_CALLS | 6 | 2–17 attempts per workflow |
| ORCHIRAA_WORKFLOW_TIMEOUT_SECONDS | 300 | Positive, through 1800 seconds, includes all nodes |
| ORCHIRAA_WORKFLOW_MAX_CONTEXT_CHARS | 12000 | 2048–32000 characters per model input, including schema |

The caller can lower the task cap. The server reserves one call for planning and reduces the effective task cap to the remaining call budget. The step ceiling is that effective cap plus two. The provider deadline still applies per call. In auto mode the single-agent route uses the model default. Structured Ollama calls request thinking off to preserve the budget for JSON. Explicit on enables it.

## Verification

Phase 3 stabilization passed 112 offline tests with three opt-in live skips. See the verification record in PROGRESS for live suite results. The supervised API completed real one- and two-task runs on qwen3:4b in 86.518 and 183.015 seconds. [Captured responses and traces](docs/PROGRESS.md)

Ollama 0.40.22 reports `qwen3:4b` with a thinking default of true and advertised values of `[true]`. Auto preserves that behavior for plain-text single-agent execution. Use an explicit mode only on a model that supports the desired setting. A token budget can expire before a thinking model produces its final answer. Orchiraa returns a sanitized 502 for empty final content. [Ollama thinking controls](https://docs.ollama.com/capabilities/thinking)

Run from the root. The default suite exercises real routes and the Ollama adapter with in-memory HTTP responses. The opt-in suite exercises the configured live model and fails if it cannot complete a generation.

Phase 2 passed 78 offline tests with two live skips and passed all 80 tests with live generation enabled. Real one-, two- and three-task workflows completed on qwen3:4b in 19.553, 54.741 and 84.111 seconds. [Exact outputs and verification record](docs/PROGRESS.md)

Phase 1.1 passed 47 offline tests, with the live test skipped. Three live HTTP requests returned nonempty answers from `qwen3:4b`. The second ended mid-sentence. After an initial 502, the opt-in test passed with a larger budget, and the final full suite passed all 48 tests at the original defaults. Full outputs, timings and diagnostics are in the [verification record](docs/PROGRESS.md).

```powershell
.\.venv\Scripts\python.exe -m pytest backend/tests -q -rs
.\.venv\Scripts\python.exe -m pytest backend/tests -m live --live-ollama -q
.\.venv\Scripts\python.exe -m pip check
```

## Continuous integration

[.github/workflows/ci.yml](.github/workflows/ci.yml) runs on every push to main, every pull request, and on demand. The backend job installs from the lock file and runs `pip check` and the offline tests on Windows and Linux. The dashboard job runs typecheck, lint and the browser tests against the mock backend on Linux. The image job builds both containers, starts them with the compose hardening and a throwaway token, and checks health, the 401 for a missing token, hidden docs in production and the security headers. The audit job runs pip-audit on the Python lock file and `npm audit --audit-level=high`, and fails on known vulnerabilities. Live tests stay skipped, because CI has no Ollama. Each run has read-only repository access and no secrets. Actions are pinned to commit hashes.

## Dependencies

| Component | Verified version | Purpose |
| --- | --- | --- |
| Python | 3.11.9 | Runtime and async deadlines |
| FastAPI / Starlette | 0.168.1 / 1.10.0 | Routing, dependency injection, ASGI middleware and OpenAPI |
| Pydantic / pydantic-settings | 2.14.4 / 2.16.4 | Validate API payloads, provider replies and environment settings |
| HTTPX | 0.28.1 | Async provider client and in-memory test transport |
| Uvicorn | 0.58.0 | Local ASGI server |
| Pytest / AnyIO | 9.2.0 / 4.16.0 | Test discovery and async test execution |
| LangGraph | 1.3.4 | Typed state, async nodes and conditional routing |
| LangSmith SDK | 0.17.0 | Local context manager to disable graph tracing, including when enabled in the environment |
| Ollama | 0.40.22 | Separate local model server |
| OpenTelemetry API / SDK / OTLP HTTP exporter | 1.46.2 | Traces, exported only when ORCHIRAA_OTEL_ENDPOINT is set |
| Jaeger (optional container) | 2.23.0 | Local trace viewer, compose profile `telemetry` |
| pypdf | 7.4.1 | Text from uploaded PDFs |
| nomic-embed-text (optional Ollama model) | latest | Embeddings for documents and memory |

SQLite comes with Python's standard library. Declared ranges and the test extra live in [pyproject.toml](backend/pyproject.toml). The [Windows Python 3.11 snapshot](backend/requirements-win-py311.lock) pins resolved runtime and test packages. Setuptools builds the editable project. The frontend directory remains reserved.

## Project guide

* [Product specification](docs/PROJECT_SPEC.md) · objectives and scope
* [Architecture](docs/ARCHITECTURE.md) · trace a request through the code
* [API contract](docs/API_CONTRACT.md) · schemas and error handling
* [Decisions](docs/DECISIONS.md) · alternatives and trade-offs
* [Roadmap](docs/ROADMAP.md) · phase dependencies and acceptance criteria
* [Progress](docs/PROGRESS.md) · verified results, limitations and handoff
* [Contributor instructions](AGENTS.md) · ownership and shared workflow
