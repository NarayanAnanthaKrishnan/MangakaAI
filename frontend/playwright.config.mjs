import { defineConfig } from "@playwright/test";
import { resolve } from "node:path";
export default defineConfig({
  testDir: "./tests",
  timeout: 45000,
  use: { baseURL: "http://127.0.0.1:3101", headless: true },
  webServer: [
    { command: "python -m uvicorn main:app --app-dir ../backend --host 127.0.0.1 --port 8101",
      url: "http://127.0.0.1:8101/api/health",
      env: { MANGAKA_TEST_MODE: "true", AUTO_VIDEO_DURATION: "8", SHOW_GEM_BALANCE: process.env.SHOW_GEM_BALANCE || "false", DATABASE_URL: "sqlite:///" + resolve(`../playwright-${process.pid}.sqlite3`).replaceAll("\\","/") },
      reuseExistingServer: false },
    { command: "npm run dev -- --port 3101", env: { BACKEND_ORIGIN: "http://127.0.0.1:8101", PLAYWRIGHT_DIST_DIR: ".next-playwright", NEXT_PUBLIC_SHOW_GEM_BALANCE: process.env.NEXT_PUBLIC_SHOW_GEM_BALANCE || "false" }, url: "http://127.0.0.1:3101", reuseExistingServer: false }
  ],
});
