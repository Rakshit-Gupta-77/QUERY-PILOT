import { expect, test } from "@playwright/test";

// Requires the real backend + Postgres + Redis running (see README "Running E2E tests").
// Connects to the app's own dev Postgres as a stand-in "customer database".
test("connect database -> analyze query -> see findings and plan", async ({ page }) => {
  const email = `e2e-q-${Date.now()}@example.com`;
  const password = "Sup3rSecret1";

  await page.goto("/signup");
  await page.fill('input[name="full_name"]', "E2E Query Test");
  await page.fill('input[name="workspace_name"]', "E2E Query Workspace");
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
  await expect(page.getByText("Dev Postgres")).toBeVisible();

  await page.click('nav a:has-text("Query analyzer")');
  await page.waitForURL("**/dashboard/queries");

  const textarea = page.locator("textarea");
  await textarea.fill("SELECT * FROM users WHERE email = 'nobody@example.com'");
  await page.click('button:has-text("Analyze")');

  await expect(page.getByText("SAFE_READ")).toBeVisible({ timeout: 10000 });
  await expect(page.getByText("Executed with EXPLAIN ANALYZE")).toBeVisible();
  await expect(page.getByText("Avoid SELECT *")).toBeVisible();
  // Whether Postgres picks a Seq Scan or an Index Scan here depends on this
  // shared dev database's current row count/statistics — assert a plan
  // rendered at all rather than a specific node type.
  await expect(page.getByText(/Scan/)).toBeVisible();

  // Real call to whichever AI provider is configured (or isn't) — no mocking.
  // Accept any of the honest outcomes: a real recommendation, "not configured"
  // (no GEMINI_API_KEY), or a network/service failure — never a crash.
  await page.click('button:has-text("Ask QueryPilot AI for a recommendation")');
  await expect(
    page.getByText(/AI recommendation|not configured|could not reach|rate-limited|AI service/i),
  ).toBeVisible({ timeout: 90000 });
});
