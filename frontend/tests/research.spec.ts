import { expect, test, type Page } from "@playwright/test";

const MOCK = "http://127.0.0.1:8010";
const status = (page: Page) => page.getByTestId("status");
// Next.js adds its own empty alert for route changes, so match on content.
const alert = (page: Page, text: string) => page.getByRole("alert").filter({ hasText: text });

const TOKEN = "mock-token-for-browser-tests-0123456789";

async function signIn(page: Page, token = TOKEN) {
  // Wait for the form, which opens on username and password, then switch to the token.
  await page.getByRole("button", { name: /^Use (the access token|a username and password)$/ }).waitFor();
  const toggle = page.getByRole("button", { name: "Use the access token" });
  if (await toggle.isVisible()) await toggle.click();
  await page.getByLabel("Access token").fill(token);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
}

async function signInAs(page: Page, username: string, password: string) {
  await page.getByLabel("Username").fill(username);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
}

async function run(page: Page, objective: string) {
  await page.goto("/");
  if (await page.getByTestId("backend").filter({ hasText: /Sign in|Ready/ }).textContent() === "Sign in to continue") {
    await signIn(page);
  }
  await expect(page.getByTestId("backend")).toHaveText("Ready. mock:4b, 1 of 2 tools available");
  await page.getByLabel("Research objective").fill(objective);
  await page.getByRole("button", { name: "Run research" }).click();
}

test("shows each step live, then the cited report", async ({ page }) => {
  const dialogs: string[] = [];
  page.on("dialog", (dialog) => { dialogs.push(dialog.message()); void dialog.dismiss(); });
  await run(page, "Add two numbers");
  await expect(status(page)).toHaveText("Pick task, task 1");
  await expect(page.getByRole("heading", { name: "The sum is 405" })).toHaveCount(0);

  await expect(status(page)).toHaveText("Finished");
  await expect(page.getByRole("heading", { name: "The sum is 405" })).toBeVisible();
  // 11 model calls at 1,500 measured tokens each, as the backend reports them.
  await expect(page.getByTestId("tokens")).toHaveText(", 16,500 tokens");
  await expect(page.getByRole("list", { name: "Saved runs" })).toContainText("Finished");
  await expect(page.getByRole("list", { name: "Saved runs" }).getByRole("button", { name: /Add two numbers/ }).first())
    .toContainText("16,500 tokens");
  await expect(page.getByText("Accepted after 2 reviews")).toBeVisible();
  await expect(page.getByRole("list", { name: "Steps" }).getByRole("listitem")).toHaveCount(11);
  await expect(page.locator(".stage", { hasText: "Analyze" })).toBeVisible();
  await expect(page.locator(".stage", { hasText: "Analyze" })).toContainText("Done, 2 times");
  await expect(page.getByRole("link", { name: "Example article" })).toHaveAttribute("href", "https://example.org/article");
  await expect(page.getByRole("link", { name: "Evidence 1" })).toHaveAttribute("href", "#evidence-e1");
  // Retrieved markup stays text.
  await expect(page.getByText("<img src=x onerror=alert(1)>")).toBeVisible();
  expect(dialogs).toEqual([]);
});

test("names the failed step and keeps the evidence", async ({ page }) => {
  await run(page, "fail this run");
  const box = alert(page, "Stopped at “Analyze”");
  await expect(box).toContainText("The reviewer did not accept the answer");
  await expect(box).toContainText(/request [0-9a-f-]{36}/);
  // Tokens spent before the failure still show: 7 completed calls plus the failing one.
  await expect(page.getByTestId("tokens")).toHaveText(", 12,000 tokens");
  await expect(page.getByRole("heading", { name: "[1] Example article" })).toBeVisible();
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
  await expect(page.getByRole("button", { name: "Run research" })).toBeEnabled();
});

test("a reload returns to the active run", async ({ page }) => {
  await run(page, "Reload during this run");
  await expect(status(page)).toHaveText("Pick task, task 1");
  await page.reload();
  await expect(page.getByLabel("Research objective")).toHaveValue("Reload during this run");
  await expect(page.getByRole("button", { name: "Cancel", exact: true })).toBeEnabled();
  await expect(status(page)).toHaveText("Finished");
  await expect(page.getByRole("list", { name: "Steps" }).getByRole("listitem")).toHaveCount(11);
  await page.reload();
  await expect(page.getByRole("heading", { name: "The sum is 405" })).toBeVisible();
});

test("opens a saved run while another continues", async ({ page }) => {
  await run(page, "First saved run");
  await expect(status(page)).toHaveText("Finished");
  await page.getByLabel("Research objective").fill("hang in the background");
  await page.getByRole("button", { name: "Run research" }).click();
  await expect(status(page)).toHaveText("Run tools, task 1");
  const saved = page.getByRole("list", { name: "Saved runs" });
  await saved.getByRole("button", { name: "First saved run" }).first().click();
  await expect(page.getByRole("heading", { name: "The sum is 405" })).toBeVisible();
  await saved.getByRole("button", { name: /hang in the background.*Running/ }).click();
  await expect(status(page)).toHaveText("Run tools, task 1");
  await page.getByRole("button", { name: "Cancel", exact: true }).click();
  await expect(status(page)).toHaveText("Cancelled");
  await expect(saved.getByRole("button", { name: /hang in the background.*Cancelled/ })).toBeVisible();
});

test("cancel stops the run on the backend", async ({ page }) => {
  await run(page, "hang forever");
  await expect(status(page)).toHaveText("Run tools, task 1");
  await page.getByRole("button", { name: "Cancel", exact: true }).click();
  await expect(status(page)).toHaveText("Cancelled");
  const id = new URL(page.url()).searchParams.get("run");
  expect((await (await page.request.get(`${MOCK}/api/v1/runs/${id}`)).json()).status).toBe("cancelled");
  await expect(page.getByRole("button", { name: "Run research" })).toBeEnabled();
});

test("explains a busy backend and a missing run", async ({ page }) => {
  await run(page, "busy backend");
  await expect(alert(page, "The run did not start")).toContainText("Open it under Saved runs");
  await page.goto("/?run=00000000-0000-4000-8000-000000000000");
  await expect(alert(page, "Saved run not found")).toContainText("run_not_found");
});

test("asks for the token, rejects a wrong one and signs out", async ({ page }) => {
  // Each test starts without cookies, so the page asks for the token.
  await page.goto("/");
  await expect(page.getByTestId("backend")).toHaveText("Sign in to continue");
  await expect(page.getByLabel("Research objective")).toHaveCount(0);
  await signIn(page, "wrong-token");
  await expect(alert(page, "That token is not correct.")).toBeVisible();
  await signIn(page, "locked");
  await expect(alert(page, "Too many wrong tokens")).toBeVisible();
  await signIn(page);
  await expect(page.getByTestId("backend")).toHaveText("Ready. mock:4b, 1 of 2 tools available");
  await page.getByRole("button", { name: "Sign out", exact: true }).click();
  await expect(page.getByTestId("backend")).toHaveText("Sign in to continue");
});

test("a viewer reads runs but cannot start them", async ({ page }) => {
  await page.goto("/");
  await signInAs(page, "vera", "wrong-password");
  await expect(alert(page, "That username or password is not correct.")).toBeVisible();
  await signInAs(page, "vera", "viewer-password");
  await expect(page.getByTestId("account")).toHaveText("vera, viewer");
  await expect(page.getByRole("button", { name: "Run research" })).toBeDisabled();
  await expect(page.getByText("Ask an admin for the operator role")).toBeVisible();
  await expect(page.getByLabel("Document file")).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Accounts" })).toHaveCount(0);
  await expect(page.getByRole("form", { name: "Change password" })).toBeVisible();
});

test("an admin adds an account, changes its role and sees the audit log", async ({ page }) => {
  await page.goto("/");
  await signIn(page);
  await expect(page.getByTestId("account")).toHaveText("Access token, admin");
  const form = page.getByRole("form", { name: "New account" });
  await form.getByLabel("Username").fill("otto");
  await form.getByLabel("Password").fill("short");
  await form.getByRole("button", { name: "Add account" }).click();
  await expect(alert(page, "12 to 256 characters")).toBeVisible();
  await form.getByLabel("Password").fill("operator-password");
  await form.getByLabel("Role").selectOption("operator");
  await form.getByRole("button", { name: "Add account" }).click();
  const accounts = page.getByRole("list", { name: "Accounts" });
  await expect(accounts).toContainText("otto");
  await page.getByLabel("Role of otto").selectOption("viewer");
  await expect(page.getByLabel("Role of otto")).toHaveValue("viewer");
  await page.getByRole("button", { name: "Refresh" }).click();
  await expect(page.getByRole("list", { name: "Audit log" })).toContainText("user.updated");
});

test("returns to the open run after a new sign-in", async ({ page }) => {
  await run(page, "expire the session");
  await expect(page.getByTestId("backend")).toHaveText("Sign in to continue");
  await signIn(page);
  await expect(page.getByLabel("Research objective")).toHaveValue("expire the session");
  await expect(status(page)).toHaveText("Finished");
});

test("explains a rejected request", async ({ page }) => {
  await run(page, "reject this");
  await expect(alert(page, "The run did not start")).toContainText("invalid_request");
});

test("explains an offline backend", async ({ page }) => {
  await page.route(`${MOCK}/**`, (route) => route.abort());
  await page.goto("/");
  await expect(page.getByTestId("backend")).toContainText("Backend offline");
  await page.getByRole("button", { name: "Run research" }).click();
  await expect(alert(page, "backend_unreachable")).toContainText("port 8000");
});

test("uploads, lists and deletes a document", async ({ page }) => {
  await page.goto("/");
  await signIn(page);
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

test("fits a phone without sideways scrolling", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 });
  await run(page, "Add two numbers");
  await expect(status(page)).toHaveText("Finished");
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360);
});
