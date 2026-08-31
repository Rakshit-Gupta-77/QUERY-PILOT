import { expect, test } from "@playwright/test";

// Requires the real backend + Postgres + Redis running (see README "Running E2E tests").
// A brand-new signup is never a platform admin (that flag is only ever set out-of-band via
// backend/app/scripts/promote_admin.py — there is deliberately no API path to it), so this
// verifies the real, security-critical RBAC boundary: no Admin nav link, and the page itself
// refuses access even if navigated to directly. The full admin dashboard's own functionality
// is covered by the 21 backend tests in tests/test_admin.py against a real superadmin user.
test("a normal user has no Admin nav link and is refused direct access to /dashboard/admin", async ({ page }) => {
  const email = `e2e-admin-${Date.now()}@example.com`;
  const password = "Sup3rSecret1";

  await page.goto("/signup");
  await page.fill('input[name="full_name"]', "E2E Normal User");
  await page.fill('input[name="workspace_name"]', "E2E Normal Workspace");
  await page.fill('input[name="email"]', email);
  await page.fill('input[name="password"]', password);
  await page.click('button:has-text("Create account")');
  await page.waitForSelector("text=Account created");

  await page.waitForURL("**/login");
  await page.fill('input[name="email"]', email);
  await page.fill('input[name="password"]', password);
  await page.click('button:has-text("Log in")');
  await page.waitForURL("**/dashboard");

  await expect(page.locator('nav a:has-text("Admin")')).toHaveCount(0);

  await page.goto("/dashboard/admin");
  await expect(page.getByText("You don't have access to this page.")).toBeVisible();
});
