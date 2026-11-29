import { defineConfig, devices } from "@playwright/test"

// End-to-end tests run against their own pair of loopback servers: the API with no LLM key (so
// the offline engine answers, the same way every run, and nothing is billed) and Vite proxying to
// it. `make e2e` from the repo root.
const API_PORT = 8010
const WEB_PORT = 5180

export default defineConfig({
  testDir: "./e2e",
  timeout: 90_000,
  expect: { timeout: 15_000 },
  fullyParallel: true,
  workers: process.env.CI ? 2 : 3,
  retries: 0,
  reporter: [["list"]],
  use: {
    baseURL: `http://127.0.0.1:${WEB_PORT}`,
    viewport: { width: 1440, height: 900 },
    trace: "retain-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } } }],
  webServer: [
    {
      command: `uv run uvicorn app.main:app --host 127.0.0.1 --port ${API_PORT}`,
      cwd: "../backend",
      url: `http://127.0.0.1:${API_PORT}/api/health`,
      // Wall-clock solver budgets (the default): plans take seconds on any machine, CI included.
      env: { GEMINI_API_KEY: "", PP_SESSION_RATE_PER_CLIENT: "500", PP_MAX_SESSIONS: "200" },
      reuseExistingServer: false,
      timeout: 120_000,
    },
    {
      command: `npx vite --port ${WEB_PORT} --strictPort --bypass-lock`, // alongside your own dev server
      url: `http://127.0.0.1:${WEB_PORT}`,
      env: { PP_API_URL: `http://127.0.0.1:${API_PORT}`, PP_WEB_PORT: String(WEB_PORT) },
      reuseExistingServer: false,
      timeout: 120_000,
    },
  ],
})
