import { defineConfig } from "@playwright/test";

// Port 3100 and a separate build folder keep the tests apart from a development server.
export default defineConfig({
  testDir: "tests",
  workers: 1,
  use: { baseURL: "http://127.0.0.1:3100" },
  webServer: [
    { command: "node tests/mock-api.mjs", url: "http://127.0.0.1:8010/api/v1/tools" },
    {
      command: "npm run build && npm run start -- -p 3100",
      url: "http://127.0.0.1:3100",
      timeout: 240_000,
      env: { NEXT_PUBLIC_API_URL: "http://127.0.0.1:8010", NEXT_DIST_DIR: ".next-test", NEXT_TELEMETRY_DISABLED: "1" },
    },
  ],
});
