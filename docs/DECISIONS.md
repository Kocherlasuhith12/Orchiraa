# Architecture decisions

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

Send a validated token budget to the adapter. Retain the existing timeout for generation and status probes so existing installations keep their timing behavior. An explicit thinking mode sends a boolean only when selected. Auto omits the field, which preserves model-specific defaults and compatibility with models that lack this control. The installed Qwen tag advertises thinking enabled by default. Operators can inspect capabilities with Ollama's model-show endpoint. [Ollama thinking controls](https://docs.ollama.com/capabilities/thinking)

Only final content is eligible for the public response. An empty final or inline thinking delimiter fails the generation. This can reject an answer that quotes a literal delimiter. The service performs one provider call per objective, including when the model exhausts its token budget.
