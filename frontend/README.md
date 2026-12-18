# Orchiraa dashboard

Runs research workflows and shows each agent step, the evidence and the cited report. It starts saved runs through the backend's `/api/v1/runs` routes. A reload or a dropped connection rejoins the run, and earlier runs can be reopened.

| Screen | Path | What it does |
| --- | --- | --- |
| Landing | `/` | Introduces Orchiraa and links to sign-in |
| Sign in | `/sign-in` | Email and password, the access token, or a new account from an email and password when sign-up is on |
| Dashboard | `/dashboard` | Quick actions, a one-line run box, totals and recent runs |
| Playground | `/playground` | Objective, examples, template and task limit |
| Live monitor | `/monitor?run=` | Status, workflow map, steps, plan, cancel and approval |
| Evidence | `/evidence?run=` | Filter and inspect each source, and where the report cites it |
| Reports | `/report?run=` | The cited report, Markdown download and print to PDF |
| Workflow builder | `/builder` | Templates: tools, task limit, revisions and approval rule |
| Agent studio | `/agents` | The six agents and their guidance, editable by admins |
| Approvals | `/approvals` | Pending tool calls to approve or reject, and past decisions |
| Knowledge base | `/knowledge` | Upload and delete documents, and see remembered runs |
| Tool registry | `/tools` | Each tool, its inputs, and whether it is local or uses the internet |
| History | `/history` | Saved runs with status filters and search |
| Analytics | `/analytics` | Totals and charts from the saved runs |
| Settings | `/settings` | Model status, account, password, and for admins accounts and the audit log |

Pages without `?run=` show the newest run. The palette is black, white and grays, dark by default and light when the system asks for it. Red marks only failures and green only a healthy backend. Text is Inter, numbers JetBrains Mono. The design reference is the Figma file "Orchiraa dashboard redesign" in the owner's drafts.

Setup and start commands are in the [main README](../README.md#open-the-dashboard).

| Command | Purpose |
| --- | --- |
| `npm run dev` | Start the dashboard at http://127.0.0.1:3000 |
| `npm run typecheck` | Check types |
| `npm run lint` | Check code style |
| `npm test` | Build the dashboard and run browser tests against a mock backend |

Run `npx playwright install chromium` once before the first test run. The tests need ports 3100 and 8010. They do not need Ollama or the backend. The mock backend keeps runs in memory and accepts a fixed test token.

Every page except the landing page asks for sign-in first, then keeps a session cookie. By default it calls port 8000 on the host name in the address bar, because the cookie belongs to one host name. Set `NEXT_PUBLIC_API_URL` to use another backend.
