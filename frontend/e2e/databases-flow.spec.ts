import { expect, test } from "@playwright/test";

// Requires the real backend + Postgres + Redis running (see README "Running E2E tests").
// Connects to the app's own dev Postgres instance as a stand-in "customer database" —
// it's a real, reachable Postgres, which is all this flow needs to prove out.
test("connect database -> test connection -> discover schema", async ({ page }) => {
  const email = `e2e-db-${Date.now()}@example.com`;
  const password = "Sup3rSecret1";

  await page.goto("/signup");
  await page.fill('input[name="full_name"]', "E2E DB Test");
  await page.fill('input[name="workspace_name"]', "E2E DB Workspace");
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
  await expect(page.getByText("No databases connected")).toBeVisible();

  await page.click('button:has-text("Connect database")');
  await page.fill('input[name="name"]', "Dev Postgres");
  await page.fill('input[name="host"]', "localhost");
  await page.fill('input[name="port"]', "5442");
  await page.fill('input[name="database_name"]', "querypilot");
  await page.fill('input[name="username"]', "querypilot");
  await page.fill('input[name="password"]', "querypilot");
  await page.click('button:has-text("Save connection")');

  await expect(page.getByText("Dev Postgres")).toBeVisible();
  await page.click("text=Dev Postgres");

  await page.click('button:has-text("Test connection")');
  await expect(page.getByText("Connected")).toBeVisible({ timeout: 10000 });

  await page.click('button:has-text("Discover schema")');
  await expect(page.getByText("public.users")).toBeVisible({ timeout: 10000 });
});
