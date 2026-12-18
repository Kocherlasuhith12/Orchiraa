# Delivery roadmap

| Phase | Depends on | Deliverable and exit criteria |
| --- | --- | --- |
| 1 · Foundation | Python 3.11 and local development environment | Three documented endpoints, environment validation, a provider protocol, Ollama adapter, bounded requests, safe errors, passing offline tests and a recorded live result |
| 2 · Typed planning and sequential execution | Verified Phase 1.1 baseline | Delivered in 0.2.0. Verified ordered one-, two- and three-task LangGraph runs, strict plan and finding schemas, timeout and cancellation, and deterministic budget and coverage checks |
| 3 · Intelligent supervisor orchestration | Verified Phase 2 baseline | Local supervised routing, bounded revision, model-based review, structured reporting and execution traces. Recorded outcomes are in PROGRESS |
| 4 · Evidence-backed research | Verified 0.3.0 supervised workflow | Request-scoped research with authorized read-only tools, bounded in-memory evidence, validated evidence references and mandatory verification. Measure a one-task live run. |
| 5 · Operator and user experience | Stable step events and access model | Antigravity implements Next.js, TypeScript, Tailwind, shadcn/ui and React Flow. A user can follow live progress, inspect failed steps and approve an action. Browser tests exercise reconnect and error states |
| 6 · Operational readiness | Tested workflows, state and UI contracts | Provider switching, measured token accounting, OpenTelemetry, authentication and authorization, rate limits, Docker, CI and deployment. Verify failure recovery, secrets handling, observability and a deployment rollback |

## Recommended next increment

Phase 6 added saved research runs in 0.6.0 (decision 019) token authentication in 0.7.0 (decision 020) and rate limits in 0.8.0 (decision 021). CI runs the offline checks on every push (decision 022). Compose runs the backend and dashboard in containers, with Ollama on the host (decision 023). Scripts deploy to this PC with a database backup, an automatic rollback and a separate restore, each tested in a drill (decision 024). Provider switching, token accounting and OpenTelemetry remain.
