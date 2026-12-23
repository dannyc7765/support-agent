import { defineConfig } from "@playwright/test";

// Expects the compose stack to be running with the fake model.
export default defineConfig({
  testDir: "e2e",
  fullyParallel: true,
  workers: 3,
  timeout: 30_000,
  retries: 0,
  use: { baseURL: process.env.BASE_URL ?? "http://127.0.0.1:18080", screenshot: "only-on-failure" },
});
