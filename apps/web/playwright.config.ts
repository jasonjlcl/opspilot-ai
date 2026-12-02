import { fileURLToPath } from "node:url";
import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./tests",
  workers: 1,
  use: {
    baseURL: "http://127.0.0.1:15173",
    channel: "chrome",
    serviceWorkers: "block",
  },
  webServer: [
    {
      command: ".venv/bin/python tests/browser_server.py",
      cwd: fileURLToPath(new URL("../../", import.meta.url)),
      env: { PYTHONPATH: "apps/api/src" },
      url: "http://127.0.0.1:18000/api/v1/health",
      gracefulShutdown: { signal: "SIGINT", timeout: 5_000 },
      reuseExistingServer: false,
    },
    {
      command: "npm run dev -- --port 15173",
      env: { OPSPILOT_WEB_API_PORT: "18000" },
      url: "http://127.0.0.1:15173",
      reuseExistingServer: false,
    },
  ],
});
