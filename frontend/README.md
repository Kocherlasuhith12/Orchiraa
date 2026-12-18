# Orchiraa dashboard

Runs a research workflow and shows each agent step, the evidence and the cited report. It starts saved runs through the backend's `/api/v1/runs` routes. A reload or a dropped connection rejoins the run, and earlier runs can be reopened.

Setup and start commands are in the [main README](../README.md#open-the-dashboard).

| Command | Purpose |
| --- | --- |
| `npm run dev` | Start the dashboard at http://127.0.0.1:3000 |
| `npm run typecheck` | Check types |
| `npm run lint` | Check code style |
| `npm test` | Build the dashboard and run browser tests against a mock backend |

Run `npx playwright install chromium` once before the first test run. The tests need ports 3100 and 8010. They do not need Ollama or the backend. The mock backend keeps runs in memory and accepts a fixed test token.

The dashboard asks for the backend's access token, then keeps a session cookie. By default it calls port 8000 on the host name in the address bar, because the cookie belongs to one host name. Set `NEXT_PUBLIC_API_URL` to use another backend.
