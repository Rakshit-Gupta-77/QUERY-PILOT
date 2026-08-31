import { expect, test } from "@playwright/test";

// Requires the real backend + Postgres + Redis running (see README "Running E2E tests").
// No real STRIPE_SECRET_KEY is configured in this environment, so this exercises the
// real "billing not configured" graceful-degradation path end-to-end (not mocked) —
// the same pattern used for the Gemini "AI service unavailable" E2E coverage.
test("billing page shows trial plan, usage, and a graceful not-configured state", async ({ page }) => {
  const email = `e2e-b-${Date.now()}@example.com`;
  const password = "Sup3rSecret1";

  await page.goto("/signup");
  await page.fill('input[name="full_name"]', "E2E Billing");
  await page.fill('input[name="workspace_name"]', "E2E Billing Workspace");
  await page.fill('input[name="email"]', email);
  await page.fill('input[name="password"]', password);
  await page.click('button:has-text("Create account")');
  await page.waitForSelector("text=Account created");

  await page.waitForURL("**/login");
  await page.fill('input[name="email"]', email);
  await page.fill('input[name="password"]', password);
  await page.click('button:has-text("Log in")');
  await page.waitForURL("**/dashboard");

  await page.click('nav a:has-text("Billing")');
  await page.waitForURL("**/dashboard/billing");
  await page.waitForSelector('h1:has-text("Billing")');

  const main = page.getByRole("main");
  await expect(main.getByText("Free Trial")).toBeVisible();
  await expect(main.getByText("TRIALING")).toBeVisible();
  await expect(main.getByText("Databases", { exact: true })).toBeVisible();
  await expect(main.getByText("Analyses", { exact: true })).toBeVisible();
  await expect(main.getByText("AI optimizations", { exact: true })).toBeVisible();

  await expect(page.getByText(/billing is not configured for this deployment yet/i)).toBeVisible();

  const proCard = page.getByTestId("plan-card-pro");
  await expect(proCard.getByRole("heading", { name: "Pro" })).toBeVisible();
  await expect(proCard.getByRole("button", { name: "Not available" })).toBeDisabled();
});
