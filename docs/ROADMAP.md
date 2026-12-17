# Delivery roadmap

| Phase | Depends on | Deliverable and exit criteria |
| --- | --- | --- |
| 1 · Foundation | Python 3.11 and local development environment | Three documented endpoints, environment validation, a provider protocol, Ollama adapter, bounded requests, safe errors, passing offline tests and a recorded live result |
| 2 · Typed planning and sequential execution | Working Phase 1 service and stable contract | Introduce LangGraph for a bounded planner → analyst workflow. Define typed plan, task and run state. Validate planner output before dispatch. Tests cover ordering, invalid plans, cancellation or step failure and a hard step budget |
| 3 · Supervision and evidence | Typed tasks and deterministic execution tests | Add supervisor routing, dependency-aware parallel tasks, registered research tools, analysis, verification and reporting. Require scoped tool inputs, evidence attribution, approval for external effects and an auditable action record. Demonstrate rejection of an unregistered tool |
| 4 · Persistence and retrieval | Defined state, evidence and identity boundaries | Add PostgreSQL, pgvector, retrieval and scoped memory when workflows need them. Introduce Redis for a measured coordination need. Verify access boundaries, replay and recovery across restarts |
| 5 · Operator and user experience | Stable step events and access model | Antigravity implements Next.js, TypeScript, Tailwind, shadcn/ui and React Flow. A user can follow live progress, inspect failed steps and approve an action. Browser tests exercise reconnect and error states |
| 6 · Operational readiness | Tested workflows, state and UI contracts | Provider switching, measured token accounting, OpenTelemetry, authentication and authorization, rate limits, Docker, CI and deployment. Verify failure recovery, secrets handling, observability and a deployment rollback |

## Recommended next increment

Start Phase 2 with a small typed plan containing an objective, ordered tasks and explicit completion criteria. Set hard limits on task count and provider calls. Build the sequential workflow with mocked planner and analyst results first. Compare its execution trace with one live local run. Preserve the v1 single-agent endpoint as a regression baseline. Each later phase requires its own scope decision.
