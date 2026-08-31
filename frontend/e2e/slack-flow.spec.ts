import { expect, test } from "@playwright/test";

// Requires the real backend + Postgres + Redis running (see README "Running E2E tests").
// No real Slack app is registered in this environment, so this exercises the real
// "not connected" state and the connect button's error path end-to-end — the same
// graceful-degradation pattern used for Stripe billing and GitHub.
test("slack page shows connect prompt and surfaces the not-configured error", async ({ page }) => {
  const email = `e2e-sl-${Date.now()}@example.com`;
  const password = "Sup3rSecret1";

  await page.goto("/signup");
  await page.fill('input[name="full_name"]', "E2E Slack");
  await page.fill('input[name="workspace_name"]', "E2E Slack Workspace");
  await page.fill('input[name="email"]', email);
  await page.fill('input[name="password"]', password);
  await page.click('button:has-text("Create account")');
  await page.waitForSelector("text=Account created");

  await page.waitForURL("**/login");
  await page.fill('input[name="email"]', email);
  await page.fill('input[name="password"]', password);
  await page.click('button:has-text("Log in")');
  await page.waitForURL("**/dashboard");

  await page.click('nav a:has-text("Slack")');
  await page.waitForURL("**/dashboard/slack");
  await page.waitForSelector('h1:has-text("Slack")');

  await expect(page.getByText("Connect Slack to receive alerts")).toBeVisible();
  await page.click('button:has-text("Connect Slack")');
  await expect(page.getByText("Slack integration is not configured for this deployment.")).toBeVisible();
});
