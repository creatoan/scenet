import { defineConfig, devices } from "@playwright/test";

/**
 * The playground in a real browser, against the built site (#386).
 *
 * `npm run build` first: these tests serve `dist/` as `vite preview` serves it, the same
 * files GitHub Pages publishes, so what passes here is what a visitor loads. Nothing is
 * fetched from anywhere else; the page's own Content-Security-Policy would refuse it.
 *
 * Chromium only, for now: the compiler runs under Pyodide, the same WebAssembly in every
 * engine, and one browser is what keeps the job affordable on every pull request.
 */
const PORT = 4179;

export default defineConfig({
  testDir: "e2e",
  testMatch: "*.spec.ts",
  // Traces and screenshots of failed tests, somewhere git already ignores.
  outputDir: "node_modules/.cache/playwright/test-results",
  // One worker: each page boots its own Pyodide, which is the heavy part, and several at
  // once on a two-core runner only make each slower.
  workers: 1,
  fullyParallel: false,
  forbidOnly: process.env["CI"] !== undefined,
  // A retry would hide exactly the flakiness these tests must not have.
  retries: 0,
  // Booting the compiler takes ten to twenty seconds on a cold page; walking the gallery
  // compiles every example in one page and has its own, longer, budget.
  timeout: 120_000,
  expect: { timeout: 60_000 },
  reporter: process.env["CI"] !== undefined ? [["list"], ["github"]] : "list",
  use: {
    baseURL: `http://127.0.0.1:${PORT}/`,
    // Light, so the colours the highlighting test reads are the light theme's.
    colorScheme: "light",
    // Tall enough that Monaco renders every line of the highlighting fixtures.
    viewport: { width: 1400, height: 1600 },
    acceptDownloads: true,
    trace: "retain-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"], viewport: { width: 1400, height: 1600 } } }],
  webServer: {
    command: `npx vite preview --host 127.0.0.1 --port ${PORT} --strictPort`,
    url: `http://127.0.0.1:${PORT}/`,
    reuseExistingServer: false,
    timeout: 60_000,
  },
});
