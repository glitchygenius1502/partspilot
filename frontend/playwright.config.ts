import { defineConfig, devices } from "@playwright/test"

// End-to-end tests run against their own pair of loopback servers: the API with no LLM key (so
// the offline engine answers, the same way every run, and nothing is billed) and the production
// build, served by `vite preview` and proxying to it. `make e2e` from the repo root.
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
      // Deterministic solves: the same plans on every machine (a slow CI runner only takes longer),
      // so what passes here passes there. Wall-clock budgets make plan quality depend on the CPU.
      env: { GEMINI_API_KEY: "", PP_SOLVER_DETERMINISTIC: "1", PP_SESSION_RATE_PER_CLIENT: "500", PP_MAX_SESSIONS: "200" },
      reuseExistingServer: false,
      timeout: 120_000,
    },
    {
      // The bundle users get, in its own folder so your dist/ is untouched. Far lighter than the dev
      // server, which compiles hundreds of modules for every fresh browser context.
      command: `npx vite build --outDir dist-e2e --emptyOutDir --logLevel warn && npx vite preview --outDir dist-e2e --port ${WEB_PORT} --strictPort`,
      url: `http://127.0.0.1:${WEB_PORT}`,
      env: { PP_API_URL: `http://127.0.0.1:${API_PORT}`, PP_WEB_PORT: String(WEB_PORT) },
      reuseExistingServer: false,
      timeout: 240_000,
    },
  ],
})
