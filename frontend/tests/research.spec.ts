import { expect, test, type Page } from "@playwright/test";

const MOCK = "http://127.0.0.1:8010";
const TOKEN = "mock-token-for-browser-tests-0123456789";
const status = (page: Page) => page.getByTestId("status");
// Next.js adds its own empty alert for route changes, so match on content.
const alert = (page: Page, text: string) => page.getByRole("alert").filter({ hasText: text });
const form = (page: Page) => page.getByRole("form", { name: "Sign in" });
// The model chip sits in the sidebar on wide screens and in the top bar on narrow ones.
const backend = (page: Page) => page.getByTestId("backend").filter({ visible: true });
const READY = "mock:4b · 1/2 tools";

/** The signed-in account, from the menu beside Settings. */
async function account(page: Page) {
  const menu = page.getByRole("button", { name: "Account", exact: true });
  if ((await menu.getAttribute("aria-expanded")) !== "true") await menu.click();
  return page.getByTestId("account");
}

async function signOut(page: Page) {
  await account(page);
  await page.getByRole("button", { name: "Sign out", exact: true }).click();
}

/** Opens a screen listed under Resources. */
async function resource(page: Page, name: string) {
  await page.getByRole("link", { name: "Resources", exact: true }).click();
  await page.getByRole("link", { name, exact: true }).click();
}

async function signIn(page: Page, token = TOKEN) {
  await page.waitForURL(/\/sign-in/);
  await form(page).getByRole("button", { name: /^Use (the access token|an email and password)$/ }).waitFor();
  const toggle = form(page).getByRole("button", { name: "Use the access token" });
  if (await toggle.isVisible()) await toggle.click();
  await page.getByLabel("Access token").fill(token);
  await form(page).getByRole("button", { name: "Sign in", exact: true }).click();
}

async function signInAs(page: Page, email: string, password: string) {
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await form(page).getByRole("button", { name: "Sign in", exact: true }).click();
}

/** Opens a page, signing in with the token when the shell asks for it. */
async function open(page: Page, path: string) {
  await page.goto(path);
  const ready = backend(page).filter({ hasText: "tools" });
  await expect(ready.or(form(page))).toBeVisible();
  if (await form(page).isVisible()) await signIn(page);
  await expect(backend(page)).toHaveText(READY);
}

async function run(page: Page, objective: string, template?: string) {
  await open(page, "/playground");
  await page.getByLabel("Research objective").fill(objective);
  if (template) await page.getByLabel("Workflow template").selectOption({ label: template });
  await page.getByRole("button", { name: "Run research" }).click();
  await page.waitForURL(/\/monitor\?run=/);
}

test("shows each step live, then the cited report", async ({ page }) => {
  const dialogs: string[] = [];
  page.on("dialog", (dialog) => { dialogs.push(dialog.message()); void dialog.dismiss(); });
  await run(page, "Add two numbers");
  // A cold browser renders the first page slowly, so the reload test checks a live step instead.
  await expect(status(page)).toHaveText("Finished");
  // 11 model calls at 1,500 measured tokens each, as the backend reports them.
  await expect(page.getByTestId("tokens")).toHaveText(", 16,500 tokens");
  await expect(page.getByText("Accepted after 2 reviews")).toBeVisible();
  await expect(page.getByRole("list", { name: "Steps" }).getByRole("listitem")).toHaveCount(11);
  await expect(page.locator(".stage", { hasText: "Analyze" })).toContainText("Done");
  await expect(page.locator(".stage", { hasText: "Analyze" })).toContainText("2 times");

  await page.getByRole("link", { name: "Read the report" }).click();
  await expect(page.getByRole("heading", { name: "The sum is 405" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Example article" })).toHaveAttribute("href", "https://example.org/article");
  await expect(page.getByRole("link", { name: "Evidence 1" })).toHaveAttribute("href", "#evidence-e1");
  // Retrieved markup stays text.
  await expect(page.getByText("<img src=x onerror=alert(1)>")).toBeVisible();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download Markdown" }).click();
  expect((await download).suggestedFilename()).toBe("the-sum-is-405.md");

  await page.getByRole("link", { name: "Runs", exact: true }).click();
  await expect(page.getByRole("list", { name: "Saved runs" }).getByRole("listitem").filter({ hasText: "Add two numbers" }).first())
    .toContainText("16,500 tokens");
  expect(dialogs).toEqual([]);
});

test("plain arithmetic finishes with the calculator alone", async ({ page }) => {
  await run(page, "2 + 3");
  await expect(status(page)).toHaveText("Finished");
  await expect(page.getByRole("region", { name: "Progress", exact: true })).toContainText("0 model calls");
  await expect(page.locator(".stage", { hasText: "Run tools" })).toContainText("Done");
  for (const stage of ["Plan", "Analyze", "Review", "Write report"]) {
    await expect(page.locator(".stage", { hasText: stage })).toContainText("Skipped");
  }
});

test("names the failed step and keeps the evidence", async ({ page }) => {
  await run(page, "fail this run");
  const box = alert(page, "Stopped at “Analyze”");
  await expect(box).toContainText("The reviewer did not accept the answer");
  await expect(box).toContainText(/request [0-9a-f-]{36}/);
  // Tokens spent before the failure still show: 7 completed calls plus the failing one.
  await expect(page.getByTestId("tokens")).toHaveText(", 12,000 tokens");
  await page.getByRole("link", { name: "Open the evidence explorer" }).click();
  await expect(page.getByRole("heading", { name: "[1] Example article" })).toBeVisible();
  await expect(page.getByText("No report")).toBeVisible();
});

test("rejoins a run after the connection drops", async ({ page }) => {
  await run(page, "drop the connection");
  await expect(status(page)).toHaveText("Reconnecting");
  await expect(status(page)).toHaveText("Finished");
  // Every step appears once, so the page neither lost nor repeated an event.
  await expect(page.getByRole("list", { name: "Steps" }).getByRole("listitem")).toHaveCount(11);
  await expect(alert(page, "Connection lost")).toHaveCount(0);
});

test("reports a lost connection after several attempts", async ({ page }) => {
  await run(page, "unreachable backend");
  await expect(alert(page, "Connection lost")).toContainText("Reload this page to rejoin it", { timeout: 15_000 });
});

test("a reload returns to the active run", async ({ page }) => {
  await run(page, "Reload during this run");
  await expect(status(page)).toHaveText("Pick task, task 1");
  await page.reload();
  await expect(page.getByText("Reload during this run").first()).toBeVisible();
  await expect(page.getByRole("button", { name: "Cancel", exact: true })).toBeEnabled();
  await expect(status(page)).toHaveText("Finished");
  await expect(page.getByRole("list", { name: "Steps" }).getByRole("listitem")).toHaveCount(11);
});

test("opens a saved run while another continues", async ({ page }) => {
  await run(page, "First saved run");
  await expect(status(page)).toHaveText("Finished");
  await run(page, "hang in the background");
  await expect(status(page)).toHaveText("Run tools, task 1");
  await page.getByRole("link", { name: "Runs", exact: true }).click();
  const saved = page.getByRole("list", { name: "Saved runs" });
  await saved.getByRole("link", { name: "First saved run" }).first().click();
  await expect(status(page)).toHaveText("Finished");
  await page.getByRole("link", { name: "Runs", exact: true }).click();
  await expect(saved.getByRole("listitem").filter({ hasText: "hang in the background" }).first()).toContainText("Running");
  await saved.getByRole("link", { name: "hang in the background" }).first().click();
  await expect(status(page)).toHaveText("Run tools, task 1");
  await page.getByRole("button", { name: "Cancel", exact: true }).click();
  await expect(status(page)).toHaveText("Cancelled");
  await page.getByRole("link", { name: "Runs", exact: true }).click();
  await expect(saved.getByRole("listitem").filter({ hasText: "hang in the background" }).first()).toContainText("Cancelled");
});

test("cancel stops the run on the backend", async ({ page }) => {
  await run(page, "hang forever");
  await expect(status(page)).toHaveText("Run tools, task 1");
  await page.getByRole("button", { name: "Cancel", exact: true }).click();
  await expect(status(page)).toHaveText("Cancelled");
  const id = new URL(page.url()).searchParams.get("run");
  expect((await (await page.request.get(`${MOCK}/api/v1/runs/${id}`)).json()).status).toBe("cancelled");
  await expect(page.getByRole("button", { name: "Cancel", exact: true })).toHaveCount(0);
});

test("explains a busy backend and a missing run", async ({ page }) => {
  await open(page, "/playground");
  await page.getByLabel("Research objective").fill("busy backend");
  await page.getByRole("button", { name: "Run research" }).click();
  await expect(alert(page, "The run did not start")).toContainText("answers one question at a time");
  await page.goto("/monitor?run=00000000-0000-4000-8000-000000000000");
  await expect(alert(page, "Saved run not found")).toContainText("run_not_found");
});

test("asks for the token, rejects a wrong one and signs out", async ({ page }) => {
  // Each test starts without cookies, so the shell sends the page to sign in.
  await page.goto("/dashboard");
  await signIn(page, "wrong-token");
  await expect(alert(page, "That token is not correct.")).toBeVisible();
  await signIn(page, "locked");
  await expect(alert(page, "Too many wrong tokens")).toBeVisible();
  await signIn(page);
  await page.waitForURL(/\/dashboard$/);
  await expect(backend(page)).toHaveText(READY);
  await signOut(page);
  await page.waitForURL(/\/sign-in/);
  await page.goto("/history");
  await page.waitForURL(/\/sign-in\?next=%2Fhistory/);
});

test("a viewer reads runs but cannot start them", async ({ page }) => {
  await page.goto("/sign-in");
  await signInAs(page, "vera@example.com", "wrong-password");
  await expect(alert(page, "That email or password is not correct.")).toBeVisible();
  await signInAs(page, "vera@example.com", "viewer-password");
  await expect(await account(page)).toHaveText("vera@example.com, viewer");
  await resource(page, "Playground");
  await expect(page.getByRole("button", { name: "Run research" })).toBeDisabled();
  await expect(page.getByText("Ask an admin for the operator role")).toBeVisible();
  await resource(page, "Knowledge base");
  await expect(page.getByText("No documents yet.")).toBeVisible();
  await expect(page.getByLabel("Document file")).toHaveCount(0);
  await page.getByRole("link", { name: "Settings" }).click();
  await expect(page.getByRole("form", { name: "Change password" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Accounts" })).toHaveCount(0);
});

test("an admin adds an account, changes its role and sees the audit log", async ({ page }) => {
  await open(page, "/settings");
  await expect(await account(page)).toHaveText("Access token, admin");
  const create = page.getByRole("form", { name: "New account" });
  await create.getByLabel("Email").fill("otto@example.com");
  await create.getByLabel("Password").fill("short");
  await create.getByRole("button", { name: "Add account" }).click();
  await expect(alert(page, "8 to 100 characters")).toBeVisible();
  await create.getByLabel("Password").fill("operator-password");
  await create.getByLabel("Role").selectOption("operator");
  await create.getByRole("button", { name: "Add account" }).click();
  await expect(page.getByRole("list", { name: "Accounts" })).toContainText("otto@example.com");
  await page.getByLabel("Role of otto@example.com").selectOption("viewer");
  await expect(page.getByLabel("Role of otto@example.com")).toHaveValue("viewer");
  await page.getByRole("button", { name: "Refresh" }).click();
  await expect(page.getByRole("list", { name: "Audit log" })).toContainText("user.updated");
});

test("returns to the open run after a new sign-in", async ({ page }) => {
  await run(page, "expire the session");
  await page.waitForURL(/\/sign-in\?next=%2Fmonitor/);
  await signIn(page);
  await page.waitForURL(/\/monitor\?run=/);
  await expect(status(page)).toHaveText("Finished");
});

test("explains a rejected request", async ({ page }) => {
  await open(page, "/playground");
  await page.getByLabel("Research objective").fill("reject this");
  await page.getByRole("button", { name: "Run research" }).click();
  await expect(alert(page, "The run did not start")).toContainText("invalid_request");
});

test("explains an offline backend", async ({ page }) => {
  await page.route(`${MOCK}/**`, (route) => route.abort());
  await page.goto("/playground");
  await expect(backend(page)).toContainText("Backend offline");
  await page.getByRole("button", { name: "Run research" }).click();
  await expect(alert(page, "backend_unreachable")).toContainText("port 8000");
});

test("uploads, lists and deletes a document", async ({ page }) => {
  await open(page, "/knowledge");
  const list = page.getByRole("list", { name: "Documents" });
  await page.getByLabel("Document file").setInputFiles({
    name: "notes.md", mimeType: "", buffer: Buffer.from("# Notes\n\nThe sum of 148 and 257 is 405."),
  });
  await expect(page.getByLabel("Document title")).toHaveValue("notes.md");
  await page.getByLabel("Document title").fill("Field notes");
  await page.getByRole("button", { name: "Upload" }).click();
  await expect(list).toContainText("Field notes");
  await expect(list).toContainText("Text, 1 passage");
  await page.getByRole("button", { name: "Delete Field notes" }).click();
  await expect(list).toHaveCount(0);
  await expect(page.getByText("No documents yet.")).toBeVisible();
});

test("the composer's Documents button uploads a file directly", async ({ page }) => {
  await open(page, "/dashboard");
  const chooser = page.waitForEvent("filechooser");
  await page.getByRole("button", { name: "Documents" }).click();
  await (await chooser).setFiles({ name: "brief.md", mimeType: "", buffer: Buffer.from("# Brief\n\nTokyo is large.") });
  await expect(page).toHaveURL(/\/dashboard/);
  await expect(page.getByRole("status").filter({ hasText: "brief.md was added" })).toBeVisible();
  await expect(page.locator(".composer .chip", { hasText: "brief.md" })).toBeVisible();
  await open(page, "/knowledge");
  const list = page.getByRole("list", { name: "Documents" });
  await expect(list).toContainText("brief.md");
  await page.getByRole("button", { name: "Delete brief.md" }).click();
});

test("the dashboard answers in place, like a chat", async ({ page }) => {
  await open(page, "/dashboard");
  await page.getByLabel("What would you like to research?").fill("Add two numbers");
  await page.getByLabel("What would you like to research?").press("Enter");
  const conversation = page.getByRole("list", { name: "Conversation" });
  await expect(conversation.getByTestId("question")).toHaveText("Add two numbers");
  await expect(page).toHaveURL(/\/dashboard$/);
  const answer = conversation.getByRole("article", { name: "Answer" });
  await expect(answer.getByRole("heading", { name: "The sum is 405" })).toBeVisible();
  await expect(answer).toHaveAttribute("data-phase", "completed");
  await expect(answer.getByRole("link", { name: "Example article" })).toHaveAttribute("href", "https://example.org/article");
  await expect(answer.getByText("16,500 tokens")).toBeVisible();
  // The steps fold away once the answer is written, and open on request.
  await answer.getByText(/Worked through 11 steps/).click();
  await expect(answer.getByRole("list", { name: "Steps" }).getByRole("listitem")).toHaveCount(11);

  // A reload keeps the conversation; a new chat returns to the dashboard.
  await page.reload();
  await expect(page.getByRole("list", { name: "Conversation" }).getByTestId("question")).toHaveText("Add two numbers");
  await page.getByRole("button", { name: "New chat" }).click();
  await expect(page.getByRole("heading", { level: 1, name: /Welcome back/ })).toBeVisible();
});

test("a failed answer keeps what was found before it stopped", async ({ page }) => {
  await open(page, "/dashboard");
  await page.getByLabel("What would you like to research?").fill("Add and check, stuck");
  await page.getByLabel("What would you like to research?").press("Enter");
  const answer = page.getByRole("list", { name: "Conversation" }).getByRole("article", { name: "Answer" });
  await expect(answer).toHaveAttribute("data-phase", "failed");
  await expect(answer.getByRole("alert")).toContainText("The model took too long to answer");
  const found = answer.getByRole("region", { name: "Found before it stopped" });
  await expect(found).toContainText("1 of 2 tasks were finished and checked by the reviewer.");
  await expect(found.getByRole("heading", { name: "Add the numbers" })).toBeVisible();
  await expect(found).toContainText("148 plus 257 is 405.");
  await expect(found).toContainText("Sources: Example article");
  await page.getByRole("button", { name: "New chat" }).click();
});

test("an answer the reviewer never accepted says so above the answer", async ({ page }) => {
  await open(page, "/dashboard");
  await page.getByLabel("What would you like to research?").fill("Add these, doubt");
  await page.getByLabel("What would you like to research?").press("Enter");
  const answer = page.getByRole("list", { name: "Conversation" }).getByRole("article", { name: "Answer" });
  await expect(answer).toHaveAttribute("data-phase", "completed");
  const warning = answer.getByRole("region", { name: "Not fully verified" });
  await expect(warning).toContainText("The reviewer did not accept every part of this answer.");
  await expect(warning).toContainText("Add the numbers: The source is old");
  await page.getByRole("button", { name: "New chat" }).click();
  // An accepted answer shows no warning.
  await page.getByLabel("What would you like to research?").fill("Add these");
  await page.getByLabel("What would you like to research?").press("Enter");
  await expect(answer).toHaveAttribute("data-phase", "completed");
  await expect(answer.getByRole("region", { name: "Not fully verified" })).toHaveCount(0);
  await page.getByRole("button", { name: "New chat" }).click();
});

test("the end of an answer is not hidden behind the ask box", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 600 });
  await open(page, "/dashboard");
  await page.getByLabel("What would you like to research?").fill("Add these, doubt");
  await page.getByLabel("What would you like to research?").press("Enter");
  const answer = page.getByRole("list", { name: "Conversation" }).getByRole("article", { name: "Answer" });
  await expect(answer).toHaveAttribute("data-phase", "completed");
  // A finished answer brings its sources into view, above the ask box.
  const last = answer.getByRole("link", { name: "Example article" });
  const ask = page.getByRole("form", { name: "Ask" });
  await expect(async () => {
    const [a, b] = [await last.boundingBox(), await ask.boundingBox()];
    expect(a && b && a.y + a.height <= b.y).toBe(true);
  }).toPass({ timeout: 5000 });
  await page.getByRole("button", { name: "New chat" }).click();
});

test("with every tool off, the dashboard warns and the run is refused", async ({ page }) => {
  await open(page, "/tools");
  // Web search needs setup, so switching the calculator off leaves no tool to call.
  await page.getByRole("listitem").filter({ hasText: "calculator" }).getByRole("switch").click();
  await expect(page.getByTestId("tools-on")).toHaveText("1 of 2 on");
  await page.goto("/dashboard");
  await expect(backend(page)).toHaveText("mock:4b · 0/2 tools");
  await expect(page.getByTestId("no-tools")).toContainText("Every research tool is off");
  await page.getByLabel("What would you like to research?").fill("Add two numbers");
  await page.getByLabel("What would you like to research?").press("Enter");
  await expect(page.getByRole("alert").filter({ hasText: "no_tools_available" }))
    .toContainText("Turn on at least one tool under Tool registry");
  await page.getByTestId("no-tools").getByRole("link", { name: "Turn one on in the Tool registry" }).click();
  await page.getByRole("listitem").filter({ hasText: "calculator" }).getByRole("switch").click();
  await expect(page.getByTestId("tools-on")).toHaveText("2 of 2 on");
  await open(page, "/dashboard");
  await expect(page.getByTestId("no-tools")).toBeHidden();
});

test("the sidebar closes and opens, and stays as left", async ({ page }) => {
  await open(page, "/dashboard");
  const sidebar = page.locator("#sidebar");
  await expect(sidebar.getByRole("link", { name: "Runs", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Close sidebar" }).click();
  await expect(sidebar.getByRole("link", { name: "Runs", exact: true })).toBeHidden();
  await page.reload();
  await expect(page.getByRole("button", { name: "Open sidebar" })).toBeVisible();
  await page.getByRole("button", { name: "Open sidebar" }).click();
  await expect(sidebar.getByRole("link", { name: "Runs", exact: true })).toBeVisible();
});

test("an administrator switches a tool off and on", async ({ page }) => {
  await open(page, "/tools");
  const card = page.getByRole("listitem").filter({ hasText: "web_search" });
  const toggle = card.getByRole("switch");
  await expect(toggle).toHaveAttribute("aria-checked", "true");
  await expect(card.getByTestId("tool-state")).toHaveText("Needs setup");
  await expect(page.getByTestId("tools-on")).toHaveText("2 of 2 on");
  await toggle.click();
  await expect(toggle).toHaveAttribute("aria-checked", "false");
  await expect(card.getByTestId("tool-state")).toHaveText("Off");
  await expect(page.getByRole("status").filter({ hasText: "Web search is off for new runs." })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("listitem").filter({ hasText: "web_search" }).getByRole("switch"))
    .toHaveAttribute("aria-checked", "false");
  await page.getByRole("listitem").filter({ hasText: "web_search" }).getByRole("switch").click();
  await expect(page.getByTestId("tools-on")).toHaveText("2 of 2 on");
});

test("the landing page asks to sign in, and offers an existing session", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("link", { name: "Open the dashboard" }).first().click();
  await page.waitForURL(/\/sign-in\?next=%2Fdashboard/);
  await signIn(page);
  await page.waitForURL(/\/dashboard$/);
  await page.goto("/");
  await page.getByRole("link", { name: /Start a research run/ }).click();
  await page.waitForURL(/\/sign-in\?next=%2Fplayground/);
  const session = page.getByRole("region", { name: "Signed in" });
  await expect(session).toContainText("You are signed in as the access token, admin.");
  await session.getByRole("button", { name: "Continue" }).click();
  await page.waitForURL(/\/playground$/);
  await page.goto("/sign-in");
  await page.getByRole("button", { name: "Use another account" }).click();
  await expect(form(page)).toBeVisible();
  await page.goto("/dashboard");
  await page.waitForURL(/\/sign-in\?next=%2Fdashboard/);
});

test("a new visitor signs up with an email, then signs in with it", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: /Multiple agents\./ })).toBeVisible();
  await page.getByRole("link", { name: "Sign in", exact: true }).click();
  await page.getByRole("button", { name: "Create account" }).click();
  const signUp = page.getByRole("form", { name: "Create account" });
  await signUp.getByLabel("Email").fill("Newcomer@Example.com");
  await signUp.getByLabel("Password", { exact: true }).fill("a long password!");
  await signUp.getByLabel("Repeat the password").fill("a different one!");
  await signUp.getByRole("button", { name: "Create account" }).click();
  await expect(alert(page, "The two passwords differ.")).toBeVisible();
  await signUp.getByLabel("Repeat the password").fill("a long password!");
  await signUp.getByRole("button", { name: "Create account" }).click();
  await page.waitForURL(/\/dashboard$/);
  // An admin made an account before, so this one is an operator.
  await expect(await account(page)).toHaveText("newcomer@example.com, operator");
  await expect(page.getByRole("heading", { name: "Welcome back, newcomer" })).toBeVisible();
  await expect(page.getByTestId("pace")).toContainText("Only you and the admins can see your questions");
  // A visitor who has used the hour's questions is told when to come back.
  await page.getByLabel("What would you like to research?").fill("Over my quota");
  await page.getByLabel("What would you like to research?").press("Enter");
  await expect(page.getByRole("alert").filter({ hasText: "run_quota_reached" })).toContainText("Try again in 42 minutes.");
  // Templates are shared, so a visitor uses them but cannot change them.
  await page.getByRole("link", { name: "Build", exact: true }).click();
  await expect(page.getByRole("button", { name: "Save template" })).toBeDisabled();
  await expect(page.getByText("Only an admin can save or delete templates.")).toBeVisible();

  await signOut(page);
  await page.waitForURL(/\/sign-in/);
  await page.getByRole("button", { name: "Create account" }).click();
  await signUp.getByLabel("Email").fill("newcomer@example.com");
  await signUp.getByLabel("Password", { exact: true }).fill("another long one!");
  await signUp.getByLabel("Repeat the password").fill("another long one!");
  await signUp.getByRole("button", { name: "Create account" }).click();
  await expect(alert(page, "An account with this email already exists.")).toBeVisible();
  await page.getByRole("button", { name: "Sign in", exact: true }).first().click();
  await signInAs(page, "newcomer@example.com", "a long password!");
  await page.waitForURL(/\/dashboard$/);
  await expect(await account(page)).toHaveText("newcomer@example.com, operator");
});

test("a template pauses its run until an operator approves", async ({ page }) => {
  await open(page, "/builder");
  await page.getByLabel("Name").fill("Checked sums");
  await page.getByRole("button", { name: /Approval gate/ }).click();
  await page.getByLabel(/Every call/).check();
  await page.getByRole("button", { name: /Research/ }).click();
  await page.getByLabel("Every available tool, including ones added later").uncheck();
  await page.getByRole("button", { name: "Save template" }).click();
  await expect(page.getByText("Saved “Checked sums”.")).toBeVisible();
  await expect(page.getByRole("list", { name: "Templates" })).toContainText("Checked sums");

  await run(page, "Add with approval", "Checked sums");
  await expect(status(page)).toHaveText("Waiting for approval");
  await expect(page.getByTestId("pending-count")).toHaveText("1");
  const card = page.getByRole("article", { name: "Approval for task 1" });
  await expect(card).toContainText("148+257");
  await card.getByRole("button", { name: "Approve" }).click();
  await expect(status(page)).toHaveText("Finished");
  await page.getByRole("link", { name: "Approvals" }).click();
  await expect(page.getByRole("list", { name: "Decided approvals" })).toContainText("Add with approval");
  await expect(page.getByText("Nothing waits for approval.")).toBeVisible();
});

test("a rejection in the approval center stops the run", async ({ page }) => {
  await run(page, "Reject the tools", "Checked sums");
  await expect(status(page)).toHaveText("Waiting for approval");
  const id = new URL(page.url()).searchParams.get("run");
  await page.getByRole("link", { name: "Approvals" }).click();
  const card = page.getByRole("article").filter({ hasText: "Reject the tools" });
  await card.getByRole("button", { name: "Reject" }).click();
  await page.goto(`/monitor?run=${id}`);
  await expect(alert(page, "An operator rejected")).toContainText("approval_rejected");
});

test("an admin gives an agent standing guidance", async ({ page }) => {
  await open(page, "/agents");
  await page.getByRole("button", { name: /Report agent/ }).click();
  await page.getByLabel("Guidance").fill("Lead with the number.");
  await page.getByRole("button", { name: "Save guidance" }).click();
  await expect(page.getByText("Saved. Later runs use it.")).toBeVisible();
  await expect(page.getByRole("button", { name: /Report agent/ })).toContainText("Guided");
  await page.reload();
  await page.getByRole("button", { name: /Report agent/ }).click();
  await expect(page.getByLabel("Guidance")).toHaveValue("Lead with the number.");
});

test("every screen opens without errors", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await open(page, "/dashboard");
  // The workspace shows the topology map and the run trace of the newest run.
  await expect(page.getByRole("region", { name: "Live agent topology" })).toContainText("Live Agent Topology");
  await expect(page.getByRole("region", { name: "Run trace" })).toContainText("Run Trace");
  for (const [link, heading] of [["Tool registry", "Tool registry"], ["Analytics", "Analytics"], ["Evidence", "Evidence explorer"],
    ["Reports", "Final report"], ["Live monitor", "Live execution"], ["Agent studio", "Agent studio"]]) {
    await resource(page, link);
    await expect(page.getByRole("heading", { level: 1, name: heading })).toBeVisible();
  }
  await page.getByRole("link", { name: "Build", exact: true }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Workflow builder" })).toBeVisible();
  await resource(page, "Tool registry");
  await expect(page.getByRole("list", { name: "Tools" })).toContainText("Evaluate a bounded arithmetic expression");
  await resource(page, "Analytics");
  await expect(page.getByRole("img", { name: /Runs started/ })).toBeVisible();
  expect(errors).toEqual([]);
});

test("fits a phone without sideways scrolling", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 });
  await run(page, "Add two numbers");
  await expect(status(page)).toHaveText("Finished");
  for (const path of ["/monitor", "/", "/dashboard", "/builder", "/analytics"]) {
    if (path !== "/monitor") await page.goto(path);
    await page.waitForLoadState("networkidle");
    expect(await page.evaluate(() => document.documentElement.scrollWidth), path).toBeLessThanOrEqual(360);
  }
});
