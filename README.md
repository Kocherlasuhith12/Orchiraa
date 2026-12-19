<div align="center">

<img src="docs/assets/orchiraa-hero.svg" alt="Orchiraa — Multiple Agents. One Intelligence." width="100%"/>

<br/>

[![CI](https://github.com/Kocherlasuhith12/Orchiraa/actions/workflows/ci.yml/badge.svg)](https://github.com/Kocherlasuhith12/Orchiraa/actions/workflows/ci.yml)
![Version](https://img.shields.io/badge/version-0.18.0-8b5cf6)
![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-1.3-1C3C3C)
![Next.js](https://img.shields.io/badge/Next.js-000000?logo=nextdotjs&logoColor=white)
![Ollama](https://img.shields.io/badge/Ollama-local-000000?logo=ollama&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-ready-2496ED?logo=docker&logoColor=white)
![OpenTelemetry](https://img.shields.io/badge/OpenTelemetry-traces-425CC7?logo=opentelemetry&logoColor=white)

**A local-first multi-agent research platform.** A planner, a supervisor, analysts, a verifier and a report writer
work one objective together, on your own machine, with read-only tools, and hand back a report
that cites the evidence it was built from.

[Quick start](#quick-start) ·
[How it works](#how-it-works) ·
[Dashboard](#dashboard) ·
[Deploy](#docker) ·
[Configuration](#configuration) ·
[Docs](#project-guide)

</div>

---

<img src="docs/assets/orchiraa-pipeline.svg" alt="An objective flows through the planner, supervisor, analyst with tools, verifier and reporter into a cited report" width="100%"/>

## ✨ Highlights

<table>
<tr>
<td width="33%" valign="top">

### 🧠 Multi-agent workflows
Research, supervised, sequential and single-agent workflows built on **LangGraph**, with a reviewer that can send a single task back for revision.

</td>
<td width="33%" valign="top">

### 🔒 Local and private
Runs on **Ollama** or any local server with the OpenAI chat completions API. Each account's runs and documents are visible only to their owner and admins.

</td>
<td width="33%" valign="top">

### 📎 Evidence you can check
Tools are read-only. Every source is captured, cited by ID, checked by the verifier and returned with the report.

</td>
</tr>
<tr>
<td valign="top">

### 🖥️ Fifteen-screen dashboard
Playground, live monitor, history, evidence, reports, a **workflow builder**, an **agent studio** and **human approval** of tool calls.

</td>
<td valign="top">

### 📚 Documents and memory
Upload text, Markdown or PDFs and let research cite them. Completed runs are remembered and searchable by later runs.

</td>
<td valign="top">

### 🛡️ Production hardening
Access tokens, roles, revocable sessions, audit log, rate limits, lockouts, non-root read-only containers and self-checking deploys with automatic rollback.

</td>
</tr>
</table>

---

<a id="how-it-works"></a>

## 🧭 How it works

### System architecture

```mermaid
flowchart LR
    subgraph Client["👤 Clients"]
        UI["Next.js dashboard<br/>15 screens"]
        CLI["Scripts · PowerShell<br/>OpenAPI /docs"]
    end

    subgraph Edge["🌐 Edge (optional)"]
        CF["Cloudflare Tunnel<br/>HTTPS"]
        PX["Caddy proxy<br/>:3000"]
    end

    subgraph Backend["⚙️ FastAPI backend :8000"]
        AUTH["Auth · roles · sessions<br/>rate limits · audit log"]
        RUNS["Run manager<br/>saved, resumable runs"]
        WF["LangGraph workflows<br/>research · supervised · sequential · single"]
        TOOLS["Read-only tools<br/>calculator · datetime · wikipedia<br/>brave search · documents · memory"]
        KB["Knowledge store<br/>passages + embeddings"]
    end

    subgraph Local["🖥️ This machine"]
        LLM["Ollama / OpenAI-compatible<br/>qwen3:8b (default)"]
        DB[("SQLite<br/>data/orchiraa.db")]
        OTEL["Jaeger<br/>OpenTelemetry"]
    end

    UI --> PX
    CF --> PX
    PX -->|/api · /health| AUTH
    CLI --> AUTH
    AUTH --> RUNS --> WF
    WF <--> TOOLS
    TOOLS --> KB
    WF <-->|chat · JSON schema| LLM
    KB <-->|embeddings| LLM
    RUNS <--> DB
    KB <--> DB
    WF -.->|spans| OTEL
```

### The supervised graph

The supervisor decides each next step; application code checks eligibility and budgets on every dispatch.

```mermaid
stateDiagram-v2
    direction LR
    [*] --> plan: objective
    plan --> supervise: validated task plan
    supervise --> analyze_task: next pending task
    supervise --> verify_task: finding ready
    supervise --> revise_task: reviewer asked for changes
    supervise --> generate_report: all findings accepted
    analyze_task --> supervise
    verify_task --> supervise
    revise_task --> supervise
    generate_report --> finalize
    finalize --> [*]: report · findings · review history · timed trace
```

### A research run, step by step

![Inside an evidence-backed run: plan, collect, check and finish, from the objective to the published report](docs/orchiraa-research-flow.png)

```mermaid
sequenceDiagram
    autonumber
    actor U as You
    participant API as FastAPI
    participant P as Planner
    participant S as Supervisor
    participant A as Analyst
    participant T as Tools
    participant V as Verifier
    participant R as Reporter
    U->>API: POST /workflows/research/run
    API->>P: objective + today's date
    P-->>S: tasks
    loop for each task, within budget
        S->>A: dispatch task
        opt approval rule in template
            A-->>U: tool call waits for approval
            U-->>A: approve
        end
        A->>T: read-only tool calls
        T-->>A: evidence (cited by ID)
        A-->>S: finding
        S->>V: verify finding against evidence
        V-->>S: accept or request changes
    end
    S->>R: accepted findings
    R-->>API: cited report
    API-->>U: report + evidence + trace + token counts
```

### Workflows at a glance

| Workflow | Endpoint | Agents | Best for |
| --- | --- | --- | --- |
| **Single agent** | `POST /api/v1/agents/run` | one model call | quick questions |
| **Sequential** | `POST /api/v1/workflows/run` | planner → analyst → finalizer | structured answers from model knowledge |
| **Supervised** | `POST /api/v1/workflows/supervised/run` | planner · supervisor · analyst · verifier · reporter · finalizer | reviewed, revisable findings |
| **Research** | `POST /api/v1/workflows/research/run` | supervised + read-only tools | evidence-backed, cited reports |

> [!TIP]
> Plain arithmetic such as *"what is 2 + 3"* is answered by the calculator with **zero model calls**, and the supervisor's call is skipped when only one task is left.

---

<a id="quick-start"></a>

## 🚀 Quick start

> **Requirements:** Windows PowerShell, Python 3.11, [Ollama](https://ollama.com), and Node.js 20.9+ for the dashboard.

**1 · Install** (from the repository root)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -c backend/requirements-win-py311.lock -e './backend[test]'
if (!(Test-Path .env)) { Copy-Item .env.example .env }
if (!(Select-String -Quiet '^ORCHIRAA_API_TOKEN=' .env)) {
  Add-Content .env "ORCHIRAA_API_TOKEN=$(.\.venv\Scripts\python.exe -c 'import secrets; print(secrets.token_urlsafe(32))')"
}
```

**2 · Get a model**

```powershell
ollama pull qwen3:8b
```

> `qwen3:8b` (about 5 GB) answered **16 of 16** document questions with exact quotes in a local benchmark, against 5 of 16 for `qwen3:4b`. The 4b model is half the size and twice as fast, but far less accurate. If PowerShell cannot find the CLI, use `& "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe"`.

**3 · Start the backend**

```powershell
$env:ORCHIRAA_CORS_ORIGINS = '["http://localhost:3000","http://127.0.0.1:3000"]'
.\.venv\Scripts\python.exe -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000 --no-access-log --timeout-graceful-shutdown 5
```

**4 · Ask something** (in a second terminal)

```powershell
$api = 'http://127.0.0.1:8000'
$token = (Select-String '^ORCHIRAA_API_TOKEN=(.+)$' .env).Matches[0].Groups[1].Value.Trim()
$PSDefaultParameterValues['Invoke-RestMethod:Headers'] = @{ Authorization = "Bearer $token" }
Invoke-RestMethod "$api/api/v1/system/status"
$body = @{ objective = 'Explain multi-agent AI systems in two sentences.' } | ConvertTo-Json
Invoke-RestMethod "$api/api/v1/agents/run" -Method Post -ContentType 'application/json' -Body $body
```

**5 · Open the dashboard** (in a third terminal), then go to http://127.0.0.1:3000

```powershell
cd frontend
npm ci
npm run dev
```

The interactive API lives at http://127.0.0.1:8000/docs — select **Authorize** and paste the token.

<details>
<summary><b>🩺 Troubleshooting the first start</b></summary>

<br/>

- The backend reads `.env` from the working directory and **refuses to start without a token**. It answers only to host names in `ORCHIRAA_ALLOWED_HOSTS`.
- Check that Ollama is up and the model is installed: `(Invoke-RestMethod http://127.0.0.1:11434/api/tags).models.name`
- Status `missing` → compare the configured tag with the installed list. Status `unavailable` → start Ollama and check its loopback port.
- The first model call may spend time loading weights.
- Use the same host name for the dashboard and the backend (both `127.0.0.1` or both `localhost`): the session cookie belongs to one host name.
- `--timeout-graceful-shutdown 5` lets Ctrl+C stop the backend within 5 seconds while a dashboard is connected.
- Restart the backend after editing configuration.

</details>

### More workflow examples

<details>
<summary><b>Sequential workflow</b></summary>

```powershell
$body = @{ objective = 'Explain the purpose of AI agents.'; max_tasks = 1 } | ConvertTo-Json
Invoke-RestMethod "$api/api/v1/workflows/run" -Method Post -ContentType 'application/json' -Body $body | ConvertTo-Json -Depth 10
```

The planner proposes tasks, the analyst handles them in order, and a deterministic finalizer checks the recorded work before returning a completed response. Findings draw on model knowledge.

</details>

<details>
<summary><b>Supervised workflow</b></summary>

```powershell
$body = @{ objective = 'Explain why structured outputs are useful in AI systems.'; max_tasks = 1 } | ConvertTo-Json
Invoke-RestMethod "$api/api/v1/workflows/supervised/run" -Method Post -ContentType 'application/json' -Body $body | ConvertTo-Json -Depth 12
```

The response includes the plan, accepted findings, review history, report and a timed trace. If the validated plan cannot fit its worst-case revision allowance, the service returns a budget error before dispatching an analyst.

| Setting | Default | Range |
| --- | ---: | --- |
| `ORCHIRAA_SUPERVISOR_MAX_TASKS` | 3 | 1–8 |
| `ORCHIRAA_SUPERVISOR_MAX_MODEL_CALLS` | 27 | 1–128 |
| `ORCHIRAA_SUPERVISOR_MAX_STEPS` | 32 | 1–129 |
| `ORCHIRAA_SUPERVISOR_MAX_REVISIONS_PER_TASK` | 1 | 0–3 |
| `ORCHIRAA_SUPERVISOR_TIMEOUT_SECONDS` | 600 | > 0 through 1800 |
| `ORCHIRAA_SUPERVISOR_MAX_CONTEXT_CHARS` | 16000 | 2048–64000 including the schema |

</details>

<details>
<summary><b>Research workflow</b></summary>

```powershell
Invoke-RestMethod "$api/api/v1/tools"
$body = @{ objective = 'Use the calculator to multiply 17 by 23 and report the product.'; max_tasks = 1 } | ConvertTo-Json
Invoke-RestMethod "$api/api/v1/workflows/research/run" -Method Post -ContentType 'application/json' -Body $body | ConvertTo-Json -Depth 14
```

Calculator and datetime run locally (Windows uses the pinned IANA tzdata package). Wikipedia queries use English Wikipedia. To enable Brave search, set `ORCHIRAA_SEARCH_PROVIDER=brave` and supply `ORCHIRAA_BRAVE_API_KEY` through your process environment or private dotenv file. Admins can switch tools off and on; a run with every tool off is refused with a clear message. See [.env.example](.env.example) for research budgets and [the research design](docs/ARCHITECTURE.md#research-workflow).

</details>

---

<a id="dashboard"></a>

## 🖥️ Dashboard

| Screen | What you do there |
| --- | --- |
| **Playground** | Start runs, or upload a document straight from the ask box |
| **Live monitor** | Follow a run as it happens; approve tool calls inline |
| **History** | Browse earlier runs (the address bar holds the open run) |
| **Evidence · Reports** | Inspect sources and the cited report; download Markdown or print to PDF |
| **Workflow builder** | Save templates that choose tools, task limit, revisions and an approval rule |
| **Approvals** | Approve or reject paused tool calls (rejecting fails the run) |
| **Agent studio** | Admins add standing guidance to each of the six agents |
| **Documents** | Upload text, Markdown or text PDFs for research to cite |
| **Accounts · Audit log · Settings** | Manage people, review activity, sign out everywhere |

Runs keep going when you close or reload the page, and a lost connection no longer stops them. **Cancel** stops a run; a backend restart marks its active run as interrupted. A failed run keeps the tasks it finished. See [frontend/README.md](frontend/README.md) for every screen and its tests.

> [!NOTE]
> Saved runs live in `data/orchiraa.db` (git-ignored, plain text). Delete it while the backend is stopped to clear all runs. Only one backend can use the file at a time.

---

## 🔐 Accounts and roles

```mermaid
flowchart LR
    V["👁️ viewer<br/>reads runs, documents, status"] --> O["🛠️ operator<br/>+ runs research<br/>+ uploads / deletes documents"] --> A["👑 admin<br/>+ manages accounts & templates<br/>+ reads the audit log<br/>+ switches tools"]
```

- The **access token** always works and acts as an admin.
- **Create account** takes an email and a password of 12+ characters. The **first account becomes the admin**; later ones become operators (or viewers with `ORCHIRAA_REGISTRATION_ROLE=viewer`). `ORCHIRAA_SELF_REGISTRATION=false` lets only admins add accounts.
- Each account sees only its own runs and documents; admins see all.
- Changing a role, password or disabled state **signs that account out everywhere**.
- The audit log records sign-ins, failures, denied actions, account changes, runs and document changes — never passwords, tokens or content.

**Built-in limits:** 120 requests per client per minute · 5 wrong tokens in 15 minutes locks a client out of token checks · one model task at a time (others get `409 run_limit_reached`) · `ORCHIRAA_VISITOR_RUNS_PER_HOUR` caps questions per non-admin account on a public demo.

---

<a id="docker"></a>

## 🐳 Run in Docker

The containers replace the two PowerShell windows; Ollama keeps running on the host.

```powershell
docker compose up --build -d
docker compose ps        # both services report (healthy)
docker compose logs -f backend
docker compose down      # stops both, keeps saved runs
```

Open http://localhost:3000 and sign in with the token.

```mermaid
flowchart LR
    B["🌍 Browser"] -->|":3000"| P["Caddy proxy"]
    P -->|"/api · /health · /docs"| BE["backend container<br/>non-root · read-only FS"]
    P -->|"everything else"| FE["dashboard container<br/>Next.js standalone"]
    BE -->|"host.docker.internal:11434"| OL["Ollama on host"]
    BE --> VOL[("volume<br/>orchiraa_orchiraa-data")]
    BE -. "profile: telemetry" .-> J["Jaeger :16686"]
    CF["Cloudflare Tunnel<br/>profile: quick-tunnel / public"] -.-> P
```

Both images run as non-root users on a read-only file system, without Linux capabilities, with health checks. Base images are Debian slim pinned by digest; the backend installs from the lock file and fails its build if `pip check` fails. Both ports listen on `127.0.0.1` only. `docker compose down -v` deletes saved runs.

<details>
<summary><b>🌐 Put it on the internet with Cloudflare Tunnel</b></summary>

<br/>

No router port is opened; the PC must stay on with Ollama and Docker running. **Create your own account before sharing the address**, since the first account becomes the admin.

**Trial (no account needed):** add `quick-tunnel` to `COMPOSE_PROFILES` in `.env`, deploy, then:

```powershell
docker compose logs quick-tunnel | Select-String trycloudflare.com
```

The address is random and changes whenever the tunnel restarts.

**Fixed address:** in Cloudflare Zero Trust → Networks → Tunnels, create a `cloudflared` tunnel, copy its token, and add a public hostname with service `http://proxy:8080`. Then set:

```text
COMPOSE_PROFILES=public
CLOUDFLARE_TUNNEL_TOKEN=<the token>
ORCHIRAA_PUBLIC_HOST=orchiraa.example.com
```

The proxy answers only `localhost`, `127.0.0.1` and `ORCHIRAA_PUBLIC_HOST`. It reads the visitor's address from `Cf-Connecting-Ip`, never from a visitor's own `X-Forwarded-For`, so rate limits and lockouts apply per visitor. Over HTTPS the session cookie is `Secure` and responses carry HSTS.

</details>

<details>
<summary><b>🚢 Deploy and roll back (with automatic health checks)</b></summary>

<br/>

```powershell
.\infrastructure\deploy.ps1                 # deploy the current commit
.\infrastructure\rollback.ps1               # back to the version before it
.\infrastructure\rollback.ps1 -To <tag>     # or to a kept version
.\infrastructure\restore.ps1 -Backup <file> # put back a database backup
.\infrastructure\restore.ps1 -Backup <file> -To <tag>  # and start an older version
```

```mermaid
flowchart TD
    A["deploy.ps1"] --> B{"clean tree?<br/>no active runs?"}
    B -- no --> X["refuse<br/>(-AllowDirty / -Force)"]
    B -- yes --> C["build images<br/>tagged with commit"]
    C --> D["stop current version"]
    D --> E["back up database<br/>data\backups"]
    E --> F["start new version"]
    F --> G{"health checks"}
    G -- pass --> H["✅ deployed · exit 0<br/>prune old images"]
    G -- fail --> I["↩️ previous version restarts<br/>exit 1"]
```

Checks: both containers healthy, expected image tags, `/health` ok, `401` without a token, saved runs readable with the token, dashboard answering, `/health` through the proxy. Exit `2` means failed without rollback or stopped by an error.

`rollback.ps1` only switches code; runs saved since the deploy stay. If an older version cannot read the database (for example rolling back from 0.9.0 to 0.8.0 after the schema v2 upgrade), the rollback prints the `restore.ps1 -Backup … -To …` command to run. A restore first saves the current database as another backup and replaces it only after the copy passes an integrity check. `data\deploy\state.json` records versions and the last 50 actions; the current, previous and last three good images are kept.

</details>

---

## 🔌 Switch the model provider

Ollama is the default. For LM Studio, llama.cpp's server, vLLM or Ollama's `/v1`:

```text
ORCHIRAA_PROVIDER=openai_compatible
ORCHIRAA_OPENAI_URL=http://127.0.0.1:1234/v1
ORCHIRAA_MODEL=<the model ID the server lists under /v1/models>
ORCHIRAA_THINKING_MODE=off
```

Structured steps request JSON-schema output (`response_format` with `json_schema`), so the server must support it. Thinking models such as qwen3 can spend the whole token budget before answering; `ORCHIRAA_THINKING_MODE=off` sends `reasoning_effort: "none"`. Leave it at `auto` for a server that rejects that value. From a container, use `http://host.docker.internal:<port>/v1`.

## 📚 Documents and run memory

Off until an embedding model is set:

```text
ollama pull nomic-embed-text
ORCHIRAA_EMBED_MODEL=nomic-embed-text
```

```mermaid
flowchart LR
    U["📄 Upload<br/>txt · md · text PDF"] --> C["✂️ ~1,000-char passages"] --> E["🔢 embed"] --> DB[("SQLite")]
    RUN["✅ completed run"] --> M["🧠 report remembered"] --> DB
    DB --> DS["document_search"] & RM["run_memory_search"] --> R["🔬 research cites them<br/>like any other evidence"]
```

Upload in the Documents panel, from the ask box, or with `POST /api/v1/documents?title=...` and the file as the raw body. Scanned PDFs have no text and are refused. Deleting a document or memory removes its passages. Turn memory off with `ORCHIRAA_MEMORY_ENABLED=false`.

## 🔭 See traces

```text
COMPOSE_PROFILES=telemetry
ORCHIRAA_OTEL_ENDPOINT=http://jaeger:4318
```

Run `docker compose up -d`, open http://127.0.0.1:16686 and choose `orchiraa-backend`. You get one span per request, model call (with provider and measured token counts), tool call and research step, under a root span per run. Spans hold IDs, names, statuses, durations and token counts — **never** objectives, prompts, outputs, tool arguments, excerpts or credentials.

---

<a id="configuration"></a>

## ⚙️ Configuration

Process environment variables take precedence over the root `.env`. Only `ORCHIRAA_`-prefixed entries are read, and unknown prefixed keys fail validation at startup. Copy [.env.example](.env.example) before the first start.

<details>
<summary><b>Core settings</b></summary>

| Variable | Default | Purpose |
| --- | --- | --- |
| `ORCHIRAA_PROVIDER` | `ollama` | `ollama` or `openai_compatible` |
| `ORCHIRAA_MODEL` | `qwen3:8b` | Required installed model |
| `ORCHIRAA_OLLAMA_URL` | `http://127.0.0.1:11434` | Loopback origin, or `host.docker.internal` from a container |
| `ORCHIRAA_OPENAI_URL` | `http://127.0.0.1:1234/v1` | Local OpenAI-compatible server. Loopback or `host.docker.internal` only |
| `ORCHIRAA_OPENAI_API_KEY` | none | Bearer token if the local server needs one. Keep it secret |
| `ORCHIRAA_TIMEOUT_SECONDS` | 120 | Generation deadline, > 0 through 600 |
| `ORCHIRAA_MAX_GENERATION_TOKENS` | 1024 | Sent as `num_predict`, 1–32768 |
| `ORCHIRAA_THINKING_MODE` | `auto` | `auto`, `on` or `off` |
| `ORCHIRAA_UPLOAD_TIMEOUT_SECONDS` | 10 | Whole-body upload deadline, > 0 through 60 |
| `ORCHIRAA_MAX_BODY_BYTES` | 32768 | Raw byte cap, 64–1048576 |
| `ORCHIRAA_DATABASE_PATH` | `data/orchiraa.db` | Saved-run database |
| `ORCHIRAA_MODEL_MAX_ACTIVE` | 1 | Model tasks that may run at once, 1–4 |
| `ORCHIRAA_RUNS_MAX_SAVED` | 100 | Newest runs kept, 1–1000 |
| `ORCHIRAA_RESEARCH_QUICK_ANSWERS` | `true` | Answer pure arithmetic with the calculator and no model calls |
| `ORCHIRAA_APPROVAL_TIMEOUT_SECONDS` | 900 | Wait for tool-call approval, up to 86400. The wait holds the model slot |
| `ORCHIRAA_OTEL_ENDPOINT` | none | OTLP/HTTP collector. Loopback, `host.docker.internal` or `jaeger` only |

</details>

<details>
<summary><b>Security and access</b></summary>

| Variable | Default | Purpose |
| --- | --- | --- |
| `ORCHIRAA_API_TOKEN` | **required** | 32–256 printable characters without spaces. Keep it secret |
| `ORCHIRAA_ALLOWED_HOSTS` | `["127.0.0.1","localhost","::1"]` | Host names the backend answers to |
| `ORCHIRAA_CORS_ORIGINS` | `[]` | JSON list of exact browser origins |
| `ORCHIRAA_SESSION_HOURS` | 12 | Dashboard session length, 1–168 |
| `ORCHIRAA_RATE_LIMIT_PER_MINUTE` | 120 | Requests per client per minute, 10–10000 |
| `ORCHIRAA_SIGN_IN_ATTEMPTS` | 5 | Wrong tokens before lockout, 1–100 |
| `ORCHIRAA_SIGN_IN_WINDOW_MINUTES` | 15 | Counting window and lockout length, 1–1440 |
| `ORCHIRAA_VISITOR_RUNS_PER_HOUR` | 0 | Per non-admin account per rolling hour, 0–1000; 0 = no limit |
| `ORCHIRAA_SELF_REGISTRATION` | `true` | Let anyone who reaches the API create an account |
| `ORCHIRAA_REGISTRATION_ROLE` | `operator` | Role of later sign-ups: `operator` or `viewer` |
| `ORCHIRAA_ENVIRONMENT` | `development` | `production` in Compose; decides the API docs default |
| `ORCHIRAA_API_DOCS` | from environment | `public`, `admin` or `off`. `public` is refused in production |
| `ORCHIRAA_AUDIT_MAX_EVENTS` | 10000 | Audit events kept, 100–1000000 |

</details>

<details>
<summary><b>Knowledge and memory</b></summary>

| Variable | Default | Purpose |
| --- | --- | --- |
| `ORCHIRAA_EMBED_MODEL` | none | Embedding model, e.g. `nomic-embed-text`. Unset turns documents and memory off |
| `ORCHIRAA_KNOWLEDGE_MAX_UPLOAD_BYTES` | 2097152 | Largest upload, 1 KiB–8 MiB |
| `ORCHIRAA_KNOWLEDGE_MAX_DOCUMENTS` | 200 | Documents and memories kept, 1–2000 |
| `ORCHIRAA_KNOWLEDGE_MAX_CHUNKS` | 4000 | Passages kept, 1–20000. Oldest memories make room; uploads are never evicted |
| `ORCHIRAA_KNOWLEDGE_MIN_SCORE` | 0.3 | Lowest cosine similarity returned, 0–1 |
| `ORCHIRAA_MEMORY_ENABLED` | `true` | Remember completed saved runs |

</details>

<details>
<summary><b>Sequential workflow budgets</b></summary>

| Variable | Default | Limits |
| --- | --- | --- |
| `ORCHIRAA_WORKFLOW_MAX_TASKS` | 5 | 1–16 tasks per plan |
| `ORCHIRAA_WORKFLOW_MAX_MODEL_CALLS` | 6 | 2–17 attempts per workflow |
| `ORCHIRAA_WORKFLOW_TIMEOUT_SECONDS` | 300 | Positive, through 1800, includes all nodes |
| `ORCHIRAA_WORKFLOW_MAX_CONTEXT_CHARS` | 12000 | 2048–32000 per model input, including schema |

The caller can lower the task cap. One call is reserved for planning and the effective task cap shrinks to the remaining call budget; the step ceiling is that cap plus two.

</details>

---

## ✅ Verification and CI

```powershell
.\.venv\Scripts\python.exe -m pytest backend/tests -q -rs                      # offline suite
.\.venv\Scripts\python.exe -m pytest backend/tests -m live --live-ollama -q    # against your model
.\.venv\Scripts\python.exe -m pip check
```

The default suite exercises real routes and the Ollama adapter with in-memory HTTP responses; the opt-in suite uses the configured live model. Captured outputs, timings and diagnostics for every phase are in the [verification record](docs/PROGRESS.md).

[`ci.yml`](.github/workflows/ci.yml) runs on every push to `main`, every pull request and on demand:

| Job | What it checks |
| --- | --- |
| **backend** | Lock-file install, `pip check` and offline tests on Windows and Linux |
| **dashboard** | Typecheck, lint and browser tests against a mock backend |
| **images** | Builds both containers, starts them hardened, checks health, `401`, hidden docs in production and security headers |
| **audit** | `pip-audit` and `npm audit --audit-level=high` |

Each run has read-only repository access and no secrets, and every action is pinned to a commit hash.

---

## 🗺️ Release highlights

| Version | What changed |
| --- | --- |
| **0.18.0** | Per-account privacy for runs and documents; admin-only templates; `ORCHIRAA_VISITOR_RUNS_PER_HOUR` for public demos |
| **0.17.0** | Agents know today's date; unaccepted findings publish with a "not fully verified" warning; default model `qwen3:8b` |
| **0.16.0** | Longer report time limit; checked findings published if the report fails; failed runs keep finished tasks |
| **0.15.0** | Admins switch research tools on and off; upload straight from the ask box |
| **0.14.0** | Calculator-only answers for plain arithmetic; supervisor call skipped for the last task |
| **0.13.0** | Email and password accounts; first account becomes admin |
| **0.12.0** | Fifteen-screen dashboard, workflow builder, agent studio, human approval of tool calls |
| **0.11.0** | Viewer, operator and admin roles; revocable sessions; audit log |

See the [roadmap](docs/ROADMAP.md) and [progress log](docs/PROGRESS.md) for earlier phases.

## 🧰 Tech stack

| Layer | Technology |
| --- | --- |
| Orchestration | LangGraph 1.3.4 |
| API | FastAPI 0.168.1 · Starlette 1.10.0 · Uvicorn 0.58.0 |
| Validation | Pydantic 2.14.4 · pydantic-settings 2.16.4 |
| Models | Ollama 0.40.22 · any OpenAI-compatible local server · nomic-embed-text |
| HTTP | HTTPX 0.28.1 |
| Storage | SQLite (standard library) |
| Documents | pypdf 7.4.1 |
| Observability | OpenTelemetry 1.46.2 · Jaeger 2.23.0 |
| Frontend | Next.js · Playwright |
| Delivery | Docker Compose · Caddy · Cloudflare Tunnel · GitHub Actions |
| Testing | Pytest 9.2.0 · AnyIO 4.16.0 |

Declared ranges live in [pyproject.toml](backend/pyproject.toml); the [Windows Python 3.11 lock](backend/requirements-win-py311.lock) pins resolved packages.

<a id="project-guide"></a>

## 📖 Project guide

| Document | Read it for |
| --- | --- |
| [Product specification](docs/PROJECT_SPEC.md) | Objectives and scope |
| [Architecture](docs/ARCHITECTURE.md) | Tracing a request through the code |
| [API contract](docs/API_CONTRACT.md) | Schemas and error handling |
| [Decisions](docs/DECISIONS.md) | Alternatives and trade-offs |
| [Roadmap](docs/ROADMAP.md) | Phase dependencies and acceptance criteria |
| [Progress](docs/PROGRESS.md) | Verified results, limitations and handoff |
| [Contributor instructions](AGENTS.md) | Ownership and shared workflow |

## 📄 License

All rights reserved. The project owner has not selected a distribution license — see [LICENSE](LICENSE).

<div align="center">
<br/>
<sub>Built with care by <a href="https://github.com/Kocherlasuhith12">Kocherlasuhith12</a> · <b>Multiple Agents. One Intelligence.</b></sub>
</div>
