import { expect, test } from "@playwright/test";

// Requires the real backend + Postgres + Redis running (see README "Running E2E tests").
test("signup -> login -> dashboard -> team", async ({ page }) => {
  const email = `e2e-${Date.now()}@example.com`;
  const password = "Sup3rSecret1";

  await page.goto("/");
  await page.click("text=Start 14-Day Free Trial");
  await page.waitForSelector("text=Start your 14-day free trial");

  await page.fill('input[name="full_name"]', "E2E Test");
  await page.fill('input[name="workspace_name"]', "E2E Workspace");
  await page.fill('input[name="email"]', email);
  await page.fill('input[name="password"]', password);
  await page.click('button:has-text("Create account")');
  await page.waitForSelector("text=Account created");

  await page.waitForURL("**/login");
  await page.fill('input[name="email"]', email);
  await page.fill('input[name="password"]', password);
  await page.click('button:has-text("Log in")');

  await page.waitForURL("**/dashboard");
  await expect(page.getByText("E2E Workspace")).toBeVisible();
  await expect(page.getByText("14 days left in your free trial")).toBeVisible();
  await expect(page.getByText("You're on the Free Trial plan")).toBeVisible();

  await page.click('nav a:has-text("Team")');
  await page.waitForURL("**/dashboard/team");
  await expect(page.getByText("Add a member")).toBeVisible();
  await expect(page.getByRole("cell", { name: email })).toBeVisible();
});
