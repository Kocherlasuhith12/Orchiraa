# Phase 02 · Multi-agent intelligence · 0.2.0

## Stabilization before Phase 3

Reproduced 78 offline passes with two live skips and two separate live passes in 41.97 s. The stabilized service adds route dependency injection, a full text-only provider fallback regression and a recursion ceiling regression. The offline result was 81 passed, two live skips, and pip check succeeded. Disconnecting the HTTP client can leave provider inference running until its deadline.

## Baseline and verification

Work began from clean commit d4a8e5d on main. The existing offline suite passed 47 tests with one live skip (0.70 s). The separate live single-agent test passed in 26.99 s against installed qwen3:4b. Configuration used Ollama, a 120-second provider deadline, 1024 generation tokens and auto thinking. Package integrity passed before and after the dependency change.

The Phase 2 offline suite passed 78 tests, failed 0 and skipped two opt-in live tests in 2.81 s. Coverage includes strict plan and finding validation, context limits, budget and state guards, exact ordering and counts, failure telemetry, cancellation, concurrency, timeout and legacy routes. All pinned versions matched the installed environment. OpenAPI exposes all four endpoints.

The complete suite with live Ollama enabled passed all 80 tests in 47.79 s (0 failed, 0 skipped). That run exercised both the original single-agent endpoint and a new one-task workflow through the real adapter.

## Live workflow results

Uvicorn served these POST requests over loopback TCP. The client validated each response schema, matched the execution ID to X-Request-ID, checked the original objective and exact ordered task IDs, and verified the model tag and counters. Times are application measurements and include waiting for local inference.

| Tasks | HTTP | Execution ID | Calls | Steps | Total ms | Analyst ms in order |
| ---: | ---: | --- | ---: | ---: | ---: | --- |
| 1 | 200 | 9739feaa-fedb-4ac9-b12d-3f89b6921ac6 | 2 | 3 | 19553 | 12030 |
| 2 | 200 | bbdad404-9450-43fc-8863-04cf86c3888f | 3 | 4 | 54741 | 18545, 17046 |
| 3 | 200 | c2f77c5a-0496-4bf9-8c13-00b7f9bb7edf | 4 | 5 | 84111 | 20624, 16635, 19888 |

The initial thinking-enabled one-task planner call returned 502 (execution 1f635c21-9b85-4047-9995-903ed167748a, 101831 ms). The two-task batch attempt that followed was interrupted to diagnose generation. Ollama's model-show endpoint reported thinking capability and default true. A direct constrained planner probe with a 24-token cap reproduced a length stop with zero final characters. With the same schema, explicit false and the normal 1024-token cap, Ollama returned a valid one-task plan in 91 generated tokens. That diagnostic establishes a failure mode; the first failed call's raw reply was not retained. The successful runs above used the final structured-call policy and the default resource limits.

## Captured response examples

Each JSON block is the actual response body. The plans and findings are model-generated. Latencies and identifiers come from the application.

<details><summary>1-task workflow · complete JSON response</summary>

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

</details>

<details><summary>2-task workflow · complete JSON response</summary>

```json
{
  "execution_id": "bbdad404-9450-43fc-8863-04cf86c3888f",
  "status": "completed",
  "objective": "Compare REST APIs and WebSockets in exactly two tasks: request-response and bidirectional communication.",
  "plan": {
    "objective": "Compare REST APIs and WebSockets in exactly two tasks: request-response and bidirectional communication.",
    "tasks": [
      {
        "task_id": 1,
        "title": "Compare request-response mechanism",
        "instruction": "Explain how REST APIs handle request-response interactions versus how WebSockets manage bidirectional communication in real-time.",
        "completion_criteria": "Provide a concise comparison highlighting key differences in request-response flow for REST and bidirectional data exchange for WebSockets."
      },
      {
        "task_id": 2,
        "title": "Analyze bidirectional communication capabilities",
        "instruction": "Describe the bidirectional communication model in WebSockets and contrast it with REST's unidirectional nature, focusing on real-time updates and state management.",
        "completion_criteria": "Detail how WebSockets enable real-time, two-way communication while REST relies on separate requests for each interaction, emphasizing state handling differences."
      }
    ]
  },
  "findings": [
    {
      "task_id": 1,
      "summary": "This task asks for a comparison between REST API request-response interactions and WebSocket bidirectional communication, focusing on their mechanisms and flow differences.",
      "key_points": [
        "REST APIs use HTTP requests and responses for stateless, synchronous communication where each request requires a separate response cycle.",
        "WebSockets establish a persistent connection for bidirectional, real-time communication, enabling continuous data exchange without new connection setup per message.",
        "REST handles request-response via standard HTTP methods (GET, POST, etc.) with clear state boundaries per transaction.",
        "WebSuses bidirectional data flow where both client and server can send messages independently without waiting for the other.",
        "REST is stateless and typically uses a single connection per request, while WebSockets maintain a single persistent connection for multiple exchanges."
      ],
      "criteria_met": true,
      "title": "Compare request-response mechanism",
      "model": "qwen3:4b",
      "duration_ms": 18545,
      "basis": "model_generated_analysis"
    },
    {
      "task_id": 2,
      "summary": "This task requires analyzing how WebSockets enable bidirectional communication for real-time updates compared to REST's unidirectional request-response model, with emphasis on state management differences.",
      "key_points": [
        "WebSockets establish a persistent, full-duplex connection for real-time two-way data exchange",
        "REST operates through stateless, separate HTTP requests and responses for each interaction",
        "WebSuses stateful communication through the connection itself rather than request headers",
        "REST requires client-initiated requests for each state change, leading to latency in real-time scenarios",
        "WebSockets maintain session state through the established connection, reducing overhead for frequent interactions"
      ],
      "criteria_met": true,
      "title": "Analyze bidirectional communication capabilities",
      "model": "qwen3:4b",
      "duration_ms": 17046,
      "basis": "model_generated_analysis"
    }
  ],
  "steps_executed": 4,
  "model_calls": 3,
  "duration_ms": 54741
}
```

</details>

<details><summary>3-task workflow · complete JSON response</summary>

```json
{
  "execution_id": "c2f77c5a-0496-4bf9-8c13-00b7f9bb7edf",
  "status": "completed",
  "objective": "Compare Python and TypeScript for AI development in exactly three tasks: model training, backend integration, and frontend delivery.",
  "plan": {
    "objective": "Compare Python and TypeScript for AI development in exactly three tasks: model training, backend integration, and frontend delivery.",
    "tasks": [
      {
        "task_id": 1,
        "title": "Model Training Comparison",
        "instruction": "Identify key differences in model training workflows between Python and TypeScript, focusing on framework support, data handling, and computational efficiency.",
        "completion_criteria": "List at least three specific technical differences in model training where Python and TypeScript are used, with concrete examples of frameworks or libraries for each."
      },
      {
        "task_id": 2,
        "title": "Backend Integration Comparison",
        "instruction": "Analyze backend integration requirements for AI services when using Python versus TypeScript, including API design, database interactions, and deployment considerations.",
        "completion_criteria": "Provide a comparison table with two rows (Python and TypeScript) showing at least two backend-specific differences in implementation and deployment practices."
      },
      {
        "task_id": 3,
        "title": "Frontend Delivery Comparison",
        "instruction": "Assess frontend delivery challenges and solutions when integrating AI models built with Python or TypeScript, emphasizing real-time data flow and user interface responsiveness.",
        "completion_criteria": "Describe one concrete scenario where Python and TypeScript would lead to different frontend delivery experiences, including specific technical trade-offs."
      }
    ]
  },
  "findings": [
    {
      "task_id": 1,
      "summary": "This task compares model training workflows between Python and TypeScript, focusing on framework support, data handling, and computational efficiency. The task requires identifying at least three specific technical differences with concrete examples.",
      "key_points": [
        "Python is the primary language for model training with frameworks like TensorFlow and PyTorch, while TypeScript is not used for model training due to its static typing and lack of native machine learning libraries.",
        "Data handling in Python uses libraries such as NumPy and Pandas for structured data, whereas TypeScript lacks direct equivalents for large-scale data processing in model training workflows.",
        "Computational efficiency in Python benefits from optimized libraries and integration with hardware accelerators (e.g., GPU via CUDA), but TypeScript does not have native support for such optimizations in model training contexts."
      ],
      "criteria_met": true,
      "title": "Model Training Comparison",
      "model": "qwen3:4b",
      "duration_ms": 20624,
      "basis": "model_generated_analysis"
    },
    {
      "task_id": 2,
      "summary": "Comparison of backend integration requirements for AI services between Python and TypeScript, focusing on API design, database interactions, and deployment considerations",
      "key_points": [
        "Python typically uses RESTful APIs with JSON payloads for backend integration, while TypeScript often employs GraphQL or custom API patterns for more complex data structures",
        "Python's database integration commonly uses SQL databases with ORM frameworks like SQLAlchemy, whereas TypeScript prefers NoSQL databases with MongoDB or TypeORM for type-safe interactions",
        "Python backend deployments often leverage containerization with Docker and cloud services like AWS, while TypeScript requires more complex build processes for deployment with tools like Webpack or Docker for full-stack integration"
      ],
      "criteria_met": true,
      "title": "Backend Integration Comparison",
      "model": "qwen3:4b",
      "duration_ms": 16635,
      "basis": "model_generated_analysis"
    },
    {
      "task_id": 3,
      "summary": "This task compares frontend delivery challenges when integrating AI models built with Python or TypeScript, focusing on real-time data flow and user interface responsiveness. It requires describing one concrete scenario where the two languages lead to different frontend experiences with specific technical trade-offs.",
      "key_points": [
        "Frontend delivery requires handling real-time data flow and user interface responsiveness",
        "Python models typically require backend integration for frontend delivery (e.g., via REST APIs or WebSockets)",
        "TypeScript can directly handle frontend interactions with AI models through client-side JavaScript frameworks",
        "Real-time scenarios may favor TypeScript for direct client-side processing to avoid latency from backend intermediaries",
        "Trade-offs include Python's robust backend support versus TypeScript's immediate client-side responsiveness"
      ],
      "criteria_met": true,
      "title": "Frontend Delivery Comparison",
      "model": "qwen3:4b",
      "duration_ms": 19888,
      "basis": "model_generated_analysis"
    }
  ],
  "steps_executed": 5,
  "model_calls": 4,
  "duration_ms": 84111
}
```

</details>

## Handoff

The workflow is local, stateless across HTTP requests, sequential and subject to per-run limits. Several concurrent users can still contend for one model. Findings can be weak even when the analyst reports that criteria are met. These three timings characterize this machine and these objectives. Phase 3 design can build on the state machine once it defines evidence provenance, verification and access boundaries.

Implementation changes target the working tree on main. This phase includes no remote publication.

---

# Phase 1.1 stabilization · 2026-12-17

Orchiraa 0.1.0 retained its three endpoints, single-agent service and provider contract. The independent review left live generation unverified. This handoff records a fresh run against the installed model.

## Changes and offline verification

The original offline suite passed 30 tests with one live skip. After the dotenv, generation and HTTP error changes, the same command passed 47 tests, failed 0 and skipped only the live test (3.94 s). The first run of the new lifespan regression expected a URL without its normalized trailing slash. The corrected assertion passed. Dependency integrity passed with `pip check`.

Regression coverage now includes strict prefixed settings in a shared dotenv, sanitized errors, malformed Content-Length, 404 and 405 envelopes, non-standard status preservation, status probe failures, untagged model resolution, configurable generation options, blank final content, and real HTTPX startup and shutdown without inference.

## Live HTTP verification

Uvicorn started on 127.0.0.1:8000. Health returned version 0.1.0. The status probe reported Ollama available and qwen3:4b installed. The Ollama server reported version 0.40.22. Its model-show endpoint advertised completion, tools and thinking, with a thinking default of true.

These three requests used the existing defaults of 1024 generation tokens, a 120-second timeout and auto thinking mode. Each completed over loopback HTTP. Client elapsed time includes HTTP handling. The service duration covers the provider call. The UUIDs matched the response headers.

| Objective | HTTP | Execution ID | Configured / serving model | Service ms | Client ms | Valid, nonempty |
| --- | --- | --- | --- | ---: | ---: | --- |
| Explain what an AI agent is in three sentences. | 200 | ae92ccbe-2cb2-48b2-8760-635305ab2dec | qwen3:4b / qwen3:4b | 27962 | 27966 | Yes |
| Explain the difference between an AI agent and an LLM. | 200 | 99f16f49-4c25-4324-8554-e5c8ec8aec92 | qwen3:4b / qwen3:4b | 112751 | 112761 | Yes |
| List three benefits of multi-agent systems. | 200 | 255e10cf-deda-41ff-be4e-9353c8db2b6a | qwen3:4b / qwen3:4b | 61703 | 61711 | Yes |

Median service duration was 61.703 s across these three requests. The second response ends mid-sentence. The API validated the envelope and text, and it has no finish-reason field to establish why generation stopped. Treat the answer as incomplete.

### Response 1 · Explain what an AI agent is in three sentences.

The following JSON string preserves the exact generated output, including line breaks and spaces.

```json
"An AI agent is an autonomous system that perceives its environment and takes actions to achieve specific goals. It interacts with the real world (or simulated environments) by observing inputs and generating outputs based on its internal reasoning and learned knowledge. Unlike passive systems, AI agents actively make decisions and perform tasks to maximize their objectives within defined constraints."
```

### Response 2 · Explain the difference between an AI agent and an LLM.

The following JSON string preserves the exact generated output, including line breaks and spaces.

```json
"Here's a clear, structured explanation of the difference between an **AI agent** and an **LLM (Large Language Model)**, designed to avoid common confusion while emphasizing their relationship:\n\n---\n\n### 🔑 Core Difference in 1 Sentence\n> **An LLM is a *type of AI model* (like GPT-4) that processes language. An AI agent is a *software system* that *uses* models (like LLMs) to autonomously complete tasks in the real world.**\n\n---\n\n### 🧠 Deep Dive: What Each Actually Is\n\n| **Concept**       | **Definition**                                                                 | **Key Characteristics**                                                                 | **Real-World Example**                                  |\n|--------------------|------------------------------------------------------------------------------|--------------------------------------------------------------------------------------|---------------------------------------------------------|\n| **LLM (Large Language Model)** | A *specific type of AI model* trained on massive text data to understand and generate human-like language. | - **Passive**: Only processes text (no actions).<br>- **Language-focused**: Handles text, not other data (e.g., images, code).<br>- **No autonomy**: Requires human prompts to respond.<br>- **Examples**: GPT-3.5, Claude 3, Llama 3. | *ChatGPT answering \"What's the capital of France?\"* → **Just the language model responding**. |\n| **AI Agent**       | A *complete software system* that **autonomously** performs tasks by interacting with the real world (e.g.,"
```

### Response 3 · List three benefits of multi-agent systems.

The following JSON string preserves the exact generated output, including line breaks and spaces.

```json
"Here are three key benefits of **multi-agent systems (MAS)**, explained concisely and clearly:\n\n1. **Distributed Problem Solving**  \n   MAS decompose complex problems into smaller, manageable tasks that can be solved *in parallel* by specialized agents. This avoids bottlenecks, accelerates computation, and enables solutions to large-scale problems (e.g., traffic optimization, supply chain management) that would be infeasible for a single agent.\n\n2. **Scalability and Flexibility**  \n   Systems can dynamically scale up or down by adding/removing agents without redesigning the entire architecture. Agents can also adapt to new tasks or environmental changes (e.g., adding a new agent for a sudden demand spike in a smart grid), making MAS highly responsive to evolving real-world conditions.\n\n3. **Robustness and Fault Tolerance**  \n   If one agent fails or becomes unresponsive, others can often compensate or reroute tasks. This redundancy ensures system continuity even in unreliable environments (e.g., disaster response robots, healthcare monitoring systems), reducing the risk of total failure.\n\nThese benefits make MAS particularly valuable in real-world applications where complexity, adaptability, and resilience are critical—such as robotics, e-commerce, healthcare, and autonomous systems."
```

## Live integration and failure investigation

The first opt-in test at the original defaults failed (1 failed, 47 deselected in 109.08 s). The status probe succeeded. Orchiraa returned 502 on generation after 108.607 s with request ID `f95e78ce-fd74-42d8-9778-f31384366284`. Ollama logged an upstream HTTP 200 for chat. Raw replies are not retained, so the exact failed validation on that first request is unknown.

Direct diagnostic calls used the live test's objective and inspected only completion metadata. At the default budget, a repeat stopped normally after 229 generated tokens and produced 70 final characters. With an explicit false thinking flag, this installed model returned inline thinking tags in the content field. The adapter rejects such content. With a one-token cap, Ollama returned HTTP 200, a length stop, one generated token and zero final characters. A successful upstream status alone is insufficient to declare a usable generation.

With process-local overrides of 3072 maximum generation tokens and 300 seconds, the unchanged opt-in test passed (1 passed, 0 failed, 47 deselected in 20.10 s). The original settings remain the defaults. Answer length, latency and completion vary between runs.

The final full suite at the original defaults, `python -m pytest backend/tests --live-ollama -q`, passed all 48 tests, with 0 failed and 0 skipped in 50.59 s. This includes fresh real generation through application lifespan and the Ollama adapter.

## Git baseline and Phase 2 readiness

The initial commit on main contains the reviewed foundation. Inspect it with `git log --max-parents=0 --oneline`. The Windows account owns the workspace and the sandbox account owns its Git metadata. Git reproduced the dubious-ownership warning under the workspace owner's account. The owner approved command-scoped trust for the exact repository path. Author identity is supplied for this commit alone. No persistent exception or remote push is part of this baseline.

Git ignore checks covered the private dotenv, virtual environment, Python caches, log and temporary directories, key material and local model files. The public dotenv example is trackable. Staged paths and blobs were reviewed for credential patterns.

The stabilized service is ready to serve as a baseline for bounded Phase 2 development. Keep offline tests as the deterministic gate. A successful live response can still be cut short, and on this model a tight budget can leave the final answer empty. The workflow plan will need explicit validation of step completion. Phase 2 remains pending.

---

# Phase 01 handoff · 2026-12-17

**Orchiraa 0.1.0** · Foundation implemented and verified in the opened Orchiraa directory.

## Baseline and completed work

The workspace started empty and outside a Git repository. Initialized `main`. Detected Windows, Python 3.11.9, Node 24.16.0, Git 2.54.0.windows.1 and Ollama 0.40.22. The Python launcher did not enumerate the interpreter and Ollama's CLI was outside this shell's PATH. Direct Python invocation and the loopback Ollama API worked. The installed model list included `qwen3:4b`.

Created the application factory, typed API contracts, configuration, request limits, structured logs, provider boundary, Ollama adapter, single-agent service and tests. Added repository ownership rules and shared documentation. Frontend, orchestration, agent roles, tools, infrastructure and CI have reserved directories.

## Verification record

All commands ran from the repository root using `.\.venv\Scripts\python.exe`.

| Check | Observed result |
| --- | --- |
| `-m pytest backend/tests -q -rs` | 30 passed, 0 failed, 1 skipped in 0.28 s. The skip was the opt-in live test |
| `-m pytest backend/tests --live-ollama -q` | 31 passed, 0 failed, 0 skipped in 29.68 s, including real generation |
| `-m pip check` | No broken requirements |
| Uvicorn on 127.0.0.1:8000 | Successful startup and HTTP 200 from /health, version 0.1.0 |
| GET /api/v1/system/status | ollama available, qwen3:4b installed |
| POST /api/v1/agents/run over TCP | HTTP 200, qwen3:4b, execution 8f624832-8871-43f4-8112-92f42c5cdc89, measured generation 32421 ms |

The suite covers validation, error envelopes, byte limits with and without Content-Length, slow uploads, missing model configuration, CORS, provider injection, response parsing, status probing, connection failures, timeouts and a real local completion. During review, added coverage for a denied browser preflight and its JSON error envelope.

## Known limits and next steps

* Local, single-request execution with a generation budget of 1024 tokens. A model can reach the limit or produce inaccurate text. Completed means the provider returned a finished response.
* Local Ollama is the sole adapter. Model selection trades off latency, memory and answer quality. A timeout ends the backend's wait; model-server resource release is controlled by Ollama.
* Results return directly to the caller. Logs carry correlation and timings, with no durable run history, queue, retries, token telemetry, source verification or progress stream.
* The service assumes a trusted local machine. CORS controls browser access. Shared or public deployment needs an access-control design, concurrency limits and operational monitoring.
* License selection remains with the owner. Git contains a working tree ready for review.
* Next scoped work is a typed, bounded planner and analyst workflow. See ROADMAP before changing the v1 contract. Phase 2 implementation is pending.
