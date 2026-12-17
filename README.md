# Orchiraa

**Multiple Agents. One Intelligence.**

Orchiraa is an AI engineering portfolio project for orchestrating research and analysis. Version **0.1.0 · Phase 01** delivers the first runnable slice. Submit an objective to a typed HTTP endpoint, execute it against a local Ollama model and receive the generated text, serving model, execution ID and measured duration.

## Start from the folder open in Antigravity

Use **PowerShell in the repository root**. The backend reads `.env` from the working directory. Use Python 3.11. The commands use the virtual environment's executable directly and work without PowerShell activation.

```powershell
python --version
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -c backend/requirements-win-py311.lock -e './backend[test]'
if (!(Test-Path .env)) { Copy-Item .env.example .env }
```

With the prepared workspace, start at the next block. For a fresh Ollama setup, start the Ollama Windows app, then run `ollama pull qwen3:4b` once if the model is missing. If PowerShell cannot find the CLI, use `& "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe" list` and substitute `pull qwen3:4b` for `list` when required. The backend talks to the HTTP server, so the CLI's PATH entry is optional.

```powershell
(Invoke-RestMethod http://127.0.0.1:11434/api/tags).models.name
.\.venv\Scripts\python.exe -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000 --no-access-log
```

Open the interactive API at [localhost on port 8000](http://127.0.0.1:8000/docs). Use a second PowerShell terminal for requests. Ctrl+C in the server terminal shuts down the backend.

```powershell
$api = 'http://127.0.0.1:8000'
Invoke-RestMethod "$api/health"
Invoke-RestMethod "$api/api/v1/system/status"
$body = @{ objective = 'Explain multi-agent AI systems in two sentences.' } | ConvertTo-Json
Invoke-RestMethod "$api/api/v1/agents/run" -Method Post -ContentType 'application/json' -Body $body
```

The first model call may spend time loading weights. If status shows `missing`, compare the configured tag with the installed list. If it shows `unavailable`, start Ollama and check its loopback port. A missing model setting fails application startup. Restart the backend after editing configuration.

## Configuration

Process environment variables take precedence over root `.env`. Copy the example before the first start. Phase 1.1 filters dotenv entries by the `ORCHIRAA_` prefix. You can keep other applications' settings in the same file. Orchiraa validates its own entries at startup, including unknown prefixed keys in that file.

| Variable | Example or default | Purpose |
| --- | --- | --- |
| ORCHIRAA_PROVIDER | ollama | Provider selection, currently one adapter |
| ORCHIRAA_MODEL | qwen3:4b | Required installed model, taken from the example |
| ORCHIRAA_OLLAMA_URL | http://127.0.0.1:11434 | Loopback HTTP(S) origin for the provider |
| ORCHIRAA_TIMEOUT_SECONDS | 120 | Generation deadline in seconds, above 0 through 600. Also bounds status probes and HTTPX I/O |
| ORCHIRAA_MAX_GENERATION_TOKENS | 1024 | Integer generation budget sent to Ollama as num_predict, from 1 through 32768 |
| ORCHIRAA_THINKING_MODE | auto | auto uses the model default. on and off request the corresponding Ollama boolean |
| ORCHIRAA_UPLOAD_TIMEOUT_SECONDS | 10 | Whole body upload deadline, above 0 through 60 |
| ORCHIRAA_MAX_BODY_BYTES | 32768 | Raw byte cap, configurable from 64 through 1048576 |
| ORCHIRAA_CORS_ORIGINS | [] | JSON list of exact browser origins, e.g. ["http://localhost:3000"] |

## Verification

Ollama 0.40.22 reports `qwen3:4b` with a thinking default of true and advertised values of `[true]`. Auto preserves that behavior. Use an explicit mode only on a model that supports the desired setting. A token budget can expire before a thinking model produces its final answer. Orchiraa returns a sanitized 502 for empty final content. [Ollama thinking controls](https://docs.ollama.com/capabilities/thinking)

Run from the root. The default suite exercises real routes and the Ollama adapter with in-memory HTTP responses. The opt-in suite exercises the configured live model and fails if it cannot complete a generation.

Phase 1.1 passed 47 offline tests, with the live test skipped. Three live HTTP requests returned nonempty answers from `qwen3:4b`. The second ended mid-sentence. After an initial 502, the opt-in test passed with a larger budget, and the final full suite passed all 48 tests at the original defaults. Full outputs, timings and diagnostics are in the [verification record](docs/PROGRESS.md).

```powershell
.\.venv\Scripts\python.exe -m pytest backend/tests -q -rs
.\.venv\Scripts\python.exe -m pytest backend/tests -m live --live-ollama -q
.\.venv\Scripts\python.exe -m pip check
```

## Dependencies

| Component | Verified version | Purpose |
| --- | --- | --- |
| Python | 3.11.9 | Runtime and async deadlines |
| FastAPI / Starlette | 0.168.1 / 1.10.0 | Routing, dependency injection, ASGI middleware and OpenAPI |
| Pydantic / pydantic-settings | 2.14.4 / 2.16.4 | Validate API payloads, provider replies and environment settings |
| HTTPX | 0.28.1 | Async provider client and in-memory test transport |
| Uvicorn | 0.58.0 | Local ASGI server |
| Pytest / AnyIO | 9.2.0 / 4.16.0 | Test discovery and async test execution |
| Ollama | 0.40.22 | Separate local model server |

Declared ranges and the test extra live in [pyproject.toml](backend/pyproject.toml). The [Windows Python 3.11 snapshot](backend/requirements-win-py311.lock) pins resolved runtime and test packages. Setuptools builds the editable project. The frontend and graph engine have reserved directories.

## Project guide

* [Product specification](docs/PROJECT_SPEC.md) · objectives and scope
* [Architecture](docs/ARCHITECTURE.md) · trace a request through the code
* [API contract](docs/API_CONTRACT.md) · schemas and error handling
* [Decisions](docs/DECISIONS.md) · alternatives and trade-offs
* [Roadmap](docs/ROADMAP.md) · phase dependencies and acceptance criteria
* [Progress](docs/PROGRESS.md) · verified results, limitations and handoff
* [Contributor instructions](AGENTS.md) · ownership and shared workflow
