import { expect, test } from "@playwright/test";

// Requires the real backend + Postgres + Redis running (see README "Running E2E tests").
// No real GitHub App is registered in this environment, so this exercises the real
// "not connected" state and the connect button's error path end-to-end — the same
// graceful-degradation pattern used for Stripe billing.
test("github page shows connect prompt and surfaces the not-configured error", async ({ page }) => {
  const email = `e2e-gh-${Date.now()}@example.com`;
  const password = "Sup3rSecret1";

  await page.goto("/signup");
  await page.fill('input[name="full_name"]', "E2E GitHub");
  await page.fill('input[name="workspace_name"]', "E2E GitHub Workspace");
  await page.fill('input[name="email"]', email);
  await page.fill('input[name="password"]', password);
  await page.click('button:has-text("Create account")');
  await page.waitForSelector("text=Account created");

  await page.waitForURL("**/login");
  await page.fill('input[name="email"]', email);
  await page.fill('input[name="password"]', password);
  await page.click('button:has-text("Log in")');
  await page.waitForURL("**/dashboard");

  await page.click('nav a:has-text("GitHub")');
  await page.waitForURL("**/dashboard/github");

  await expect(page.getByText("Connect a GitHub repository")).toBeVisible();
  await page.click('button:has-text("Connect GitHub")');
  await expect(page.getByText("GitHub integration is not configured for this deployment.")).toBeVisible();
});
