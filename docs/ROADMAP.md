# Delivery roadmap

| Phase | Depends on | Deliverable and exit criteria |
| --- | --- | --- |
| 1 · Foundation | Python 3.11 and local development environment | Three documented endpoints, environment validation, a provider protocol, Ollama adapter, bounded requests, safe errors, passing offline tests and a recorded live result |
| 2 · Typed planning and sequential execution | Verified Phase 1.1 baseline | Delivered in 0.2.0. Verified ordered one-, two- and three-task LangGraph runs, strict plan and finding schemas, timeout and cancellation, and deterministic budget and coverage checks |
| 3 · Intelligent supervisor orchestration | Verified Phase 2 baseline | Local supervised routing, bounded revision, model-based review, structured reporting and execution traces. Recorded outcomes are in PROGRESS |
| 4 · Evidence-backed research | Verified 0.3.0 supervised workflow | Request-scoped research with authorized read-only tools, bounded in-memory evidence, validated evidence references and mandatory verification. Measure a one-task live run. |
| 5 · Operator and user experience | Stable step events and access model | Antigravity implements Next.js, TypeScript, Tailwind, shadcn/ui and React Flow. A user can follow live progress, inspect failed steps and approve an action. Browser tests exercise reconnect and error states |
| 6 · Operational readiness | Tested workflows, state and UI contracts | Complete in 0.9.0. Saved runs, token authentication, rate limits, CI, containers, deployment with rollback, provider switching, token accounting and OpenTelemetry (decisions 019–027) |
| 7 · Documents and memory | Saved runs and the research tool boundary | 0.10.0. Uploaded documents and recall of earlier runs as read-only research tools, with embeddings in the run database (decision 028). Verify a live run that cites a document and a later recall |
| 8 · Security and accounts | Saved runs and token authentication | 0.11.0. Accounts with viewer, operator and admin roles, server-side revocable sessions, an audit log, security headers, API docs by environment, and dependency audits in CI (decision 029) |
| 9 · Product dashboard and workflow studio | Accounts, saved runs and documents | 0.12.0. Fifteen screens from the owner's blueprint: landing, sign-in and sign-up, dashboard, playground, live monitor, evidence explorer, report viewer with Markdown and PDF export, knowledge base, tool registry, history, analytics, settings, workflow builder, agent studio and approval center. Templates, agent guidance and human approval of tool calls (decision 030). 0.13.0: sign-up and sign-in with an email and password, with the first account as admin (decision 031). 0.14.0: arithmetic answered by the calculator alone, and no supervisor call for the last task (decision 032) |
| 10 · Optimization and testing | Phase 9 | Planned last, with public deployment |
| 11 · Public deployment | Phase 10 | Planned last. Before going public, set `ORCHIRAA_REGISTRATION_ROLE=viewer` or turn sign-up off (decision 031) |

## Recommended next increment

Verify a live template run with approval against Ollama, then optimization and testing.
