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
