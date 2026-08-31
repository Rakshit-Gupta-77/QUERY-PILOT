import { expect, test } from "@playwright/test";

// Requires the real backend + Postgres + Redis running (see README "Running E2E tests").
test("connect database -> see health score -> alerts page loads", async ({ page }) => {
  const email = `e2e-m-${Date.now()}@example.com`;
  const password = "Sup3rSecret1";

  await page.goto("/signup");
  await page.fill('input[name="full_name"]', "E2E Monitoring");
  await page.fill('input[name="workspace_name"]', "E2E Monitoring Workspace");
  await page.fill('input[name="email"]', email);
  await page.fill('input[name="password"]', password);
  await page.click('button:has-text("Create account")');
  await page.waitForSelector("text=Account created");

  await page.waitForURL("**/login");
  await page.fill('input[name="email"]', email);
  await page.fill('input[name="password"]', password);
  await page.click('button:has-text("Log in")');
  await page.waitForURL("**/dashboard");

  await page.click('nav a:has-text("Databases")');
  await page.waitForURL("**/dashboard/databases");
  await page.click('button:has-text("Connect database")');
  await page.fill('input[name="name"]', "Dev Postgres");
  await page.fill('input[name="host"]', "localhost");
  await page.fill('input[name="port"]', "5442");
  await page.fill('input[name="database_name"]', "querypilot");
  await page.fill('input[name="username"]', "querypilot");
  await page.fill('input[name="password"]', "querypilot");
  await page.click('button:has-text("Save connection")');
  await page.waitForSelector("text=Dev Postgres");

  await page.click("text=Dev Postgres");
  await expect(page.getByText("/ 100 database health")).toBeVisible({ timeout: 10000 });
  await expect(page.getByText("Query Performance")).toBeVisible();
  await expect(page.getByText("Index Efficiency")).toBeVisible();

  await page.click('nav a:has-text("Alerts")');
  await page.waitForURL("**/dashboard/alerts");
  await expect(page.getByText("No alerts")).toBeVisible();
});
