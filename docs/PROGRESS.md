# Phase 11 · Public deployment · 0.15.0

## A proxy and Cloudflare Tunnel · 2026-12-20

Scope chosen by the owner: Cloudflare Tunnel, with sign-up as operators (decision 034).

- `compose.yaml` adds `proxy` (Caddy 2.10, pinned by digest) on 127.0.0.1:3000 in front of the dashboard and the API, and two cloudflared services (2025.11.1, pinned): `tunnel` for a named tunnel under the `public` profile and `quick-tunnel` for a trial address under `quick-tunnel`. The dashboard is no longer published itself. The backend trusts forwarded headers, which the proxy sets from `Cf-Connecting-Ip` only.
- The built dashboard calls the API on its own address. `npm run dev` still calls port 8000, and `NEXT_PUBLIC_API_URL` still overrides both, as the browser tests do.
- `deploy.ps1` waits for the proxy to be healthy and checks `/health` through it.

| Check | Result |
| --- | --- |
| Config | `docker compose config` and `caddy validate` passed |
| Frontend | typecheck and lint clean |

Pushed in `31328c8`. The first deploy failed: the proxy exited with "exec /usr/bin/caddy: operation not permitted", because the caddy binary carries the NET_BIND_SERVICE file capability and `cap_drop: [ALL]` removed it from the bounding set. The automatic rollback started the old images with the new compose file, which still had the failing proxy, so it failed too and exited 2; the dashboard on port 3000 was down for a few minutes while the backend stayed up. The run database had no schema change, so no restore was needed. Adding back only that capability fixed the start. Checking the running proxy then showed it served any host name: Caddy sorts `respond` after `handle`, so the host check never ran. A `route` block now keeps the written order.

Both fixes were pushed in `06e6e78`. `deploy.ps1 -AllowDirty` deployed it as `06e6e7879426-dirty-20261219133935`, with only the blank line in `backend/tests/test_live.py` uncommitted. It backed up 10 runs and exited 0, including the new proxy checks.

| Check on the deployed proxy | Result |
| --- | --- |
| Pages and API on http://localhost:3000 | dashboard 200, `/health` ok with 0.15.0, runs without sign-in 401 |
| Host names | `evil.example.com` 400, `abc-def.trycloudflare.com` 200, `localhost` and `127.0.0.1` 200 |
| Visitor address | A failed sign-in with `Cf-Connecting-Ip: 203.0.113.7` was audited from 203.0.113.7. One with only `X-Forwarded-For: 198.51.100.99` was audited from the Docker gateway, so the header was ignored |
| Event stream | A "2 + 3" run, started and followed through the proxy, streamed `text/event-stream` from run_started to run_completed. It ended within 0.02 s, so this does not show events arriving one by one during a long run |

Not yet done: a tunnel. A quick tunnel would put the app on a public address, and a named one needs the owner's Cloudflare account and domain.

# Phase 10 · Optimization and testing · 0.18.0

## A workspace with a live topology and run trace · 2026-12-20

The owner asked for a layout from a reference image, in the existing theme. The sidebar now has five places (Workspace, Runs, Build, Approvals, Resources), with the model chip, Settings and an account menu at the bottom. A new Resources page links every other screen. The workspace shows the run totals and Analytics at the top, the ask box, a Live Agent Topology map with zoom controls, and a Run Trace panel on wide screens with Live Trace, Evidence and Report tabs. Both follow the chat's question, or else the running or newest run. Frontend only; the API is unchanged.

Typecheck and lint clean. Playwright 30 passed, 1 failed: "a reload returns to the active run" also fails on the previous commit, a timing issue in the test, not this change.

## Public quick tunnel and shorter passwords · 2026-12-20

Deployed b2337bd (0.18.0): deploy.ps1 exit 0, 18 runs backed up, schema 7, the admin still sees all 18 runs. `ORCHIRAA_VISITOR_RUNS_PER_HOUR=3` was appended to `.env` at the owner's request, without reading the file, and the backend was recreated: the container reports 3.

The owner approved a quick tunnel for this session only, started with `--profile quick-tunnel` and no `.env` change, so a redeploy ends it. Through the public trycloudflare.com address: health 0.18.0, home and sign-in 200, `/api/v1/runs` 401 without a session. A phone-sized headless browser signed in, and got a Secure, HttpOnly session cookie and "Ready. qwen3:8b, 6 of 6 tools available".

The owner found 12 characters too long for new accounts. New and changed passwords are now 8–100 characters. Sign-in still accepts up to 256, so no account is locked out. Backend 334 passed, 7 skipped; Playwright 31 passed.

## Private work per visitor and an hourly allowance · 2026-12-19

Before opening a public demo, a review found that every account shared one workspace. The owner chose "private per visitor" and "a clear busy message". Decision 037 has the reasoning.

* Schema 7 records an owner on runs and documents. Accounts that are not administrators list, open, follow, cancel and delete only their own; anyone else's answer as not found. Their runs search only their own documents and memories, and approvals follow the run's owner.
* Only administrators create, change or delete templates. The builder says so to other accounts.
* `ORCHIRAA_VISITOR_RUNS_PER_HOUR` (default 0, off) limits each non-admin account's starts of model work per rolling hour, answering 429 `run_quota_reached` with the minutes left. A busy model's refusal costs nothing.
* The busy message now says "The model is answering another question. Try again in a few minutes." The dashboard says answers take 3 to 8 minutes, and tells visitors that only they and the admins see their questions.

Backend: 334 passed, 7 skipped, including 8 new tests in `test_visitors.py`. Frontend: tsc and lint clean, Playwright 31 passed. Not deployed yet. To turn the allowance on, the owner adds `ORCHIRAA_VISITOR_RUNS_PER_HOUR=3` (or another number) to `.env`.

## Live check of 0.17.0 and two fixes · 2026-12-19

Deployed b8e8d48: deploy.ps1 exit 0, 14 runs backed up, health 0.17.0, status `qwen3:8b` installed. In a browser through the proxy, "What is the capital of Australia?" completed in 208 s with Canberra, one Wikipedia source, no date caveat and no unverified warning. That run showed two faults, now fixed:

* The report title was "Task Execution Summary". The report writer is now told to make the title the answer itself.
* After an answer finished, its sources stayed behind the sticky ask box. The chat now scrolls when an answer finishes, to a marker below the ask box. A new browser test checks that the sources end up above the ask box.

Backend 326 passed, 7 skipped. Frontend: tsc and lint clean, Playwright 31 passed. Not deployed yet.

## Dates, unverified findings and the qwen3:8b default · 2026-12-19

Started from the owner's report that "population of India in 2026" returned 2021 data as current, and that asking again repeated it. Decision 036 has the reasoning.

* The planner, analyst and reviewer get `current_utc_date` and `years_asked`. The planner keeps the years asked and plans no date-checking task. The analyst dates figures that change over time. The reviewer asks for a revision when old data is presented as current, but only for what the same evidence allows.
* A finding the reviewer still questions after the last revision is published with its issues as "Not fully verified" caveats, instead of failing the run with `workflow_revision_exhausted`. The chat answer and the report page show them above the answer.
* `qwen3:8b` is the default in `.env.example` and the README. The owner changed the local `.env`.

Model benchmark on this PC (i5-1340P, 15.6 GB, CPU only), with the adapter's settings: JSON schema, temperature 0, thinking off. Scripts and raw results stayed outside the repository.

| Measure | qwen3:4b | qwen3:8b |
| --- | --- | --- |
| Passage questions answered correctly (12 answerable, 4 not) | 5 of 16 | 16 of 16 |
| Supporting quotes copied exactly | 0 of 12 | 12 of 12 |
| Unanswerable questions declined | 4 of 4 | 4 of 4 |
| Valid structured output | 16 of 16 | 16 of 16 |
| Output speed | 11.6 tokens/s | 6.2 tokens/s |
| Memory when loaded (`ollama ps`) | 3.2 GB | 5.9 GB |

In a first version of the passage test, the schema asked for `found` before the answer, and `qwen3:4b` answered "not found" to all 12 answerable questions. Putting the quote first fixed that for `qwen3:8b`, and helped `qwen3:4b` only once. The v1.2 document answers should keep the quote first.

Research runs through the backend, five questions with checkable answers:

| Run | 0.16.0 rules, qwen3:4b | Date rules, qwen3:8b | 0.17.0, qwen3:8b |
| --- | --- | --- | --- |
| 17 × 23 + 4 | 395, calculator only, 0 s | 395, 0 s | 395, 0 s |
| Eiffel Tower completed | 1889, 113 s | 1889, 343 s | 1889, 334 s, hedged |
| Capital of Australia | Canberra, 154 s | failed, revisions exhausted | Canberra, 422 s, with a needless date caveat |
| Days from 2026-01-01 to 2026-12-19 | failed, revisions exhausted | failed, revisions exhausted | completed, but no number: the model checked the date and did not calculate |
| Population of India in 2026 | failed, revisions exhausted | failed, revisions exhausted | 1.414 billion as of July 2021, said plainly that no 2026 figure was found |

After the last run, the analyst's date rule was narrowed to figures that change over time, because it put a date caveat on Canberra. That change was not run live.

Offline: backend 326 passed, 7 skipped. Frontend: `tsc` and `lint` clean, Playwright 30 passed, including a new test for the warning.

Still open: the model does not chain the date and calculator tools for date arithmetic. Answers are hedged more than they need to be. A run takes 5 to 8 minutes on qwen3:8b.

## Live checks of 0.15.0 · 2026-12-19

Done on the deployed containers, through the proxy at http://localhost:3000 where a page was involved.

| Check | Result |
| --- | --- |
| CI | The latest push, `fe789a1`, passed every job. `31328c8` failed only in Backend (windows-latest), at Test. Its log needs a GitHub sign-in and was not read. The backend suite then passed three times in a row on this Windows PC, 322 passed and 7 skipped each time, so the flaky test is not identified yet |
| Template with approval | A template "Live approval check" (calculator only, approval always) ran "Use the calculator to multiply 17 by 23." The approval request for `17 * 23` came after 24 s. It was approved, and the run completed in 105 s with 6 model calls and 1,873 tokens |
| Tool switch | Date and time went from 6 of 6 on to 5 of 6, stayed off after a reload, and was switched back on |
| Upload | The dashboard's Documents button added `live-check.md` (201), indexed in 1 chunk with nomic-embed-text and searchable. The test document was deleted afterwards. Documents are on in the deployment now |
| Chat | "Use the calculator to add 148 and 257." answered in place on the dashboard after 9 steps, citing the calculator. After 8 s the answer already showed the Plan step as working, so progress reaches the page through the proxy while the run goes on |

Found: on 2026-12-18 a run asking for the population of India finished both tasks with accepted reviews, then failed with `provider_timeout` at the report step after 6 min 17 s. The report call passed the 120-second limit of every model call, and the checked work was lost. Also found: a long answer's last line can sit behind the sticky ask box. Not fixed yet.

## The report gets its own time limit, and checked work is kept · 2026-12-19

Decision 035. The owner asked for all three fixes.

- The report's model call may take `ORCHIRAA_RESEARCH_REPORT_TIMEOUT_SECONDS` (300 by default) and never the last 5 seconds of the run. Providers take a per-call limit for this; every other call keeps `ORCHIRAA_TIMEOUT_SECONDS`.
- If the report still fails, the run completes with the accepted findings as its report: the objective as title, one section per task, the analyst's summaries and key points, and a first limitation that says the model did not finish the report. Links become `[link removed]`.
- `run_failed` carries `partial` with the accepted findings and their evidence. The chat and the live monitor show it as "Found before it stopped".
- With no tool available, the run routes refuse with 409 `no_tools_available` before taking the model slot. The dashboard warns under the ask box and links to the Tool registry.

| Check | Result |
| --- | --- |
| Backend | 325 passed, 7 skipped. New: a report that times out, cites wrongly or contains a link publishes the findings, and its call got the longer limit; a failed second task keeps the first task's finding; a run with no tool is refused on all three routes and saves nothing |
| Frontend | typecheck and lint clean; Playwright 29 passed. New: a failed answer shows what was found; with every tool off the dashboard warns and the run is refused |

Deployed the same day as commit a2161e5: deploy.ps1 exit 0, 12 runs backed up, health 0.16.0.

## The dashboard answers like a chat, and the sidebar closes · 2026-12-19

The owner wanted answers in the same window, as ChatGPT and Claude show them, and a sidebar that opens and closes.

- Dashboard: asking a question no longer opens the live monitor. The question appears as a bubble, and the answer under it shows what the agents are doing (current step, plan, sources found, the step list), then the cited report in place: title, summary, sections with numbered sources, findings, conclusion and source links. The steps fold into one line once the answer is written. Each answer can be copied or stopped, and links to the full report, evidence and workflow map. The ask box stays at the bottom for the next question, which waits until the current answer ends because one run uses the model at a time. The conversation is kept for the browser tab, so a reload returns to it; "New chat" goes back to the dashboard. Each question is still its own saved run: the agents do not see earlier answers, and the page says so.
- The model writes the report as one checked JSON object, so the report text appears when the report step ends, not word by word. The progress before it is live.
- Sidebar: a button beside the logo closes it on wide screens, and a button in the header opens it again. The choice is remembered in the browser. Phones keep the Menu button.

| Check | Result |
| --- | --- |
| Frontend | typecheck and lint clean, 27 browser tests passed. New: a dashboard question is answered in place, survives a reload and clears with New chat; the sidebar closes, stays closed after a reload and opens again. Screenshots against the mock backend checked the running and finished answer and the closed sidebar |

Pushed in `e80b7bc`; its CI run was not checked. `deploy.ps1 -AllowDirty` deployed it as `e80b7bc1fd6d-dirty-20261219034638`, with only the blank line in `backend/tests/test_live.py` uncommitted. It backed up 8 runs and exited 0. `/health` reported 0.15.0 and the dashboard answered 200. The chat and the sidebar were not tried on the deployed site.

## Working tool switches and a direct document upload · 2026-12-19

The owner found the tool registry looked read-only, and wanted the dashboard's Documents button to upload instead of opening the Knowledge page.

- Backend: `PUT /api/v1/tools/{name}` (admin) switches a research tool off or on for runs that start later. Schema version 6 adds `tool_settings`; `GET /api/v1/tools` gains `enabled`. Decision 033.
- Tool registry: each card has an on/off switch for administrators, a state of On, Off or Needs setup, and a count of tools on. Other roles see the switch disabled.
- Dashboard: Documents opens the file picker and uploads the chosen text, Markdown or PDF file at once. The file appears as a chip in the ask box, and errors such as documents being off show under it.

| Check | Result |
| --- | --- |
| Backend suite | 322 passed, 7 live skipped. New: a switched-off tool leaves the catalog and the next run's plan, unknown names get 404, non-booleans 422, non-admins 403, and both changes are audited |
| Frontend | typecheck and lint clean, 25 browser tests passed. New: the Documents button uploads through the file picker, and an administrator switches a tool off and on across a reload |

Documents stay off in the containers until `ORCHIRAA_EMBED_MODEL` is set in `.env`; until then the Documents button reports that.

Pushed in `0dc4abb`; its CI run was not checked. `deploy.ps1 -AllowDirty` deployed it as `0dc4abb94c4c-dirty-20261219030638`, with only the blank line in `backend/tests/test_live.py` uncommitted. It backed up 7 runs and exited 0, and the backend upgraded the run database to schema version 6 on start. `/health` reported 0.15.0 and the dashboard answered 200. The switches and the upload were not tried on the deployed site.

## Shorter reviews and no failure after a revision · 2026-12-19

Scope chosen by the owner: faster research runs. Profiling on this CPU-only machine (qwen3:4b, about 10 output tokens per second, thinking already off) showed that generating output takes almost all of a run's time, and the review was the longest output.

| Change | Effect |
| --- | --- |
| The review schema allows one `criteria_results` entry and at most 2 `limitations` | The reviewer had written four invented criteria for a task's single criterion. Review output fell from 150 to 300 tokens to 89 to 107 |
| A finding that reports `criteria_met: false` gets a review schema with only the `revision_required` branch | The reviewer accepted a correct finding marked unmet 3 times out of 3, which failed the run with `research_output_invalid` after 100 s or more. 2 of 3 profiling runs had failed this way. Given only the revision branch, it returned a valid revision request 2 times out of 2 |

| Check | Result |
| --- | --- |
| Backend suite | 321 passed, 7 live skipped. New: the provider schema bounds both lists, and a finding reporting unmet criteria leaves only the revision branch, then is accepted after its revision |
| Live runs with the shorter review, "What is 17 multiplied by 23? Use the calculator." | The first run failed as described above, which led to the second change. The next 6 runs completed in 72 to 119 s with 6 model calls and 1,861 to 2,354 tokens, against 110 to 140 s before. 3 more runs with a forced revision round completed in 90 to 99 s with 7 model calls |

Pushed in `37ad868`. CI run [50366558326](https://github.com/Kocherlasuhith12/Orchiraa/actions/runs/50366558326) passed all five jobs, including the Windows backend. `deploy.ps1 -AllowDirty` then deployed it as `37ad86818508-dirty-20261219003421`. The only uncommitted change was a blank line in `backend/tests/test_live.py`, which is not in the images. It backed up 7 runs and exited 0. `/health` reported 0.14.0 and the dashboard answered 200. No live research run was made on the deployed backend.

## Black and gray redesign of the dashboard · 2026-12-19

The owner found the dashboard too plain and asked for a black, ChatGPT-like look without orange and red. The design was mocked up, imported into a Figma file in the owner's drafts, and then built. The frontend is Antigravity's area; the owner asked Claude to build it, so this entry is the handoff.

- Palette: black, white and grays in dark and light mode. Red marks only failures, green only a healthy backend. White primary buttons, a soft light behind the top of each page, Inter for text and JetBrains Mono for figures. The logo is monochrome.
- Shell: a "New research" button at the top of the sidebar, the account and Sign out at its bottom, and the backend status as a pill in the header.
- Dashboard: a large ask box that sends on Enter, with a template choice, a link to documents and suggestions under it; four totals; recent runs; the agent team from `/api/v1/agents`; items waiting for approval. Loading shows placeholders instead of text.
- Run lists everywhere show a status dot, then time, duration, template and tokens on a second line. The working stage on the live map pulses.

| Check | Result |
| --- | --- |
| Dashboard | typecheck and lint clean, 22 browser tests passed. A long run title first widened the phone layout to 494 px; the dashboard grid now lets its columns shrink |
| Screens | dashboard, playground, analytics, history, landing and live monitor checked in screenshots in dark and light mode against the mock backend |

Pushed in `f31c197`; its CI run was not checked. `deploy.ps1 -AllowDirty` deployed it as `f31c1977e74a-dirty-20261219011914`. The only uncommitted change was a blank line in `backend/tests/test_live.py`, which is not in the images. It backed up 7 runs and exited 0. Signed in as the owner, the deployed dashboard showed the new design with the saved runs: 7 runs, 2 completed, a 29% success rate, the recent runs and the agent team. The Failed total now counts only failed runs and lists the 5 cancelled or interrupted ones under it. The old dashboard counted interrupted runs as failed.

Then the other screens followed. On the live monitor, each stage on the map carries its agent's icon and a check when done, the arrows into the working stage move, the status has a dot, and the time, model calls and tokens sit in one pill. Each step in the list has a status dot. The playground uses the same ask box as the dashboard, with the template and task limit inside it. History has rounded filters, a search field with an icon, status dots and loading placeholders. "Internet" labels on tools, templates and approvals are gray instead of red, as is the count of waiting approvals, so red marks only failures. The sign-in page has the same soft light. Typecheck and lint were clean, and 22 browser tests passed. A later style-only fix shrank the map labels so "Choose tools" fits on one line; the tests were not rerun after it.

Pushed in `0f0381c`; its CI run was not checked. `deploy.ps1 -AllowDirty` deployed it as `0f0381c3f7b0-dirty-20261219013220`, with only the blank line in `backend/tests/test_live.py` uncommitted. It backed up 7 runs and exited 0. Signed in as the owner, the deployed live monitor showed the "add 2 + 3" run with the new status card, the agent icons and checks on the map, and "Choose tools" on one line.

The owner asked that the landing page's "Start a research run" and "Open the dashboard" lead to sign-in, not straight into the app with a remembered session. Both now open the sign-in page with the destination as `next`. When a session already exists, that page names the account and offers "Continue" or "Use another account", which signs out and shows the form. A new browser test covers this; 23 browser tests passed.

Pushed in `9f0a237`; its CI run was not checked. `deploy.ps1 -AllowDirty` deployed it as `9f0a2370c642-dirty-20261219014744`, with only the blank line in `backend/tests/test_live.py` uncommitted. It backed up 7 runs and exited 0. On the deployed site, signed out, "Open the dashboard" opened `/sign-in?next=%2Fdashboard` and signing in as the owner led to the dashboard. Signed in, "Start a research run" opened `/sign-in?next=%2Fplayground`, which named the owner's account with Continue and Use another account.

# Phase 09 · Product dashboard and workflow studio · 0.14.0

## Fewer model calls for simple questions · 2026-12-18

See decision 032. The owner saw "add 2 + 3" take 7 model calls and 1,819 tokens. An objective that is only arithmetic now goes straight to the calculator with no model calls, and the supervisor no longer asks the model when one task is left. The live monitor shows stages a finished run never visited as "Skipped".

| Check | Result |
| --- | --- |
| Backend suite | 320 passed, 7 live skipped. New: 9 phrasings that take the shortcut, 10 that do not (extra words, refused expressions, over 200 characters), a run that never calls the model, the setting turned off, and a template run whose approval still pauses the calculator call while a template without the calculator gets the full workflow. Model-call counts in older tests fell by one per run |
| Flaky test | `test_telemetry.py` failed when a random hex ID contained "391", the result it checks spans for. It now looks for "= 391" and "is 391", which IDs cannot contain. This probably explains the Windows CI failure of `11c7944` |
| Dashboard | typecheck and lint clean, 22 browser tests passed. New: "2 + 3" finishes with 0 model calls, "Run tools" done and the agents skipped |
| Live Ollama | `test_live_research_calculation` passed with 6 model calls instead of 7, 1 tool call, 9 steps and 2,515 reported tokens in 140 s |

Pushed in `143a4e3`. CI run [50355372877](https://github.com/Kocherlasuhith12/Orchiraa/actions/runs/50355372877) passed all five jobs. `deploy.ps1` then deployed the clean commit: it backed up 6 runs, both containers ran `143a4e31e15b` healthy, `/health` reported 0.14.0, and it exited 0 in 91 s. Signed in as the owner, a saved run of "add 2 + 3" on the deployed backend completed in 20 ms with 0 model calls, 0 tokens, 1 tool call and the answer "2 + 3 = 5". The same objective took 7 model calls, 1,819 tokens and 89 s on 0.13.0.

## Email sign-up and sign-in · 2026-12-18

See decision 031. The owner could not sign in to the deployed 0.12.0: no account existed, sign-up was off, and usernames could not be email addresses. New accounts now use an email and a password of 12 or more characters, and sign in with the same two. Sign-up is on by default. The first account becomes an admin, and later ones become operators (`ORCHIRAA_REGISTRATION_ROLE`). The API keeps the `username` field, so no schema change or migration is needed. The sign-in page, the admin's new-account form and the dashboard greeting use the email.

| Check | Result |
| --- | --- |
| Backend suite | 298 passed, 7 live skipped. `test_studio.py` replaces the sign-up test with two: sign-up off, invalid and weak input, the first account as admin in lower case, sign-out and sign-in again with the same email, a later operator who can start a run but not list accounts, a taken email, the roles in the audit log, a viewer registration role and the attempt limit. `test_accounts.py` uses email addresses and rejects malformed ones |
| Dashboard | typecheck and lint clean, 21 browser tests passed. The sign-up test now signs out, is refused a second account on the same email, and signs in again |
| Deploy | `deploy.ps1 -AllowDirty` deployed `11c79444d7c5-dirty-20261218214827` over 0.12.0, backed up 5 runs, exit 0 in 71 s. `/health` reported 0.13.0 with registration on |
| Owner account | Created through `POST /api/v1/register` on the deployed backend as the first account. A new session then signed in with the same email and password, `/api/v1/me` reported admin, and it was the only account |

Pushed in `ece6f7c`. CI run [50347726493](https://github.com/Kocherlasuhith12/Orchiraa/actions/runs/50347726493) passed all five jobs. `deploy.ps1` then deployed the clean commit without `-AllowDirty`: it backed up 5 runs, both containers ran `ece6f7c862f1` healthy, `/health` reported 0.13.0 with registration on, the owner's account signed in as admin, and it exited 0 in 32 s.

## Fifteen screens, templates, agent guidance and approvals · 2026-12-18

See decision 030. The owner supplied a product blueprint and asked for all fifteen screens now, in an orange, white, black and red palette instead of the blueprint's purple. The frontend is Antigravity's area; the owner asked Claude to build it, so this entry is the handoff.

Backend: `api/studio.py`, `storage/studio.py`, `schemas/studio.py`, a template and approval gate in `services/research.py` and `services/runs.py`, `POST /api/v1/register` and `registration` in `/health`. Schema version 5. No new dependency.

Dashboard: the single page became an app shell with a sidebar and the routes listed in [frontend/README.md](../frontend/README.md). `components/workbench.tsx` was removed. No new dependency; charts are plain SVG with a table view.

| Check | Result |
| --- | --- |
| Backend suite | 297 passed, 6 live skipped. `test_studio.py`, 7 tests: template validation and removal, tool and revision limits, guidance reaching only its agent and kept out of the audit log, approve, reject, expiry and cancellation of a pending request, the network rule, and self sign-up with its limit. Migration tests now cover version 4 to 5 |
| Dashboard | typecheck and lint clean, 21 browser tests passed. The tests were rewritten for the new routes and add sign-up, a template run approved on the live monitor, a rejection in the approval center, agent guidance, every screen opening without page errors, and no sideways scrolling on a phone for five screens |

The mock backend now waits for the monitor to connect before it plays a run, because the page starts a run and then opens the monitor.

Pushed in `3c366f6`. CI run [50326422670](https://github.com/Kocherlasuhith12/Orchiraa/actions/runs/50326422670) passed all five jobs: Backend (ubuntu-latest), Backend (windows-latest), Dashboard, Dependency audit and Container images.

`deploy.ps1` then deployed `dfb848e` over 0.11.0 (`65a7625ceefe`) without `-AllowDirty`: it backed up 5 runs to `20261218T153836Z-65a7625ceefe.db`, both containers ran `dfb848eff903` healthy, `/health` reported 0.12.0 with registration off, the dashboard returned 200, and it exited 0 in 18 s. The store migrated to schema 5 at startup; the change was still in the WAL file, and the backend refuses any other version, so a healthy start confirms it. A first attempt stopped during the build with nothing changed, because the caller redirected the script's output and PowerShell treated Docker's progress on stderr as an error. Run the script without redirecting its output.

Rollback now crosses a schema change: 0.11.0 refuses a schema 5 database, so `rollback.ps1` alone fails its checks. Going back needs `restore.ps1` with the backup above, which drops runs saved since the deploy. Not tested.

Live approval: `test_live_template_run_waits_for_approval` in `test_live.py`, run with `--live-ollama`, passed in 109 s. It saves a template with `approval: always` and only the calculator, starts a run to multiply 17 by 23, and waits. After about 24 s one request was pending, `calculator` with `17 * 23` and no network, and the run stayed `running`. Approving it ran the tool, and the run completed 84 s later: approval requested, decided, then evidence, a report citing the calculator with 391, 7 model calls, 1 tool call and 25 events. Like the other live tests it uses a temporary database and the test token, not the deployed containers.

# Phase 08 · Security and accounts · 0.11.0

## Accounts, sessions, audit and headers · 2026-12-18

See decision 029. New: `api/access.py`, `api/accounts.py`, `core/passwords.py`, `storage/accounts.py`, `schemas/accounts.py`, the dashboard's sign-in form, Accounts, Audit log and password panels, and a CI audit job. Schema version 4. No new runtime dependency.

| Check | Result |
| --- | --- |
| Backend suite | 290 passed, 6 live skipped. `test_accounts.py`, 14 tests: every route has a role, role matrix, session revocation on sign-out, sign-out everywhere, role change, disable and password change, password rules and lockout, audit content and secrecy, audit cap, headers, five docs configurations, migration from version 3 |
| Dashboard | typecheck and lint clean, 16 browser tests passed, 2 new: a viewer cannot run or upload; an admin adds an account, changes its role and sees the audit log. The browser tests run the production build with the new CSP |
| Dependency audits | pip-audit 2.10.1 on the lock file: no known vulnerabilities. `npm audit`: 0 |

CI run [50310242415](https://github.com/Kocherlasuhith12/Orchiraa/actions/runs/50310242415) passed all five jobs on `65a7625`, including the new dependency audit. `deploy.ps1` deployed `65a7625` and exited 0. It backed up 5 runs, and all 5 remained after the upgrade to schema version 4. On the containers: `/health` reports 0.11.0, `/docs` answers 404 even with the token, API responses carry `X-Frame-Options: DENY` and `Cache-Control: no-store`, the dashboard sends its CSP, the token signs in as admin, and documents stay on.

Not checked: a browser sign-in with a real account against the containers.

# Phase 07 · Documents and memory · 0.10.0

## Documents and run memory · 2026-12-18

See decision 028. New: `providers/embeddings.py`, `storage/knowledge.py`, `services/knowledge.py`, `schemas/knowledge.py`, the document routes, the `document_search` and `run_memory_search` tools, and the dashboard's Documents panel. Schema version 3. Dependency: pypdf 7.4.1.

| Check | Result |
| --- | --- |
| New backend tests, `test_knowledge.py` | 22 passed: chunking, text and PDF extraction, both embedding adapters and their failures, upload limits, capacity and eviction, migration from version 2, research citing a document, and recall after a restart |
| Affected backend files (knowledge, runs, research, api, config, stream) | 145 passed. The full suite was not rerun |
| Dashboard | typecheck and lint clean, 14 browser tests passed, 1 new |
| Live, qwen3:4b and nomic-embed-text | Upload of one memo, then a saved run. The model chose `document_search`, the report cited the memo's figure, basis `stored_document_assisted_analysis`. 7 model calls, 111 s, 2,482 tokens. The run was remembered, and memory search found it |
| Live PDF run | A memo printed to PDF by Edge was uploaded, then a saved run on Ollama chose `document_search` and the report cited the memo's 12,400 orders per hour. 136 s |
| Live OpenAI-compatible embeddings, via Ollama's `/v1` | The same PDF was uploaded and found by search. No research run on this provider |

`deploy.ps1` deployed `651509d` and exited 0. It backed up 5 runs, and all 5 remained after the upgrade to schema version 3. Documents stay off in the containers until `ORCHIRAA_EMBED_MODEL` is set in `.env`.

# Phase 06 · Operational readiness · 0.9.0

Complete. Provider switching, token accounting and OpenTelemetry were committed in `a4593a6` (decisions 025–027). Backend 254 passed and 6 skipped; dashboard 13 browser tests; live runs through Ollama and through its `/v1` adapter passed; Jaeger showed a run's 22 spans with no content. A rollback from 0.9.0 to 0.8.0 failed its checks as designed, and `restore.ps1 -To` brought 0.8.0 back with its runs.

## Deployment and rollback · 2026-12-18

See decision 024. New files: `infrastructure/common.ps1`, `deploy.ps1`, `rollback.ps1` and `restore.ps1`. `compose.yaml` tags images with `IMAGE_TAG`, defaulting to `dev`, labels them with the revision, and fixes the volume name. The drill ran on this PC against the real containers, before the scripts were committed, so tags carry a `-dirty-<time>` suffix.

| Drill | Result |
| --- | --- |
| First deploy | healthy, exit 0, 20 s |
| Second deploy | backup of 2 runs, healthy, exit 0 |
| Deploy a release that raises at startup | checks failed, previous version back and healthy, exit 1, 20 s. State records `deploy failed` then `auto-rollback ok` |
| Manual rollback after adding a run | earlier version healthy, all 3 runs kept, exit 0, 16 s |
| Restore a 2-run backup | 3-run safety backup saved first, 2 runs restored, healthy, exit 0, 9 s |
| Restore the 3-run safety backup | 3 runs back, exit 0 |
| Restore with a name outside `data\backups` | refused, exit 2 |
| Deploy while a run is active | refused before building, exit 2 |
| Deploy after cancelling it | backup of 5 runs, healthy, exit 0, 18 s. Removed the failed drill images and the old `0.8.0` tag |
| Backend suite afterwards | 206 passed, 5 skipped |

The drill found five bugs, all fixed and rerun:

* The backup helper mounted `orchiraa-data`, but compose names the volume `orchiraa_orchiraa-data`. Docker created an empty volume, and the first backup reported no database. The volume name is now fixed in compose, and the helper refuses to run when the volume is missing. The empty volume was removed.
* `docker compose up` itself fails when the backend is unhealthy. The script threw before its checks and never rolled back. A failed `up` now counts as a failed check.
* In the restore script, PowerShell read `$name?mode` as one variable name, so SQLite opened an empty file. Because the old code deleted the database first, that restore emptied the live database. Restores now copy into a temporary file, check it, then swap it in. The data came back from the safety backup that the same restore had made, using `-Force`.
* A trap in the shared file did not cover the calling script, so errors exited 1, the code for "rolled back". Each script now has its own trap and exits 2.
* Image cleanup kept failed builds and removed good ones. It now keeps only successful deploys.

The scripts were pushed in `8b3cf34`. CI run [50269047612](https://github.com/Kocherlasuhith12/Orchiraa/actions/runs/50269047612) passed all four jobs. `deploy.ps1` then deployed the clean commit without `-AllowDirty`: it backed up 5 runs, both containers ran `8b3cf3427437` healthy, the image label matched, and it exited 0 in 19 s. The previous version recorded for rollback is the last drill build, `76509a26e57d-dirty-20261218150735`.

Not tested: a rollback across a schema change, because no release has changed the schema yet.

## Containers · 2026-12-18

See decision 023. Docker Desktop was installed with winget, and the engine reports version 29.10.2. New files: `backend/Dockerfile`, `frontend/Dockerfile`, a `.dockerignore` for each, and `compose.yaml`. `core/config.py` accepts `host.docker.internal` as the Ollama host. `next.config.ts` builds standalone output when `NEXT_OUTPUT=standalone`. CI gained an image job.

| Check | Result |
| --- | --- |
| Offline backend suite | 206 passed, 5 live skipped (4 new config tests) |
| Dashboard typecheck, lint, browser tests | clean, clean, 13 passed |
| `docker compose build` | both images built, `pip check` clean in the image. Backend 308 MB, dashboard 381 MB |
| `docker compose up -d` | both services healthy within 30 s, ports on 127.0.0.1 only |
| Model call from the container | `POST /api/v1/agents/run` on host Ollama `qwen3:4b`: 200 in 21.7 s |
| Restart after a cancelled run | run kept in the `orchiraa-data` volume |
| Restart during an active run | run marked `interrupted`. Graceful shutdown logged, restart took 1.1 s |
| Container user and file system | uid 10001, root file system read-only |
| From the host | dashboard 200, `/health` ok, CORS preflight from localhost:3000 allowed with credentials, `/api/v1/runs` without a token gives 401 |
| CI image job steps, run locally on ports 8001 and 3001 | health ok, dashboard 200, 401 without a token |

Pushed in `2c843e0`. CI run [50259651995](https://github.com/Kocherlasuhith12/Orchiraa/actions/runs/50259651995) passed every job: Container images 49 s, Backend (windows-latest) 63 s, Backend (ubuntu-latest) 29 s, Dashboard 73 s.

Live pytest suite (`-m live --live-ollama`, local `qwen3:4b` on 100% CPU, outside the containers):

| Run | Result | Duration |
| --- | --- | --- |
| First | 3 passed, 1 failed, 1 skipped (Wikipedia needs `--live-wikipedia`) | 5 min 10 s |
| Rerun, Wikipedia test deselected | 4 passed | 4 min 41 s |

The failure was `test_live_ollama_run`: `POST /api/v1/agents/run` returned 502 `provider_failure` after 100 s, and the same test passed on the rerun. The likely cause is the documented one: in auto mode `qwen3:4b` thinks by default and can spend the 1024-token budget before writing a final answer. This was not confirmed, because outputs are not logged. These tests run the backend in process against loopback Ollama, so the containers are not involved.

Browser sign-in against the containers: a headless Chromium script signed in on both localhost:3000 and 127.0.0.1:3000. The token came from the backend container's environment and was never printed. Each host showed "Ready. qwen3:4b, 4 of 4 tools available" and an HttpOnly, SameSite=Strict cookie for that host, stayed signed in after a reload, and returned to "Sign in to continue" after sign-out.

## Continuous integration · 2026-12-18

See decision 022. The workflow in `.github/workflows/ci.yml` was pushed in `de7cbe9`. Its first run, [50255247641](https://github.com/Kocherlasuhith12/Orchiraa/actions/runs/50255247641), passed every job without changes.

| Job | Result | Duration |
| --- | --- | --- |
| Backend (windows-latest) | success | 65 s |
| Backend (ubuntu-latest) | success | 20 s |
| Dashboard | success | 80 s |

The run used Python 3.11 and Node 24. Live Ollama and external search tests are skipped in CI. No secrets are configured.


## Rate limits · 2026-12-18

See decision 021. Starting tree: `1a2d36b`.

Delivered:

* 120 requests per minute per client, with bursts, on every route. Excess gets 429 `rate_limited` with `Retry-After`.
* Five wrong tokens in 15 minutes lock a client out of token checks, including the correct token. An existing session keeps working.
* Saved runs and the five model routes share one model slot. A second model task gets 409 `run_limit_reached`. The setting is renamed `ORCHIRAA_MODEL_MAX_ACTIVE`.
* Fixed during this work: a wrong Bearer token sent along with a valid session cookie was accepted and not counted. A Bearer header now decides on its own.
* The dashboard explains rate limits and lockouts.

| Verification command | Observed result |
| --- | --- |
| `.\.venv\Scripts\python.exe -m pytest backend/tests -q` | 202 passed, 5 opt-in live skips, three runs in a row |
| `npm run typecheck`, `npm run lint` | No errors |
| `npm test` | 13 passed |
| Separate backend on port 8020: 131 health requests in 0.1 s | 120 × 200, then 429 with Retry-After 1 |
| Same backend: five wrong Bearer tokens, then the correct one, then sign-in | 401 × 5, then 429 `too_many_attempts` with Retry-After 900, sign-in also 429 |
| Same backend: direct agent request during a saved run | 409 `run_limit_reached` |
| Probe log searched for the token | 0 matches |

A flaky test was also fixed: one tampering case changed a signature's last character to "0", which did nothing when it already was "0".

Remaining:

* Limits are in memory and per IP address. They reset on restart. Behind a proxy all clients would share one address.
* All local programs share 127.0.0.1, so a local program can lock out new sign-ins for 15 minutes.


## Authentication · 2026-12-18

The owner chose one access token with a browser session. See decision 020. Starting tree: `3d8a28c`.

Delivered:

* Every route except health and the API docs needs the token, as a Bearer header or a session cookie.
* `POST /api/v1/session` exchanges the token for an HttpOnly, SameSite=Strict cookie. `DELETE` signs out.
* The backend answers only to allowed host names, which closes the DNS-rebinding gap recorded for 0.6.0.
* The backend refuses to start without a token of at least 32 characters.
* The dashboard shows a sign-in form, keeps the session through reloads, returns to the open run after a new sign-in, and has Sign out.
* A random token was added to the owner's `.env`. It was never displayed.

| Verification command | Observed result |
| --- | --- |
| `.\.venv\Scripts\python.exe -m pytest backend/tests -q` | 194 passed, 5 opt-in live skips |
| `npm run typecheck`, `npm run lint` | No errors |
| `npm test` | 13 passed |
| Real backend: request without token, request with Host `evil.example` | 401, 400 |
| Real dashboard on 127.0.0.1:3000: sign in, reload, start a run, cancel, sign out | Session kept across reload, live events arrived, run cancelled, sign-in form returned |
| Real dashboard on localhost:3000 | Sign-in and reload worked |

Remaining:

* One shared token, no user accounts. Sign-out does not revoke a copied cookie before it expires.
* No rate limit on sign-in. A random 43-character token makes guessing impractical, but rate limits are still pending.
* The saved-run database is still plain text on disk.


## Saved runs · 2026-12-18

The owner chose SQLite and runs that continue after a disconnect. See decision 019. Starting tree: `ff2e769`, clean.

Delivered:

* `/api/v1/runs` routes start, list, show, follow and cancel saved research runs. Each event is saved, so a client can replay from any sequence number.
* Shutdown and crashes leave no run marked as running. Both end as interrupted with a `run_interrupted` event.
* A second backend on the same database file fails at startup.
* The dashboard keeps the open run in its address, reconnects after a dropped connection, and lists saved runs. Cancel is a backend request.
* The 0.5.0 stream route is unchanged.

| Verification command | Observed result |
| --- | --- |
| `.\.venv\Scripts\python.exe -m pytest backend/tests -q` | 180 passed, 5 opt-in live skips |
| `npm run typecheck`, `npm run lint` | No errors |
| `npm test` | 11 passed |
| Real backend and qwen3:4b over HTTP: leave after 8 s, rejoin with `after=3` | Received events 4–23 once each, ending in run_completed, 1m 51s |
| Same, backend force-stopped during a run, then restarted | Run status interrupted, final event run_failed with run_interrupted |
| Second backend on the same file | Startup failed: "The run database is in use by another backend" |
| Real dashboard and backend, page reloaded during "Choose tools" | Rejoined at the same step, finished in 2m 24s with 7 model calls |
| Ctrl+Break during a run with a reader connected, `--timeout-graceful-shutdown 5` | Stopped in 5.3 s. Run saved as interrupted |

In one live run the model wrote "2:57" for 257 in its summary. The calculator evidence and result, 405, were correct. This is the known copying weakness of qwen3:4b, not a storage fault.

Remaining:

* The API has no authentication. Any process or web page that can reach the backend can read saved runs. A DNS-rebinding page could read them too. Authentication and a host allowlist come next.
* The database is plain text. There is no delete route, only removal of the oldest runs and deletion of the whole file.
* A run cannot resume after a restart. It ends as interrupted.
* After a reload, the elapsed time shows 0s for up to half a second.
* Provider switching, token accounting, OpenTelemetry, rate limits, Docker, CI and deployment are not started.

# Phase 05 · Operator and user experience · 0.5.0

Started 2026-12-18. The owner asked the backend contributor to start this phase, including the first dashboard. Antigravity remains the listed frontend owner in AGENTS.

Delivered:

* A research stream route with ordered progress events. Closing the connection cancels the run. See decision 018.
* A Next.js, TypeScript, Tailwind and React Flow dashboard. It shows live steps, the plan, reviews, evidence, the cited report and failures. It can cancel a run.
* Seven Chromium tests against a mock backend. They cover live progress, a failed step, a lost connection and retry, cancel, a rejected request, an offline backend and a 360 px screen.

The first real dashboard run exposed a reporting defect. The objective had two parts and the task limit was one, so the planner dropped the second part. The report then invented content for it and cited the calculator. Analysis, review and report prompts no longer receive the objective, only the planned tasks. A repeat of the same run reported only the calculation. The dashboard states that parts beyond the limit are left out.

| Verification command | Observed result |
| --- | --- |
| `.\.venv\Scripts\python.exe -m pytest backend/tests -q` | 169 passed, 5 opt-in live skips |
| `npm run typecheck`, `npm run lint` | No errors |
| `npm test` | 7 passed |
| Dashboard against the real backend and qwen3:4b, one task | completed in 1m 36s with 7 model calls |
| Dashboard against the real backend and qwen3:4b, calculator and Wikipedia tasks | completed in 4m 15s with 12 model calls |

Remaining:

* The eight-case Phase 4 live batch predates the prompt change above and was not repeated.
* Approval controls are not built. Every registered tool is read-only, so no action needs approval yet.
* A lost connection requires a new run. Resuming needs durable storage from Phase 6.
* shadcn/ui is not used. The page needs only native form controls.
* Firefox, Safari and screen readers are untested.

# Phase 04 · Evidence-backed research · target 0.4.0

Recorded the approved ownership, provenance, recovery, tool authorization and performance decisions in DECISIONS 013–016. Updated the roadmap to defer durable infrastructure. The starting tree was clean at `53c6df059db3bd77a44aad49f948fa91819015a9`. Its verification record appears below. The repository contains the Phase 3 API contract. The separate Phase 4 master implementation specification is needed to align the research route, tool schemas and end-to-end acceptance tests.

Documentation checkpoint: `git diff --check` passed. `.\.venv\Scripts\python.exe -m pytest backend/tests -q -rs` returned 112 passed and 3 opt-in live skips in 3.29s.

## Phase 4 verification and stabilization · 2026-12-18

Reviewed the uncommitted 0.4.0 implementation against `53c6df0`. It started at 143 passed and 5 opt-in skips offline. An offline adversarial probe covered calculator input, timezone names, tool names, arguments and DNS answers. The review led to these fixes, each with a regression test except the byte order mark.

* Calculator comments could place free text inside captured evidence. Expressions now pass a character allowlist before parsing.
* IPv6 transition addresses carrying a private IPv4 address passed the DNS check. The embedded address is now checked.
* The report link check covered http, https and www only, and skipped published review limitations. It now covers any URL scheme and both fields.
* A timezone directory such as `America` returned 502 on Windows. It now returns invalid_tool_arguments.
* HTTPX INFO logging could expose search queries if a host application enabled it. Startup now raises that logger to WARNING.
* Removed a byte order mark from schemas/research.py.

The first live run failed in the calculator test with workflow_revision_exhausted. A trace of three runs reproduced it once and showed the planner writing a corrupted completion criterion. A planner prompt change did not help and was reverted. Decision 017 records the adopted change. At temperature 0, three of three one-task calculator objectives completed without corrupted values. At the default, three of three also completed, but two contained corrupted values. This is a small sample.

| Verification command | Observed result |
| --- | --- |
| `.\.venv\Scripts\python.exe -m pytest backend/tests -q -rs` | 164 passed, 5 opt-in live skips in 2.59s |
| `.\.venv\Scripts\python.exe -m pip check` | No broken requirements found |
| `.\.venv\Scripts\python.exe -m pytest backend/tests -m live --live-ollama -q -rs -s` | 4 passed, 1 skipped, 164 deselected in 241.08s (0:04:01) |

The final live research run `cfd8fba0-fe6a-49c6-9387-d2e65589d803` used 7 model calls, 1 tool call and 9 steps in 99640 ms.

### External and multi-task live runs

The owner approved Wikipedia access and configured a Brave key. Earlier rounds exposed four defects, fixed in `2f02b17`:

* With several tasks, agents judged each task by the whole objective. They now receive only their own task.
* Wikipedia search snippets could be arbitrary fragments, including code. The tool now captures article introductions.
* Brave replies included news, videos and infoboxes. One ordinary query exceeded the 65,536-byte cap. Requests now ask for web results only. The largest of three measured replies was 11,504 bytes.
* Agents rejected correct clock readings as future dates. They now receive the current UTC date.

The final batch ran the service directly against qwen3:4b, with one run per case.

| Case | Tasks | Result | Model calls | Tool calls | Duration ms |
| --- | ---: | --- | ---: | ---: | ---: |
| Wikipedia, FastAPI | 1 | completed | 7 | 1 | 136218 |
| Wikipedia, Eiffel Tower | 1 | completed | 7 | 1 | 221483 |
| Brave, FastAPI | 1 | completed | 7 | 1 | 130282 |
| Two calculations | 2 | completed | 12 | 2 | 205186 |
| Datetime and calculator | 2 | completed | 12 | 2 | 181203 |
| Calculator and Wikipedia | 2 | completed | 12 | 2 | 219734 |
| Calculator and UTC date | 2 | workflow_revision_exhausted | 13 | 2 | 230483 |
| Brave and calculator | 2 | completed | 12 | 2 | 244922 |

The failed run requested a full timestamp for a criterion that asked for a date only. A revision repeats analysis and review but cannot call tools again, so a wrong tool call ends the run. The gated `--live-wikipedia` pytest case was not run. The batch covered the same objective.

Known limits:

* Results are single runs of a small model. Evidence IDs differ per run, so outcomes can vary.
* Model review can accept unsupported wording or a misquoted value. The captured evidence excerpt remains the reliable figure.

# Phase 03 · Intelligent supervisor orchestration · 0.3.0

## Final Phase 3 stabilization

The owner verified connectivity at `http://127.0.0.1:11434` with the installed `qwen3:4b` model (2.5 GB). Before stabilization, `.\.venv\Scripts\python.exe -m pytest backend/tests -m live --live-ollama -q` returned **3 passed, 108 deselected in 160.85s (0:02:40)**. This resolved the earlier `provider_unavailable` blocker.

Added metadata-only service lifecycle events and bounded report context construction. Regression tests exercise success and upstream failure, field allowlisting, correlation, oversized findings and refusal before dispatch when required caveats cannot fit.

| Verification command | Observed result |
| --- | --- |
| `.\.venv\Scripts\python.exe -m pytest backend/tests/test_supervised.py -q` | 31 passed in 2.15s |
| `.\.venv\Scripts\python.exe -m pytest backend/tests -q -rs` | 112 passed, 3 opt-in live skips in 5.41s |
| `.\.venv\Scripts\python.exe -m pip check` | No broken requirements found |
| `.\.venv\Scripts\python.exe -m pytest backend/tests -m live --live-ollama -q` | 3 passed, 108 deselected in 148.82s (0:02:28) |

The live rerun used the stabilized implementation. Collection preceded addition of the four offline regression cases. The existing Ollama server and model configuration served all three routes. Phase 3 is ready for Phase 4 planning. Run ownership, evidence provenance and restart recovery remain open design decisions.

## Verified starting point

Reviewed the uncommitted 0.2.0 implementation on main against the Phase 1 baseline. Reproduced 78 offline passes with two opt-in skips (1.95 s) and two real Ollama passes (41.97 s). The independent review reported 67.48 s for its live run. Added service injection, a plain-provider fallback integration regression and recursion-error mapping coverage. The stabilized offline suite passed 81 tests with two skips in 1.13 s. Dependency integrity passed. The verified Phase 2 commit is d397837.

## Verification and handoff

The Phase 3 offline suite passed 108 tests with 0 failed and 3 opt-in live skips in 5.18 s. Tests exercise all five agent roles, out-of-plan routing, strict verification and report schemas, revision feedback and history, exhaustion, mandatory budget reservation, correlation, cancellation, timeout, concurrency and deterministic finalization. The final full suite with live Ollama enabled passed all 111 tests in 134.34 s, including single-agent, sequential and supervised inference. Version 0.3.0 uses the previous dependency lock. The credential-pattern check found no hits in the changed source and documentation. These results preceded final stabilization.

## Live supervised workflow results

Both requests ran sequentially over HTTP against Uvicorn and local qwen3:4b with default Phase 3 limits. The client validated the complete response schema, execution ID and correlation header, task coverage, revision count and trace length. Both ended with every task accepted. The measurements below include provider waits, routing and finalization.

| Tasks | HTTP | Execution ID | Model calls | Graph steps | Revisions | Duration ms | Report ms |
| ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 1 | 200 | 941841bc-8d67-4a67-a1c2-7ae9aa1f061a | 7 | 8 | 0 | 86518 | 27275 |
| 2 | 200 | 992981f5-2e01-4531-b44a-2a5b2588b1ac | 11 | 12 | 0 | 183015 | 60571 |

The default task cap of three with one permitted revision each needs capacity for 27 model calls and 28 steps. The 600-second deadline remains independent of that reservation. Model service time varies considerably. In the two-task run, report generation alone took 60.571 s. The maximum three-task, all-revisions case has not been live-benchmarked.

## Captured response examples

The verification assessments and reports below are model-generated. The application supplies execution metadata and the assessment basis.

<details><summary>1-task supervised response · Why Structured Outputs Are Useful in AI Systems</summary>

```json
{
  "execution_id": "941841bc-8d67-4a67-a1c2-7ae9aa1f061a",
  "objective": "Explain why structured outputs are useful in AI systems.",
  "status": "completed",
  "plan": {
    "objective": "Explain why structured outputs are useful in AI systems.",
    "tasks": [
      {
        "task_id": 1,
        "title": "Define structured outputs in AI",
        "instruction": "Identify what structured outputs mean in the context of AI systems",
        "completion_criteria": "A clear definition of structured outputs that specifies they are organized data formats (e.g., JSON, XML) that explicitly represent relationships between data elements."
      }
    ]
  },
  "findings": [
    {
      "task_id": 1,
      "summary": "Structured outputs in AI systems refer to organized data formats like JSON or XML that explicitly define relationships between data elements, ensuring clarity and consistency in AI interactions.",
      "key_points": [
        "Structured outputs are organized data formats (e.g., JSON, XML).",
        "They explicitly represent relationships between data elements.",
        "This organization enhances clarity and consistency in AI system interactions."
      ],
      "criteria_met": true,
      "title": "Define structured outputs in AI",
      "model": "qwen3:4b",
      "duration_ms": 10154,
      "basis": "model_generated_analysis"
    }
  ],
  "verification_results": [
    {
      "task_id": 1,
      "verdict": "accepted",
      "criteria_results": [
        {
          "assessment": "alignment",
          "met": true
        },
        {
          "assessment": "completeness",
          "met": true
        },
        {
          "assessment": "internal_consistency",
          "met": true
        }
      ],
      "issues": [],
      "revision_instruction": null,
      "limitations": []
    }
  ],
  "final_report": {
    "title": "Why Structured Outputs Are Useful in AI Systems",
    "executive_summary": "Structured outputs in AI systems provide organized data formats such as JSON or XML that explicitly define relationships between data elements, enhancing clarity and consistency in AI interactions.",
    "sections": [
      {
        "heading": "Definition of Structured Outputs in AI",
        "content": "Structured outputs in AI systems refer to organized data formats like JSON or XML that explicitly define relationships between data elements, ensuring clarity and consistency in AI interactions.",
        "related_task_ids": [
          1
        ]
      }
    ],
    "key_findings": [
      "Structured outputs are organized data formats (e.g., JSON, XML).",
      "They explicitly represent relationships between data elements.",
      "This organization enhances clarity and consistency in AI system interactions."
    ],
    "conclusion": "Structured outputs improve AI system functionality by providing clear, consistent data structures that facilitate reliable and interpretable AI interactions.",
    "limitations": [
      "The analysis relies on model-generated insights without empirical validation.",
      "Uncertainty exists regarding real-world performance metrics beyond the scope of this analysis."
    ],
    "basis": "model_generated_analysis",
    "review_limitations": []
  },
  "execution_trace": [
    {
      "sequence_number": 1,
      "agent_name": "planner",
      "task_id": null,
      "event_type": "agent_completed",
      "status": "completed",
      "duration_ms": 10459,
      "model_calls": 1,
      "timestamp": "2026-12-17T14:02:30.448079Z"
    },
    {
      "sequence_number": 2,
      "agent_name": "supervisor",
      "task_id": 1,
      "event_type": "agent_completed",
      "status": "completed",
      "duration_ms": 9490,
      "model_calls": 2,
      "timestamp": "2026-12-17T14:02:39.942083Z"
    },
    {
      "sequence_number": 3,
      "agent_name": "analyst",
      "task_id": 1,
      "event_type": "agent_completed",
      "status": "completed",
      "duration_ms": 10154,
      "model_calls": 3,
      "timestamp": "2026-12-17T14:02:50.100149Z"
    },
    {
      "sequence_number": 4,
      "agent_name": "supervisor",
      "task_id": 1,
      "event_type": "agent_completed",
      "status": "completed",
      "duration_ms": 7076,
      "model_calls": 4,
      "timestamp": "2026-12-17T14:02:57.178312Z"
    },
    {
      "sequence_number": 5,
      "agent_name": "verification",
      "task_id": 1,
      "event_type": "task_accepted",
      "status": "completed",
      "duration_ms": 15333,
      "model_calls": 5,
      "timestamp": "2026-12-17T14:03:12.514528Z"
    },
    {
      "sequence_number": 6,
      "agent_name": "supervisor",
      "task_id": null,
      "event_type": "agent_completed",
      "status": "completed",
      "duration_ms": 6704,
      "model_calls": 6,
      "timestamp": "2026-12-17T14:03:19.220011Z"
    },
    {
      "sequence_number": 7,
      "agent_name": "report",
      "task_id": null,
      "event_type": "agent_completed",
      "status": "completed",
      "duration_ms": 27275,
      "model_calls": 7,
      "timestamp": "2026-12-17T14:03:46.497327Z"
    },
    {
      "sequence_number": 8,
      "agent_name": "finalizer",
      "task_id": null,
      "event_type": "workflow_completed",
      "status": "completed",
      "duration_ms": 0,
      "model_calls": 7,
      "timestamp": "2026-12-17T14:03:46.498407Z"
    }
  ],
  "steps_executed": 8,
  "model_calls": 7,
  "revisions_performed": 0,
  "duration_ms": 86518
}
```

</details>

<details><summary>2-task supervised response · Comparison of REST APIs and WebSockets for Real-Time AI Applications</summary>

```json
{
  "execution_id": "992981f5-2e01-4531-b44a-2a5b2588b1ac",
  "objective": "Compare REST APIs and WebSockets for real-time AI applications in exactly two tasks, one for each protocol.",
  "status": "completed",
  "plan": {
    "objective": "Compare REST APIs and WebSockets for real-time AI applications in exactly two tasks, one for each protocol.",
    "tasks": [
      {
        "task_id": 1,
        "title": "Analyze REST API characteristics for real-time AI applications",
        "instruction": "Identify key features of REST APIs that impact real-time AI application performance, including latency, state management, and request-response patterns.",
        "completion_criteria": "List at least three specific characteristics with concrete examples relevant to real-time AI use cases."
      },
      {
        "task_id": 2,
        "title": "Analyze WebSocket characteristics for real-time AI applications",
        "instruction": "Identify key features of WebSockets that impact real-time AI application performance, including latency, state management, and bidirectional communication patterns.",
        "completion_criteria": "List at least three specific characteristics with concrete examples relevant to real-time AI use cases."
      }
    ]
  },
  "findings": [
    {
      "task_id": 1,
      "summary": "This task requires analyzing REST API characteristics for real-time AI applications, focusing on latency, state management, and request-response patterns. The analysis must identify at least three specific characteristics with concrete examples relevant to real-time AI use cases.",
      "key_points": [
        "REST APIs typically have higher latency for real-time AI due to sequential request-response cycles, which can delay AI model inference results.",
        "State management in REST is client-server based, requiring each request to carry full context, which increases overhead for stateful AI applications.",
        "REST's request-response pattern is synchronous, meaning AI applications must wait for each response before proceeding, limiting real-time responsiveness."
      ],
      "criteria_met": true,
      "title": "Analyze REST API characteristics for real-time AI applications",
      "model": "qwen3:4b",
      "duration_ms": 16919,
      "basis": "model_generated_analysis"
    },
    {
      "task_id": 2,
      "summary": "This task requires identifying key WebSocket features that affect real-time AI application performance, focusing on latency, state management, and bidirectional communication patterns with concrete examples.",
      "key_points": [
        "Low-latency communication enables immediate AI model responses (e.g., real-time chatbots with minimal delay)",
        "State persistence allows continuous AI session tracking without re-authentication (e.g., maintaining conversation context across multiple messages)",
        "Bidirectional data flow supports real-time AI feedback loops (e.g., streaming model predictions and user reactions for adaptive AI behavior)"
      ],
      "criteria_met": true,
      "title": "Analyze WebSocket characteristics for real-time AI applications",
      "model": "qwen3:4b",
      "duration_ms": 14058,
      "basis": "model_generated_analysis"
    }
  ],
  "verification_results": [
    {
      "task_id": 1,
      "verdict": "accepted",
      "criteria_results": [
        {
          "assessment": "Alignment",
          "met": true
        },
        {
          "assessment": "Completeness",
          "met": true
        },
        {
          "assessment": "Internal consistency",
          "met": true
        }
      ],
      "issues": [],
      "revision_instruction": null,
      "limitations": []
    },
    {
      "task_id": 2,
      "verdict": "accepted",
      "criteria_results": [
        {
          "assessment": "alignment",
          "met": true
        },
        {
          "assessment": "completeness",
          "met": true
        },
        {
          "assessment": "internal_consistency",
          "met": true
        }
      ],
      "issues": [],
      "revision_instruction": null,
      "limitations": []
    }
  ],
  "final_report": {
    "title": "Comparison of REST APIs and WebSockets for Real-Time AI Applications",
    "executive_summary": "This analysis compares REST APIs and WebSockets for real-time AI applications across two specific tasks. Each protocol was evaluated for latency, state management, and request-response patterns with concrete examples relevant to real-time AI use cases.",
    "sections": [
      {
        "heading": "Task 1: REST API Analysis for Real-Time AI Applications",
        "content": "REST APIs exhibit higher latency for real-time AI applications due to sequential request-response cycles, which delay AI model inference results. State management in REST requires each request to carry full context, increasing overhead for stateful AI applications. The synchronous request-response pattern limits real-time responsiveness as AI applications must wait for each response before proceeding.",
        "related_task_ids": [
          1
        ]
      },
      {
        "heading": "Task 2: WebSocket Analysis for Real-Time AI Applications",
        "content": "WebSockets provide low-latency communication enabling immediate AI model responses (e.g., real-time chatbots with minimal delay). State persistence allows continuous AI session tracking without re-authentication (e.g., maintaining conversation context across multiple messages). Bidirectional data flow supports real-time AI feedback loops (e.g., streaming model predictions and user reactions for adaptive AI behavior).",
        "related_task_ids": [
          2
        ]
      }
    ],
    "key_findings": [
      "REST APIs have higher latency for real-time AI due to sequential request-response cycles",
      "REST requires full context in each request, increasing overhead for stateful AI applications",
      "REST's synchronous pattern limits real-time responsiveness",
      "WebSockets enable low-latency communication for immediate AI responses",
      "WebSockets maintain state persistence for continuous session tracking",
      "WebSockets support bidirectional data flow for real-time AI feedback loops"
    ],
    "conclusion": "REST APIs are less suitable for real-time AI applications due to higher latency and synchronous request-response patterns, while WebSockets are better suited for real-time AI applications due to low-latency communication, state persistence, and bidirectional data flow.",
    "limitations": [
      "The analysis is based on model-generated findings without empirical validation",
      "Real-world performance may vary based on specific implementation details and infrastructure",
      "Assumptions about protocol behavior may not account for all edge cases in production environments"
    ],
    "basis": "model_generated_analysis",
    "review_limitations": []
  },
  "execution_trace": [
    {
      "sequence_number": 1,
      "agent_name": "planner",
      "task_id": null,
      "event_type": "agent_completed",
      "status": "completed",
      "duration_ms": 20816,
      "model_calls": 1,
      "timestamp": "2026-12-17T14:04:07.334631Z"
    },
    {
      "sequence_number": 2,
      "agent_name": "supervisor",
      "task_id": 1,
      "event_type": "agent_completed",
      "status": "completed",
      "duration_ms": 9698,
      "model_calls": 2,
      "timestamp": "2026-12-17T14:04:17.034725Z"
    },
    {
      "sequence_number": 3,
      "agent_name": "analyst",
      "task_id": 1,
      "event_type": "agent_completed",
      "status": "completed",
      "duration_ms": 16920,
      "model_calls": 3,
      "timestamp": "2026-12-17T14:04:33.956599Z"
    },
    {
      "sequence_number": 4,
      "agent_name": "supervisor",
      "task_id": 1,
      "event_type": "agent_completed",
      "status": "completed",
      "duration_ms": 3631,
      "model_calls": 4,
      "timestamp": "2026-12-17T14:04:37.589471Z"
    },
    {
      "sequence_number": 5,
      "agent_name": "verification",
      "task_id": 1,
      "event_type": "task_accepted",
      "status": "completed",
      "duration_ms": 16399,
      "model_calls": 5,
      "timestamp": "2026-12-17T14:04:53.990725Z"
    },
    {
      "sequence_number": 6,
      "agent_name": "supervisor",
      "task_id": 2,
      "event_type": "agent_completed",
      "status": "completed",
      "duration_ms": 6744,
      "model_calls": 6,
      "timestamp": "2026-12-17T14:05:00.736922Z"
    },
    {
      "sequence_number": 7,
      "agent_name": "analyst",
      "task_id": 2,
      "event_type": "agent_completed",
      "status": "completed",
      "duration_ms": 14058,
      "model_calls": 7,
      "timestamp": "2026-12-17T14:05:14.796813Z"
    },
    {
      "sequence_number": 8,
      "agent_name": "supervisor",
      "task_id": 2,
      "event_type": "agent_completed",
      "status": "completed",
      "duration_ms": 7388,
      "model_calls": 8,
      "timestamp": "2026-12-17T14:05:22.186062Z"
    },
    {
      "sequence_number": 9,
      "agent_name": "verification",
      "task_id": 2,
      "event_type": "task_accepted",
      "status": "completed",
      "duration_ms": 17128,
      "model_calls": 9,
      "timestamp": "2026-12-17T14:05:39.316506Z"
    },
    {
      "sequence_number": 10,
      "agent_name": "supervisor",
      "task_id": null,
      "event_type": "agent_completed",
      "status": "completed",
      "duration_ms": 9629,
      "model_calls": 10,
      "timestamp": "2026-12-17T14:05:48.946649Z"
    },
    {
      "sequence_number": 11,
      "agent_name": "report",
      "task_id": null,
      "event_type": "agent_completed",
      "status": "completed",
      "duration_ms": 60571,
      "model_calls": 11,
      "timestamp": "2026-12-17T14:06:49.520344Z"
    },
    {
      "sequence_number": 12,
      "agent_name": "finalizer",
      "task_id": null,
      "event_type": "workflow_completed",
      "status": "completed",
      "duration_ms": 0,
      "model_calls": 11,
      "timestamp": "2026-12-17T14:06:49.521428Z"
    }
  ],
  "steps_executed": 12,
  "model_calls": 11,
  "revisions_performed": 0,
  "duration_ms": 183015
}
```

</details>

## Remaining limits

Model-based agreement can preserve a shared factual mistake. A report has task references and uncertainty labels, but no external evidence or calibrated confidence. Runs and traces are in memory. Failure returns a correlated error and metadata logs. Several requests can contend for the same local model. Client disconnects alone do not guarantee immediate inference cancellation. Phase 4 requires a design for access boundaries, durable trace storage, and recovery without duplicating model calls.

---

# Phase 02 · Multi-agent intelligence · 0.2.0

## Stabilization before Phase 3

Reproduced 78 offline passes with two live skips and two separate live passes in 41.97 s. The stabilized service adds route dependency injection, a full text-only provider fallback regression and a recursion ceiling regression. The offline result was 81 passed, two live skips, and pip check succeeded. Disconnecting the HTTP client can leave provider inference running until its deadline.

## Baseline and verification

Work began from clean commit d4a8e5d on main. The existing offline suite passed 47 tests with one live skip (0.70 s). The separate live single-agent test passed in 26.99 s against installed qwen3:4b. Configuration used Ollama, a 120-second provider deadline, 1024 generation tokens and auto thinking. Package integrity passed before and after the dependency change.

The Phase 2 offline suite passed 78 tests, failed 0 and skipped two opt-in live tests in 2.81 s. Coverage includes strict plan and finding validation, context limits, budget and state guards, exact ordering and counts, failure telemetry, cancellation, concurrency, timeout and legacy routes. All pinned versions matched the installed environment. OpenAPI exposes all four endpoints.

The complete suite with live Ollama enabled passed all 80 tests in 47.79 s (0 failed, 0 skipped). That run exercised both the original single-agent endpoint and a new one-task workflow through the real adapter.

## Live workflow results

Uvicorn served these POST requests over loopback TCP. The client validated each response schema, matched the execution ID to X-Request-ID, checked the original objective and exact ordered task IDs, and verified the model tag and counters. Times are application measurements and include waiting for local inference.

| Tasks | HTTP | Execution ID | Calls | Steps | Total ms | Analyst ms in order |
| ---: | ---: | --- | ---: | ---: | ---: | --- |
| 1 | 200 | 9739feaa-fedb-4ac9-b12d-3f89b6921ac6 | 2 | 3 | 19553 | 12030 |
| 2 | 200 | bbdad404-9450-43fc-8863-04cf86c3888f | 3 | 4 | 54741 | 18545, 17046 |
| 3 | 200 | c2f77c5a-0496-4bf9-8c13-00b7f9bb7edf | 4 | 5 | 84111 | 20624, 16635, 19888 |

The initial thinking-enabled one-task planner call returned 502 (execution 1f635c21-9b85-4047-9995-903ed167748a, 101831 ms). The two-task batch attempt that followed was interrupted to diagnose generation. Ollama's model-show endpoint reported thinking capability and default true. A direct constrained planner probe with a 24-token cap reproduced a length stop with zero final characters. With the same schema, explicit false and the normal 1024-token cap, Ollama returned a valid one-task plan in 91 generated tokens. That diagnostic establishes a failure mode; the first failed call's raw reply was not retained. The successful runs above used the final structured-call policy and the default resource limits.

## Captured response examples

Each JSON block is the actual response body. The plans and findings are model-generated. Latencies and identifiers come from the application.

<details><summary>1-task workflow · complete JSON response</summary>

```json
{
  "execution_id": "9739feaa-fedb-4ac9-b12d-3f89b6921ac6",
  "status": "completed",
  "objective": "Explain the purpose of AI agents in one task.",
  "plan": {
    "objective": "Explain the purpose of AI agents in one task.",
    "tasks": [
      {
        "task_id": 1,
        "title": "Define AI agents",
        "instruction": "Identify the core definition of AI agents based on standard knowledge.",
        "completion_criteria": "The definition is clear, concise, and matches widely accepted understanding of AI agents."
      }
    ]
  },
  "findings": [
    {
      "task_id": 1,
      "summary": "AI agents are software systems that autonomously perform tasks by observing their environment and taking actions to achieve specific goals, using reasoning and decision-making capabilities to interact with the world effectively.",
      "key_points": [
        "Autonomous operation without human intervention",
        "Perceive and respond to environmental changes",
        "Goal-oriented behavior through reasoning",
        "Ability to adapt and learn from interactions",
        "Designed to solve problems in dynamic environments"
      ],
      "criteria_met": true,
      "title": "Define AI agents",
      "model": "qwen3:4b",
      "duration_ms": 12030,
      "basis": "model_generated_analysis"
    }
  ],
  "steps_executed": 3,
  "model_calls": 2,
  "duration_ms": 19553
}
```

</details>

<details><summary>2-task workflow · complete JSON response</summary>

```json
{
  "execution_id": "bbdad404-9450-43fc-8863-04cf86c3888f",
  "status": "completed",
  "objective": "Compare REST APIs and WebSockets in exactly two tasks: request-response and bidirectional communication.",
  "plan": {
    "objective": "Compare REST APIs and WebSockets in exactly two tasks: request-response and bidirectional communication.",
    "tasks": [
      {
        "task_id": 1,
        "title": "Compare request-response mechanism",
        "instruction": "Explain how REST APIs handle request-response interactions versus how WebSockets manage bidirectional communication in real-time.",
        "completion_criteria": "Provide a concise comparison highlighting key differences in request-response flow for REST and bidirectional data exchange for WebSockets."
      },
      {
        "task_id": 2,
        "title": "Analyze bidirectional communication capabilities",
        "instruction": "Describe the bidirectional communication model in WebSockets and contrast it with REST's unidirectional nature, focusing on real-time updates and state management.",
        "completion_criteria": "Detail how WebSockets enable real-time, two-way communication while REST relies on separate requests for each interaction, emphasizing state handling differences."
      }
    ]
  },
  "findings": [
    {
      "task_id": 1,
      "summary": "This task asks for a comparison between REST API request-response interactions and WebSocket bidirectional communication, focusing on their mechanisms and flow differences.",
      "key_points": [
        "REST APIs use HTTP requests and responses for stateless, synchronous communication where each request requires a separate response cycle.",
        "WebSockets establish a persistent connection for bidirectional, real-time communication, enabling continuous data exchange without new connection setup per message.",
        "REST handles request-response via standard HTTP methods (GET, POST, etc.) with clear state boundaries per transaction.",
        "WebSuses bidirectional data flow where both client and server can send messages independently without waiting for the other.",
        "REST is stateless and typically uses a single connection per request, while WebSockets maintain a single persistent connection for multiple exchanges."
      ],
      "criteria_met": true,
      "title": "Compare request-response mechanism",
      "model": "qwen3:4b",
      "duration_ms": 18545,
      "basis": "model_generated_analysis"
    },
    {
      "task_id": 2,
      "summary": "This task requires analyzing how WebSockets enable bidirectional communication for real-time updates compared to REST's unidirectional request-response model, with emphasis on state management differences.",
      "key_points": [
        "WebSockets establish a persistent, full-duplex connection for real-time two-way data exchange",
        "REST operates through stateless, separate HTTP requests and responses for each interaction",
        "WebSuses stateful communication through the connection itself rather than request headers",
        "REST requires client-initiated requests for each state change, leading to latency in real-time scenarios",
        "WebSockets maintain session state through the established connection, reducing overhead for frequent interactions"
      ],
      "criteria_met": true,
      "title": "Analyze bidirectional communication capabilities",
      "model": "qwen3:4b",
      "duration_ms": 17046,
      "basis": "model_generated_analysis"
    }
  ],
  "steps_executed": 4,
  "model_calls": 3,
  "duration_ms": 54741
}
```

</details>

<details><summary>3-task workflow · complete JSON response</summary>

```json
{
  "execution_id": "c2f77c5a-0496-4bf9-8c13-00b7f9bb7edf",
  "status": "completed",
  "objective": "Compare Python and TypeScript for AI development in exactly three tasks: model training, backend integration, and frontend delivery.",
  "plan": {
    "objective": "Compare Python and TypeScript for AI development in exactly three tasks: model training, backend integration, and frontend delivery.",
    "tasks": [
      {
        "task_id": 1,
        "title": "Model Training Comparison",
        "instruction": "Identify key differences in model training workflows between Python and TypeScript, focusing on framework support, data handling, and computational efficiency.",
        "completion_criteria": "List at least three specific technical differences in model training where Python and TypeScript are used, with concrete examples of frameworks or libraries for each."
      },
      {
        "task_id": 2,
        "title": "Backend Integration Comparison",
        "instruction": "Analyze backend integration requirements for AI services when using Python versus TypeScript, including API design, database interactions, and deployment considerations.",
        "completion_criteria": "Provide a comparison table with two rows (Python and TypeScript) showing at least two backend-specific differences in implementation and deployment practices."
      },
      {
        "task_id": 3,
        "title": "Frontend Delivery Comparison",
        "instruction": "Assess frontend delivery challenges and solutions when integrating AI models built with Python or TypeScript, emphasizing real-time data flow and user interface responsiveness.",
        "completion_criteria": "Describe one concrete scenario where Python and TypeScript would lead to different frontend delivery experiences, including specific technical trade-offs."
      }
    ]
  },
  "findings": [
    {
      "task_id": 1,
      "summary": "This task compares model training workflows between Python and TypeScript, focusing on framework support, data handling, and computational efficiency. The task requires identifying at least three specific technical differences with concrete examples.",
      "key_points": [
        "Python is the primary language for model training with frameworks like TensorFlow and PyTorch, while TypeScript is not used for model training due to its static typing and lack of native machine learning libraries.",
        "Data handling in Python uses libraries such as NumPy and Pandas for structured data, whereas TypeScript lacks direct equivalents for large-scale data processing in model training workflows.",
        "Computational efficiency in Python benefits from optimized libraries and integration with hardware accelerators (e.g., GPU via CUDA), but TypeScript does not have native support for such optimizations in model training contexts."
      ],
      "criteria_met": true,
      "title": "Model Training Comparison",
      "model": "qwen3:4b",
      "duration_ms": 20624,
      "basis": "model_generated_analysis"
    },
    {
      "task_id": 2,
      "summary": "Comparison of backend integration requirements for AI services between Python and TypeScript, focusing on API design, database interactions, and deployment considerations",
      "key_points": [
        "Python typically uses RESTful APIs with JSON payloads for backend integration, while TypeScript often employs GraphQL or custom API patterns for more complex data structures",
        "Python's database integration commonly uses SQL databases with ORM frameworks like SQLAlchemy, whereas TypeScript prefers NoSQL databases with MongoDB or TypeORM for type-safe interactions",
        "Python backend deployments often leverage containerization with Docker and cloud services like AWS, while TypeScript requires more complex build processes for deployment with tools like Webpack or Docker for full-stack integration"
      ],
      "criteria_met": true,
      "title": "Backend Integration Comparison",
      "model": "qwen3:4b",
      "duration_ms": 16635,
      "basis": "model_generated_analysis"
    },
    {
      "task_id": 3,
      "summary": "This task compares frontend delivery challenges when integrating AI models built with Python or TypeScript, focusing on real-time data flow and user interface responsiveness. It requires describing one concrete scenario where the two languages lead to different frontend experiences with specific technical trade-offs.",
      "key_points": [
        "Frontend delivery requires handling real-time data flow and user interface responsiveness",
        "Python models typically require backend integration for frontend delivery (e.g., via REST APIs or WebSockets)",
        "TypeScript can directly handle frontend interactions with AI models through client-side JavaScript frameworks",
        "Real-time scenarios may favor TypeScript for direct client-side processing to avoid latency from backend intermediaries",
        "Trade-offs include Python's robust backend support versus TypeScript's immediate client-side responsiveness"
      ],
      "criteria_met": true,
      "title": "Frontend Delivery Comparison",
      "model": "qwen3:4b",
      "duration_ms": 19888,
      "basis": "model_generated_analysis"
    }
  ],
  "steps_executed": 5,
  "model_calls": 4,
  "duration_ms": 84111
}
```

</details>

## Handoff

The workflow is local, stateless across HTTP requests, sequential and subject to per-run limits. Several concurrent users can still contend for one model. Findings can be weak even when the analyst reports that criteria are met. These three timings characterize this machine and these objectives. Phase 3 design can build on the state machine once it defines evidence provenance, verification and access boundaries.

Implementation changes target the working tree on main. This phase includes no remote publication.

---

# Phase 1.1 stabilization · 2026-12-17

Orchiraa 0.1.0 retained its three endpoints, single-agent service and provider contract. The independent review left live generation unverified. This handoff records a fresh run against the installed model.

## Changes and offline verification

The original offline suite passed 30 tests with one live skip. After the dotenv, generation and HTTP error changes, the same command passed 47 tests, failed 0 and skipped only the live test (3.94 s). The first run of the new lifespan regression expected a URL without its normalized trailing slash. The corrected assertion passed. Dependency integrity passed with `pip check`.

Regression coverage now includes strict prefixed settings in a shared dotenv, sanitized errors, malformed Content-Length, 404 and 405 envelopes, non-standard status preservation, status probe failures, untagged model resolution, configurable generation options, blank final content, and real HTTPX startup and shutdown without inference.

## Live HTTP verification

Uvicorn started on 127.0.0.1:8000. Health returned version 0.1.0. The status probe reported Ollama available and qwen3:4b installed. The Ollama server reported version 0.40.22. Its model-show endpoint advertised completion, tools and thinking, with a thinking default of true.

These three requests used the existing defaults of 1024 generation tokens, a 120-second timeout and auto thinking mode. Each completed over loopback HTTP. Client elapsed time includes HTTP handling. The service duration covers the provider call. The UUIDs matched the response headers.

| Objective | HTTP | Execution ID | Configured / serving model | Service ms | Client ms | Valid, nonempty |
| --- | --- | --- | --- | ---: | ---: | --- |
| Explain what an AI agent is in three sentences. | 200 | ae92ccbe-2cb2-48b2-8760-635305ab2dec | qwen3:4b / qwen3:4b | 27962 | 27966 | Yes |
| Explain the difference between an AI agent and an LLM. | 200 | 99f16f49-4c25-4324-8554-e5c8ec8aec92 | qwen3:4b / qwen3:4b | 112751 | 112761 | Yes |
| List three benefits of multi-agent systems. | 200 | 255e10cf-deda-41ff-be4e-9353c8db2b6a | qwen3:4b / qwen3:4b | 61703 | 61711 | Yes |

Median service duration was 61.703 s across these three requests. The second response ends mid-sentence. The API validated the envelope and text, and it has no finish-reason field to establish why generation stopped. Treat the answer as incomplete.

### Response 1 · Explain what an AI agent is in three sentences.

The following JSON string preserves the exact generated output, including line breaks and spaces.

```json
"An AI agent is an autonomous system that perceives its environment and takes actions to achieve specific goals. It interacts with the real world (or simulated environments) by observing inputs and generating outputs based on its internal reasoning and learned knowledge. Unlike passive systems, AI agents actively make decisions and perform tasks to maximize their objectives within defined constraints."
```

### Response 2 · Explain the difference between an AI agent and an LLM.

The following JSON string preserves the exact generated output, including line breaks and spaces.

```json
"Here's a clear, structured explanation of the difference between an **AI agent** and an **LLM (Large Language Model)**, designed to avoid common confusion while emphasizing their relationship:\n\n---\n\n### 🔑 Core Difference in 1 Sentence\n> **An LLM is a *type of AI model* (like GPT-4) that processes language. An AI agent is a *software system* that *uses* models (like LLMs) to autonomously complete tasks in the real world.**\n\n---\n\n### 🧠 Deep Dive: What Each Actually Is\n\n| **Concept**       | **Definition**                                                                 | **Key Characteristics**                                                                 | **Real-World Example**                                  |\n|--------------------|------------------------------------------------------------------------------|--------------------------------------------------------------------------------------|---------------------------------------------------------|\n| **LLM (Large Language Model)** | A *specific type of AI model* trained on massive text data to understand and generate human-like language. | - **Passive**: Only processes text (no actions).<br>- **Language-focused**: Handles text, not other data (e.g., images, code).<br>- **No autonomy**: Requires human prompts to respond.<br>- **Examples**: GPT-3.5, Claude 3, Llama 3. | *ChatGPT answering \"What's the capital of France?\"* → **Just the language model responding**. |\n| **AI Agent**       | A *complete software system* that **autonomously** performs tasks by interacting with the real world (e.g.,"
```

### Response 3 · List three benefits of multi-agent systems.

The following JSON string preserves the exact generated output, including line breaks and spaces.

```json
"Here are three key benefits of **multi-agent systems (MAS)**, explained concisely and clearly:\n\n1. **Distributed Problem Solving**  \n   MAS decompose complex problems into smaller, manageable tasks that can be solved *in parallel* by specialized agents. This avoids bottlenecks, accelerates computation, and enables solutions to large-scale problems (e.g., traffic optimization, supply chain management) that would be infeasible for a single agent.\n\n2. **Scalability and Flexibility**  \n   Systems can dynamically scale up or down by adding/removing agents without redesigning the entire architecture. Agents can also adapt to new tasks or environmental changes (e.g., adding a new agent for a sudden demand spike in a smart grid), making MAS highly responsive to evolving real-world conditions.\n\n3. **Robustness and Fault Tolerance**  \n   If one agent fails or becomes unresponsive, others can often compensate or reroute tasks. This redundancy ensures system continuity even in unreliable environments (e.g., disaster response robots, healthcare monitoring systems), reducing the risk of total failure.\n\nThese benefits make MAS particularly valuable in real-world applications where complexity, adaptability, and resilience are critical—such as robotics, e-commerce, healthcare, and autonomous systems."
```

## Live integration and failure investigation

The first opt-in test at the original defaults failed (1 failed, 47 deselected in 109.08 s). The status probe succeeded. Orchiraa returned 502 on generation after 108.607 s with request ID `f95e78ce-fd74-42d8-9778-f31384366284`. Ollama logged an upstream HTTP 200 for chat. Raw replies are not retained, so the exact failed validation on that first request is unknown.

Direct diagnostic calls used the live test's objective and inspected only completion metadata. At the default budget, a repeat stopped normally after 229 generated tokens and produced 70 final characters. With an explicit false thinking flag, this installed model returned inline thinking tags in the content field. The adapter rejects such content. With a one-token cap, Ollama returned HTTP 200, a length stop, one generated token and zero final characters. A successful upstream status alone is insufficient to declare a usable generation.

With process-local overrides of 3072 maximum generation tokens and 300 seconds, the unchanged opt-in test passed (1 passed, 0 failed, 47 deselected in 20.10 s). The original settings remain the defaults. Answer length, latency and completion vary between runs.

The final full suite at the original defaults, `python -m pytest backend/tests --live-ollama -q`, passed all 48 tests, with 0 failed and 0 skipped in 50.59 s. This includes fresh real generation through application lifespan and the Ollama adapter.

## Git baseline and Phase 2 readiness

The initial commit on main contains the reviewed foundation. Inspect it with `git log --max-parents=0 --oneline`. The Windows account owns the workspace and the sandbox account owns its Git metadata. Git reproduced the dubious-ownership warning under the workspace owner's account. The owner approved command-scoped trust for the exact repository path. Author identity is supplied for this commit alone. No persistent exception or remote push is part of this baseline.

Git ignore checks covered the private dotenv, virtual environment, Python caches, log and temporary directories, key material and local model files. The public dotenv example is trackable. Staged paths and blobs were reviewed for credential patterns.

The stabilized service is ready to serve as a baseline for bounded Phase 2 development. Keep offline tests as the deterministic gate. A successful live response can still be cut short, and on this model a tight budget can leave the final answer empty. The workflow plan will need explicit validation of step completion. Phase 2 remains pending.

---

# Phase 01 handoff · 2026-12-17

**Orchiraa 0.1.0** · Foundation implemented and verified in the opened Orchiraa directory.

## Baseline and completed work

The workspace started empty and outside a Git repository. Initialized `main`. Detected Windows, Python 3.11.9, Node 24.16.0, Git 2.54.0.windows.1 and Ollama 0.40.22. The Python launcher did not enumerate the interpreter and Ollama's CLI was outside this shell's PATH. Direct Python invocation and the loopback Ollama API worked. The installed model list included `qwen3:4b`.

Created the application factory, typed API contracts, configuration, request limits, structured logs, provider boundary, Ollama adapter, single-agent service and tests. Added repository ownership rules and shared documentation. Frontend, orchestration, agent roles, tools, infrastructure and CI have reserved directories.

## Verification record

All commands ran from the repository root using `.\.venv\Scripts\python.exe`.

| Check | Observed result |
| --- | --- |
| `-m pytest backend/tests -q -rs` | 30 passed, 0 failed, 1 skipped in 0.28 s. The skip was the opt-in live test |
| `-m pytest backend/tests --live-ollama -q` | 31 passed, 0 failed, 0 skipped in 29.68 s, including real generation |
| `-m pip check` | No broken requirements |
| Uvicorn on 127.0.0.1:8000 | Successful startup and HTTP 200 from /health, version 0.1.0 |
| GET /api/v1/system/status | ollama available, qwen3:4b installed |
| POST /api/v1/agents/run over TCP | HTTP 200, qwen3:4b, execution 8f624832-8871-43f4-8112-92f42c5cdc89, measured generation 32421 ms |

The suite covers validation, error envelopes, byte limits with and without Content-Length, slow uploads, missing model configuration, CORS, provider injection, response parsing, status probing, connection failures, timeouts and a real local completion. During review, added coverage for a denied browser preflight and its JSON error envelope.

## Known limits and next steps

* Local, single-request execution with a generation budget of 1024 tokens. A model can reach the limit or produce inaccurate text. Completed means the provider returned a finished response.
* Local Ollama is the sole adapter. Model selection trades off latency, memory and answer quality. A timeout ends the backend's wait; model-server resource release is controlled by Ollama.
* Results return directly to the caller. Logs carry correlation and timings, with no durable run history, queue, retries, token telemetry, source verification or progress stream.
* The service assumes a trusted local machine. CORS controls browser access. Shared or public deployment needs an access-control design, concurrency limits and operational monitoring.
* License selection remains with the owner. Git contains a working tree ready for review.
* Next scoped work is a typed, bounded planner and analyst workflow. See ROADMAP before changing the v1 contract. Phase 2 implementation is pending.
