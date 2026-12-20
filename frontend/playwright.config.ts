import { defineConfig } from "@playwright/test";
import { randomUUID } from "node:crypto";
const token = (process.env.PARADOX_TEST_TOKEN ??= randomUUID());
export default defineConfig({
  testDir: "e2e",
  workers: 1,
  timeout: 120000,
  expect: { timeout: 25000 },
  use: {
    baseURL: "http://127.0.0.1:8876",
    channel: process.env.PLAYWRIGHT_CHANNEL || "msedge",
    reducedMotion: "reduce",
  },
  webServer: {
    command: "uv run --locked python -m tests.browser_server",
    cwd: "..",
    env: { PARADOX_TEST_TOKEN: token },
    url: "http://127.0.0.1:8876/",
    timeout: 90000,
  },
});
