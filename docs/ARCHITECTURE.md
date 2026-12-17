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
6. **Provider I/O** · The adapter posts one user message to Ollama with streaming disabled and an operator-configured token budget (default 1024). Auto thinking mode delegates to the installed model. HTTPX yields control while Ollama computes. The adapter validates final assistant content and maps it to the small `Generation` result. The status route separately lists model tags, which checks installation without loading weights. [Ollama chat](https://docs.ollama.com/api/chat) · [Ollama model list](https://docs.ollama.com/api/tags)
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

## Path to multiple agents

A future planner can produce a typed plan and an analyst can consume one task from it. A supervisor can choose the next node using explicit workflow state. Each node can depend on the same provider interface. Branching, retries and a durable event stream need their own design and acceptance tests. The current execution ID supplies a starting point for correlating future step events.

Read the implementation in order: schemas/api.py, api/routes.py, services/execution.py, providers/base.py, providers/ollama.py, then api/boundary.py. All paths in this sequence are under backend/app.
