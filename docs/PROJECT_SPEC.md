# Product specification

**Orchiraa · Multiple Agents. One Intelligence.**

## Objective

Help a user investigate a complex question using coordinated specialist agents. A completed research report should connect each finding to permitted evidence and expose enough execution history for the user to understand how it was produced. The platform is standalone.

## User journeys

**Implemented in 0.3.0.** A user can request a supervised run that dynamically routes analysis and review, revises within a fixed allowance and returns an accepted report with execution metadata. All findings are local model-generated analysis.

**Implemented in 0.2.0.** A local user submits a bounded research objective. A planner produces an ordered plan and an analyst returns one model-generated finding for each task. The response includes measured calls, steps and duration.

**Implemented in 0.1.0.** A local developer checks liveness, checks whether the configured model is installed, submits one objective and receives a completed run or a traceable error. The developer can replace the provider in a test and reproduce the API without running inference.

**Research workflow target.** The orchestrator receives an objective. A planner decomposes it into tasks with dependencies. A supervisor assigns research tasks, a research agent requests approved sources through a registered tool agent, and an analysis agent converts the evidence into findings. A verification agent checks support and completion criteria. A report agent assembles the output. The user follows progress and approves controlled external actions when required.

## Functional requirements

| Phase 1 capability | Observable outcome |
| --- | --- |
| Service liveness | Independent of model availability |
| Model readiness inspection | Provider and model status are distinct |
| Single-agent execution | One validated objective produces one model call and a structured response |
| Configurable model | An operator switches installed models through configuration |
| Failure diagnosis | Stable HTTP status, error code and request ID |

Future capabilities include supervisor routing, sequential and parallel execution, structured plans, registered tools, RAG, memory, human approvals, visual graphs, real-time monitoring, traces, recovery, provider switching and measured token use.

## Quality requirements

* Repeatable local development on Windows, with a pinned Python dependency snapshot.
* Input size and time bounds, restricted CORS, sanitized errors and metadata-only logs.
* Independently testable provider and service boundaries, with offline tests by default.
* Documentation shared across backend and frontend owners. API changes include updated examples and acceptance checks.
* Add persistence, operational security and deployment gates as dedicated roadmap work. Phase 1 targets a trusted local machine.

Fine-tuning and standalone evaluation platforms are outside the product scope.


## Phase 4 research

Deliver a separate research workflow that collects request-scoped evidence using explicitly registered read-only tools. The supervisor selects a pending task. The research agent proposes calls, and the executor checks and records actual dispatch. Analysis and mandatory review consume captured evidence. Every published source is resolved from this run. Runs cannot resume across restarts. See API_CONTRACT for the endpoints and ARCHITECTURE for the control flow.
