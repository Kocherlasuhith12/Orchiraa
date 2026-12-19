# Working on Orchiraa

Orchiraa turns a research objective into a traceable collaboration between specialized agents. Version 0.18.0 runs single-agent, sequential, supervised and evidence-backed research, with documents and run memory, email accounts and audit, and a dashboard with workflow templates, agent guidance, approvals and tool switches. A run whose report cannot be written publishes its checked findings, and a finding the reviewer never accepts is published marked not fully verified. Accounts that are not administrators see only their own runs and documents. Keep changes to each route compatible with its documented contract. Use the roadmap and the owner's current phase to determine scope.

## Ownership

| Area | Primary owner | Coordination |
| --- | --- | --- |
| backend/app, backend/tests, backend packaging | Codex | Share API changes before frontend integration |
| Agent engine, provider adapters, backend security, infrastructure, .github | Codex | Add dependencies only with an implemented use case |
| frontend, UX, workflow visualization, browser tests | Antigravity | Consume the documented API and correlate errors by request ID |
| README, AGENTS, docs and shared contracts | Both | Read current changes, agree on overlapping edits and record handoffs in PROGRESS |

## Architecture and coding

* Routes validate input and select a service. Services depend on the provider protocol. Keep Ollama payloads inside its adapter.
* Keep typed interfaces small. Prefer async I/O for upstream calls. Close clients in lifespan. Preserve the public contract or describe a versioned change.
* Use descriptive Python names, structured schemas and explicit errors. Measure real execution. Only report metadata a provider or the runtime supplied.
* Keep this repository independently installable. Introduce graph, storage, frontend and deployment dependencies in their respective phases.

## Workflow for both assistants

1. Read PROGRESS, the phase acceptance criteria and relevant decisions. Inspect `git status --short --branch` and relevant diffs. Read untracked files before editing.
2. Identify owned files and shared contracts. Coordinate overlapping work with the other contributor through the owner or a handoff. Preserve all unrelated or uncommitted work.
3. Make a scoped change, run affected tests, then the offline suite from the README. Keep external calls opt-in. Add focused coverage for changed behavior and failure paths.
4. Update API_CONTRACT for observable behavior, ARCHITECTURE or DECISIONS for changed boundaries, README for setup, and PROGRESS for verification and pending work.
5. Review changes and secret exclusions before handoff. Record exact commands, counts and any unavailable checks. Leave destructive cleanup and publication to the owner unless explicitly authorized.

## Security and definition of done

Validate and bound request bodies, restrict origins and provider destinations, and enforce timeouts. Logs may contain IDs, route templates, durations and status. Exclude prompts, outputs, credentials and raw upstream errors. Never put keys in source or commit .env. Treat model output as untrusted text. Research tools require explicit registration, validated inputs, read-only permissions, per-run budgets and metadata-only audit events.

A change is done when the documented entry point works, offline tests pass, optional checks have an honest result, errors respect the public contract, and the docs and handoff match the implementation.
