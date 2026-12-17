import { expect, test, type Page } from "@playwright/test";

const MOCK = "http://127.0.0.1:8010";
const status = (page: Page) => page.getByTestId("status");
// Next.js adds its own empty alert for route changes, so match on content.
const alert = (page: Page, text: string) => page.getByRole("alert").filter({ hasText: text });

async function run(page: Page, objective: string) {
  await page.goto("/");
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
  await expect(box).toContainText("11111111-2222-4333-8444-555555555555");
  await expect(page.getByRole("heading", { name: "[1] Example article" })).toBeVisible();
});

test("reports a lost connection and can run again", async ({ page }) => {
  await run(page, "drop the connection");
  await expect(alert(page, "connection_lost")).toBeVisible();
  await page.getByLabel("Research objective").fill("Add two numbers");
  await page.getByRole("button", { name: "Run research" }).click();
  await expect(status(page)).toHaveText("Finished");
  await expect(alert(page, "connection_lost")).toHaveCount(0);
});

test("cancel closes the backend connection", async ({ page, request }) => {
  const count = async () => (await (await request.get(`${MOCK}/disconnects`)).json()).disconnects;
  const before = await count();
  await run(page, "hang forever");
  await expect(status(page)).toHaveText("Run tools, task 1");
  await page.getByRole("button", { name: "Cancel" }).click();
  await expect(status(page)).toHaveText("Cancelled");
  await expect.poll(count).toBe(before + 1);
  await expect(page.getByRole("button", { name: "Run research" })).toBeEnabled();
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

test("fits a phone without sideways scrolling", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 });
  await run(page, "Add two numbers");
  await expect(status(page)).toHaveText("Finished");
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360);
});
