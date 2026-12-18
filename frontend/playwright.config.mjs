import { defineConfig } from "@playwright/test";
import { resolve } from "node:path";
export default defineConfig({
  testDir: "./tests",
  timeout: 45000,
  use: { baseURL: "http://127.0.0.1:3000", headless: true },
  webServer: [
    { command: "python -m uvicorn main:app --app-dir ../backend --host 127.0.0.1 --port 8000",
      url: "http://127.0.0.1:8000/api/health",
      env: { MANGAKA_TEST_MODE: "true", DATABASE_URL: "sqlite:///" + resolve("../playwright.sqlite3").replaceAll("\\","/") },
      reuseExistingServer: !process.env.CI },
    { command: "npm run dev", url: "http://127.0.0.1:3000", reuseExistingServer: !process.env.CI }
  ],
});
