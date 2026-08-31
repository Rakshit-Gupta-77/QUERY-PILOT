import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  // The AI recommendation test makes a real call to whichever provider is
  // configured, which can be slow (or slow to fail) — give it room.
  timeout: 120_000,
  // Several concurrent Chromium instances against one dev server can starve
  // each other on constrained machines, producing spurious navigation
  // timeouts. These tests are fast enough that running serially costs little.
  workers: 1,
  retries: 0,
  use: {
    baseURL: "http://localhost:5173",
    screenshot: "only-on-failure",
  },
  webServer: {
    command: "npm run dev",
    url: "http://localhost:5173",
    reuseExistingServer: true,
    timeout: 30_000,
  },
});
