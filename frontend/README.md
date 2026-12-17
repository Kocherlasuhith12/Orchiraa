# Orchiraa dashboard

Runs a research workflow and shows each agent step, the evidence and the cited report. It reads live progress from the backend's `/api/v1/workflows/research/stream` route.

Setup and start commands are in the [main README](../README.md#open-the-dashboard).

| Command | Purpose |
| --- | --- |
| `npm run dev` | Start the dashboard at http://127.0.0.1:3000 |
| `npm run typecheck` | Check types |
| `npm run lint` | Check code style |
| `npm test` | Build the dashboard and run browser tests against a mock backend |

Run `npx playwright install chromium` once before the first test run. The tests need ports 3100 and 8010. They do not need Ollama or the backend.

Set `NEXT_PUBLIC_API_URL` to use a backend other than http://127.0.0.1:8000.

If Playwright reports "No tests found", check whether the repository is inside OneDrive. OneDrive turns synced files into reparse points, which Playwright skips. Keep the repository outside OneDrive to avoid this.
