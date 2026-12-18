# How Orchiraa executes an objective

## Component boundaries

```mermaid
flowchart LR
    C[API client] --> B[Request limits and correlation ID]
    B --> R[FastAPI route and Pydantic schema]
    R --> S[ExecutionService]
    S --> P[ModelProvider protocol]
    P --> O[OllamaProvider]
    O -->|HTTPX over loopback| M[Ollama model server]
    R -->|status probe| P
    E[Environment settings] --> F[Application factory and lifespan]
    F --> O
```

## Follow a successful run

1. **Startup** · Uvicorn invokes `create_app` in `backend/app/main.py`. Settings validate once. FastAPI's lifespan context opens one async HTTPX client, makes an adapter available to requests and closes the client on shutdown. An offline provider still permits an application health check.
2. **Transport** · The ASGI boundary in `api/boundary.py` sees raw byte chunks. It checks declared and actual size, enforces an upload deadline, and forwards the bounded body. A server-generated UUID follows the request. Cross-origin browser access requires an explicitly configured origin.
3. **Validation** · FastAPI binds the JSON object to `RunRequest`. Pydantic trims whitespace, requires a genuine string with 1–8000 characters and rejects unknown fields. Failure ends the request before inference. FastAPI also publishes the typed contract in OpenAPI and validates typed responses.
4. **Dependency injection** · The route declares that it needs an `ExecutionService` with `Depends(get_service)`. FastAPI resolves the service's provider dependency from application state. The service receives it through its constructor. Tests can change that binding independently of routing or service code.
5. **Execution** · The service starts a monotonic timer and awaits `provider.generate(objective)`. The protocol in `providers/base.py` defines generation and model availability. Any implementation with those operations and types can satisfy the contract. The service uses the generated text and reported model to build the response.
6. **Provider I/O** · The adapter posts one user message to Ollama with streaming disabled and an operator-configured token budget (default 1024). On the single-agent endpoint, auto thinking mode delegates to the installed model. HTTPX yields control while Ollama computes. The adapter validates final assistant content and maps it to the small `Generation` result. The status route separately lists model tags, which checks installation without loading weights. [Ollama chat](https://docs.ollama.com/api/chat) · [Ollama model list](https://docs.ollama.com/api/tags)
7. **Response** · The execution ID is also the request ID. Duration measures the service call in whole milliseconds, including provider I/O. The JSON request log measures a wider interval including upload and response handling. These measurements can differ.

## Follow a failed run

```mermaid
sequenceDiagram
    participant C as Client
    participant A as API
    participant S as Service
    participant O as Ollama adapter
    C->>A: Valid objective
    A->>S: run(objective, request ID)
    S->>O: generate(objective)
    O-->>S: ProviderTimeout
    S-->>A: Propagate typed error
    A-->>C: HTTP 504, provider_timeout, request ID
```

The adapter translates network errors and invalid replies into domain exceptions. The HTTP handler chooses the public status and fixed message. Unexpected exceptions produce a generic 500 and a log with the exception type. Lookup by request ID joins the client's error and the server log. A status probe reports its own observed state so a caller can distinguish an offline server from a missing model.

## How the tests replace inference

`test_service.py` supplies an async mock with the provider's interface. It checks the service in isolation. The API tests instead keep the real adapter and give HTTPX a `MockTransport`. A handler receives the actual outbound request and returns a controlled response or raises a network exception. This exercises serialization, validation and error mapping without model weights. One test supplies known clock readings to verify the units of elapsed time. The marked live test exercises real application lifespan and the actual provider, with no output fixture.

## Sequential workflow · 0.2.0

```mermaid
flowchart LR
    START --> P[Plan and validate]
    P --> A[Check budgets and analyze one task]
    A -->|Tasks remain| A
    A -->|All processed| F[Check findings and finalize]
    F --> END
```

A **node** is an async function that reads the current state and returns field updates. An **edge** chooses which function runs next. Here the conditional edge compares the task cursor with the plan length. One successful N-task run executes N+2 nodes and makes N+1 provider calls. START, END and routing decisions consume zero application steps. LangGraph also has a recursion limit as a final guard. [LangGraph graph API](https://docs.langchain.com/oss/python/langgraph/graph-api)

| State fields | Writer | Meaning |
| --- | --- | --- |
| execution_id, objective, max_tasks, max_model_calls, max_steps | Service at initialization | Request identity, original input and fixed ceilings |
| plan | Planner node | Typed plan with consecutive integer IDs starting at 1 |
| task_results, current_task_index | Analyst node | Append one finding, advance one position |
| model_calls, step_count | Node wrappers | Calls increment at dispatch, steps on node entry. A failed attempt stays counted in failure logs |
| status | Service, then finalizer | Starts running. Completion requires a matching finding for every task |

The service creates a fresh graph instance and state for each request. Its total deadline encloses compilation and execution. Each model node applies the provider deadline too. Failure or cancellation of the service coroutine stops dispatch. Losing the client connection alone does not guarantee that Uvicorn will cancel an in-flight model call. JSON events carry IDs, timing and counters. Local trace suppression prevents the graph SDK from exporting prompts through ambient tracing configuration.

Both agents take a ModelProvider through their constructors. The adapter can implement an optional structured method to pass a JSON schema to Ollama. Other providers receive a bounded schema in the prompt. Each agent independently validates the returned raw JSON. The planner checks the original objective and effective task cap. The analyst receives one task plus as many recent summaries as fit, newest first. Required input that cannot fit fails before dispatch. Only the application attaches the served model, title, elapsed time and correlation ID. [Ollama structured outputs](https://docs.ollama.com/capabilities/structured-outputs)

Before each analyst call, the graph checks that the recorded findings form the exact processed prefix and enough calls and steps remain for the rest. Finalization checks exact coverage and completion flags. A true flag is the model's assessment. Independent evidence verification belongs to a later phase.

## Supervised workflow · 0.3.0

Each request owns one in-memory run and a sequential LangGraph. A node completes before the next node sees its state. The planner establishes the task IDs. The supervisor receives a bounded list of eligible action/ID pairs and titles. Its decision is schema-checked and matched against the current list; the destination node checks again. Registered graph edges define the complete dispatch table.

```mermaid
flowchart LR
    Start --> Planner --> Supervisor
    Supervisor --> Analyze --> Supervisor
    Supervisor --> Verify --> Supervisor
    Supervisor --> Revise --> Supervisor
    Supervisor --> Report --> Finalize --> End
```

### Task lifecycle

```mermaid
stateDiagram-v2
    [*] --> pending
    pending --> analyzed: analyze_task
    analyzed --> accepted: accepted verdict
    analyzed --> revision_required: revision_required verdict
    revision_required --> analyzed: authorized revise_task
    accepted --> [*]
```

A pending task may be selected in any order. A task with a finding awaits review. Acceptance requires met criteria, no outstanding issues and a null revision instruction. Rejection requires an issue and a nonblank instruction. A completed report requires the latest accepted finding for every original task, valid review history, and exact call and step counts.

The supervised service logs `supervised.started` followed by `supervised.finished` or `supervised.failed`. These events carry the execution ID, status, elapsed milliseconds, dispatched call count and step count. Failures add a safe error code, including `cancelled` for caller cancellation.

Report generation measures the serialized prompt and schema together. It first includes the full objective, task IDs, titles, summaries, key points and deduplicated limitations from accepted reviews. Under pressure it reduces summary length and the number of key points per task. The smallest representation retains the full objective, every task ID and title, each first key point and every accepted-review limitation. If that exceeds the configured character budget, the service returns `workflow_context_exceeded` before report dispatch. The response retains full accepted findings and review limitations.


### Agent communication

```mermaid
flowchart TB
    Planner -->|validated plan| State[Per-execution state]
    State -->|eligible actions and task titles| Supervisor
    Supervisor -->|validated selection| State
    State -->|one task and optional feedback| Analyst
    Analyst -->|finding| State
    State -->|task and current finding| Reviewer
    Reviewer -->|verdict and feedback| State
    State -->|accepted findings and limitations| Reporter
    Reporter -->|validated report| State
```

### Revision loop

```mermaid
flowchart LR
    Review -->|changes requested| Allowance{Revision available?}
    Allowance -->|yes| Supervisor --> Revise --> Reroute[Supervisor] --> Review
    Allowance -->|no| Failure[Correlated domain error]
    Review -->|accepted| Eligible[Other tasks or report]
```

A revision uses the original task, previous finding and verifier feedback. The analyst can change the finding while the application preserves its ID and counts the revision. Successful runs retain rejected reviews alongside the later acceptance. An unresolved terminal rejection emits trace metadata and returns a domain error. Public errors contain no review text.

The service records one bounded event per executed node, including failed nodes in logs. A supervisor's event identifies its selected task. The next event shows which agent executed. Finalization is deterministic and costs one step and zero model calls. Elapsed times use a monotonic clock. The graph runs with external tracing disabled. HTTP disconnects do not guarantee immediate cancellation of in-flight inference.

## Future routing

A supervisor can choose the next node using explicit workflow state. Each node can depend on the same provider interface. Branching, retries and a durable event stream need their own design and acceptance tests. The current execution ID supplies a starting point for correlating future step events.

Read the implementation in order: schemas/api.py, api/routes.py, services/execution.py, providers/base.py, providers/ollama.py, then api/boundary.py. All paths in this sequence are under backend/app.

## Research workflow

Each POST creates one ResearchWorkflow and a fresh ToolExecutor. The graph owns control flow. The model may choose a pending task or propose a registered call. The next graph node is always selected by application code. The first research generation proposes a bounded batch of tool calls. The second summarizes their results. The analyst interprets the results against the task criterion. The verifier checks that interpretation and may request a revision. An accepted finding is required for each task before reporting.

```mermaid
flowchart LR
  Plan --> Route --> Select --> Execute --> Summarize --> Analyze --> Verify
  Verify -->|revise within budget| Analyze
  Verify -->|pending tasks| Route
  Verify -->|all accepted| Report --> Finalize
```

### Tool execution lifecycle

```mermaid
flowchart LR
  Proposal --> Registered{Registered and enabled?}
  Registered -->|yes| Validate --> Budget --> Dispatch --> ValidateOutput --> Collect
  Registered -->|no| Error
```

Each registration supplies its argument and result types, description, availability, network classification, deadline and handler. The registry rejects duplicate names. Model-generated names cannot import modules or call arbitrary functions. The executor counts an attempt at dispatch, including subsequent failures and cancellations. Invalid proposals consume a model call and terminate the workflow before tool dispatch. There are no automatic retries.

### Evidence collection

```mermaid
flowchart LR
  Result --> SourceFields --> CapturedExcerpt --> SHA256
  SHA256 --> Record
  RunID --> Record
  TaskID --> Record
  CallID --> Record
  Record --> RequestLocalCollection
```

Each record carries its capture time and a fresh random identifier. The digest covers exactly the UTF-8 encoding of the returned excerpt after normalization and truncation. A search snippet is a partial view of a source. Hashing supports later comparison of that captured excerpt. It supplies no authority about the underlying claim.

### Evidence-aware verification

```mermaid
flowchart LR
  Finding --> Resolve{IDs in this run and task?}
  Resolve -->|no| Reject
  Resolve -->|yes| Review
  Review -->|issues and instruction| Revise
  Review -->|criteria met| Accepted --> CitedReport --> ResolveSources
```

The finalizer receives a report only after all tasks have accepted findings. The service checks typed section references, task coverage and source ownership, then attaches source records itself. A model can still misinterpret a legitimate excerpt. Prompt instructions help separate data and instructions. Tool permissions, destinations and citations are enforced in code.

### Network security boundary

```mermaid
flowchart LR
  Query --> FixedAdapter --> AllowedHost --> PublicDNSCheck --> PinnedAddress
  PinnedAddress --> TLSHostname --> BoundedRead --> ValidatedSnippet
```

A tool can send a search query only to its fixed HTTPS API. DNS results must be public, including any IPv4 address embedded in an IPv6 transition address. The connection uses a checked address with the original hostname for TLS and Host. Clients ignore proxy environment variables and disable redirects. The reader accepts an uncompressed body up to 65,536 bytes. Result URLs are provenance data and are never followed. The API adapters follow the [MediaWiki search contract](https://www.mediawiki.org/wiki/API:Search) and [Brave Web Search contract](https://api-dashboard.search.brave.com/documentation/services/web-search).

### Research budgets

For N tasks and V total revisions, a successful run uses 2 + 5N + 2V model calls. The fixed calls are planning and reporting. Each task needs routing, tool selection, research synthesis, analysis and verification. A revision repeats analysis and verification. Graph steps equal model calls plus N executor nodes and one deterministic finalizer. Each executor node dispatches one to three tools serially within server limits. The selector leaves one call available for each remaining task. Admission checks the worst case using V = N times the per-task revision cap. With two tasks and one permitted revision per task, reserve 16 model calls and 19 steps. The default ceilings are 24 calls and 48 steps. Per-run deadlines and evidence limits can still stop an admitted run.

Research contexts include the serialized prompt and output schema. Reports shorten per-task summaries and excerpts together while retaining the first full key point, cited IDs and review limitations. Required context that exceeds the cap fails before generation. The published response retains full captured excerpts. The research run and stream routes keep all state for the length of the request.

## Containers

```mermaid
flowchart LR
  Browser -->|127.0.0.1:3000| Dashboard[dashboard container]
  Browser -->|127.0.0.1:8000| Backend[backend container]
  Backend -->|host.docker.internal:11434| Ollama[Ollama on the host]
  Backend --> Volume[(orchiraa-data volume)]
```

`compose.yaml` builds `backend/Dockerfile` and `frontend/Dockerfile`. The browser calls both containers directly, so the dashboard container never talks to the backend. The backend health check calls `/health` inside the container, and the dashboard starts only after the backend is healthy. Stopping the stack sends SIGTERM through `init`, and the normal shutdown marks active runs interrupted. See decision 023.

### Deploy, rollback and restore

```mermaid
flowchart LR
  Build[build images tagged by commit] --> Stop[stop old version] --> Backup[back up database] --> Start[start new version] --> Check{checks pass?}
  Check -->|yes| Record[record current and previous]
  Check -->|no| Previous[start previous version] --> Recheck{checks pass?}
  Recheck -->|no| Restore[operator runs restore.ps1]
```

`infrastructure/common.ps1` holds the shared steps. `Start-Release` runs `docker compose up` with `IMAGE_TAG` set and then `Test-Release`. Authenticated checks run Python inside the backend container. Backups and restores run in a short-lived container from the backend image, with the data volume and `data\backups` mounted. See decision 024.

## Authentication · 0.7.0

`api/boundary.py` checks every request before routing: first the Host name against `ORCHIRAA_ALLOWED_HOSTS`, then a Bearer token or session cookie, unless the path is open. `core/security.py` holds the checks and signs session values. The sign-in route in `api/routes.py` sets the cookie. A router-level `HTTPBearer` dependency only adds the Authorize button to `/docs`; it enforces nothing. Tests set a known token and host list through environment variables in `conftest.py`.

## Limits · 0.8.0

`core/limits.py` holds three small classes. The request boundary applies `RateLimit` right after the host check, before authentication, so floods without credentials are limited too. `SignInGuard` counts wrong tokens from the boundary and the sign-in route. `ModelSlots` is created with the app, not in its lifespan, so tests without lifespan still have it. Model routes hold a slot through a FastAPI dependency. `RunManager` takes a slot when a run starts and returns it in the done callback.

## Saved runs · 0.6.0

```mermaid
flowchart LR
  Start[POST /runs] --> Manager[RunManager]
  Manager -->|background task| Workflow[ResearchWorkflow]
  Workflow -->|each progress event| Store[(RunStore, SQLite)]
  Store --> Reader[GET /runs/ID/events]
  Manager -->|wake readers| Reader
  Cancel[POST /runs/ID/cancel] --> Manager
```

`services/runs.py` owns active runs. Starting one creates the database row, then a task that runs `report_research`, the same function the stream route uses. Every event is saved, then readers are woken. A reader is a loop: take the run's wake-up signal, send saved events after its cursor, and wait for the signal or a heartbeat. Readers never affect the run.

A done callback settles every run task, including one cancelled before it ran. If the run has no final event, the callback writes `run_cancelled` after a cancel request or `run_interrupted` during shutdown, then frees the run's slot. Application shutdown cancels active runs before the provider client closes. At startup, rows still marked running come from a crash and are marked interrupted. `storage/runs.py` holds all SQL. Tests replace the database path with a temporary file, including live tests.
