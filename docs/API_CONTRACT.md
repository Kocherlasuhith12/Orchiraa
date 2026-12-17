# HTTP API · 0.1.0

Default base URL is `http://127.0.0.1:8000`. Interactive docs are at `/docs`; machine-readable OpenAPI is at `/openapi.json`. The application generates a UUID and returns it as `X-Request-ID` on endpoint responses. Requests are stateless.

## GET /health

No body. Returns **200** while the application can answer HTTP requests. This endpoint performs no model I/O.

```json
{"status":"ok","version":"0.1.0"}
```

## GET /api/v1/system/status

No body. Probes the configured server's model list and returns **200** with its observations. The configured model and provider are the only configuration values exposed.

```json
{"provider":"ollama","model":"qwen3:4b","provider_status":"available","model_status":"installed"}
```

| provider_status | model_status | Interpretation |
| --- | --- | --- |
| available | installed or missing | Model list fetched and parsed |
| unavailable | unknown | Connection could not be established |
| timeout | unknown | Probe exceeded the deadline |
| error | unknown | Other transport, HTTP or payload failure |

## POST /api/v1/agents/run

Send `application/json` with exactly one field. `objective` is a strict string, trimmed, of 1–8000 characters. The raw body limit applies separately in bytes, including JSON syntax and encoding. Client-supplied model overrides and tool names are rejected.

```json
{"objective":"In one sentence, explain the role of a planner in a research workflow."}
```

**200** returns a completed execution. This response was observed during the Phase 1 HTTP smoke test.

```json
{
  "execution_id": "8f624832-8871-43f4-8112-92f42c5cdc89",
  "status": "completed",
  "output": "The planner strategically designs the research pathway to ensure efficient execution, resource alignment, and avoidance of critical missteps before the research begins.",
  "model": "qwen3:4b",
  "duration_ms": 32421
}
```

The execution UUID equals the response's request ID. Output is the final assistant message text. Model is the serving tag in the provider reply. Duration is a nonnegative integer in milliseconds measured around generation. A repeat POST is a new execution. There is no idempotency key or lookup endpoint.

Generation settings belong to the operator. Supplying a token cap, thinking mode or timeout in the public JSON request produces a 422. The adapter selects only `message.content` for output. Empty or whitespace-only final text, or inline Qwen thinking tags in that field, produce a sanitized 502 even when Ollama marks the response done. Separate thinking fields are discarded. The response schema contains no token counters.

## Errors

All application errors share an `error` object with three required fields.

| Field | Type | Meaning |
| --- | --- | --- |
| code | string | Stable identifier for client handling |
| message | string | Sanitized public explanation |
| request_id | UUID string | Correlates with the response header |

| HTTP | Code | Trigger |
| --- | --- | --- |
| 400 | invalid_length | Invalid Content-Length reaching the application |
| 400 | cors_denied | Rejected preflight when an origin allowlist is configured |
| 408 | upload_timeout | Upload exceeded the configured deadline |
| 413 | body_too_large | Declared or received bytes exceed the configured cap |
| 415 | unsupported_media_type | POST without application/json |
| 422 | invalid_request | Invalid JSON, missing, invalid or extra fields |
| 404 / 405 | http_error | Unknown path or unsupported method |
| Other application HTTP exception | http_error | Retains the original status and headers. For a non-standard status the message is "HTTP request failed." |
| 500 | internal_error | Unexpected application failure |
| 502 | provider_failure | Invalid upstream response, status or transport failure |
| 503 | provider_unavailable | Connection to Ollama failed |
| 503 | model_missing | Ollama returned 404 on chat |
| 504 | provider_timeout | Generation exceeded the configured deadline |

The HTTP server can reject invalid network traffic before the application receives it. A format error at that boundary follows the server's protocol handling. Invalid operator settings fail startup before routes become available.
