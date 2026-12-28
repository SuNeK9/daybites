import { defineConfig } from "@playwright/test";
import { existsSync, readFileSync } from "node:fs";
const uiPort = Number(process.env.DAYBITES_TEST_WEB_PORT || 13177);
const pythonPort = Number(process.env.DAYBITES_API_PORT || 18299);
if (![uiPort,pythonPort].every(n=>Number.isInteger(n) && n>1023 && n<65536)) throw Error("Invalid test port");
if (uiPort===pythonPort || [uiPort,pythonPort].some(n=>[3179,8199].includes(n))) throw Error("Use separate non-production ports for tests");
const manifest=".next/routes-manifest.json";
if (existsSync(manifest)) {
  const rewrite = JSON.parse(readFileSync(manifest,"utf8")).rewrites?.afterFiles;
  const target = "http://127.0.0.1:"+pythonPort+"/api/:path*";
  if (!Array.isArray(rewrite) || rewrite.find(route=>route.source==="/api/:path*")?.destination!==target)
    throw Error("Rebuild the isolated test UI with DAYBITES_API_PORT="+pythonPort);
}
const baseURL = "http://127.0.0.1:"+uiPort;
const runtime = process.env.DAYBITES_TEST_RUNTIME === "2";
const python = process.env.DAYBITES_TEST_PYTHON || (process.platform === "win32" ? "backend\\.venv\\Scripts\\python.exe" : "backend/.venv/bin/python");
const webkit=process.env.DAYBITES_TEST_BROWSER==="webkit";
export default defineConfig({
  testDir: "./tests", testMatch: runtime ? "runtime.spec.ts" : "journal.spec.ts", workers: 1, timeout: 25_000,
  use: {
    baseURL, viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true,
    browserName: webkit?"webkit":"chromium",
    channel: webkit ? undefined : process.env.DAYBITES_TEST_BROWSER || "chrome", screenshot: "only-on-failure",
    actionTimeout: 5500,
  },
  webServer: [
    {
      command: "node node_modules/next/dist/bin/next start --hostname 127.0.0.1 --port "+uiPort,
      url: baseURL, reuseExistingServer: false,
      env: { NEXT_TELEMETRY_DISABLED: "1", DAYBITES_API_PORT: String(pythonPort), DAYBITES_CHAT: runtime ? "1" : "0", DAYBITES_LAB: "1", DAYBITES_DB_PATH: "data/lab.sqlite" },
    },
    {
      command: JSON.stringify(python.replaceAll("\\\\","/").replaceAll("\\","/"))+" backend/e2e.py",
      url: "http://127.0.0.1:"+pythonPort+"/health", reuseExistingServer: false,
      env: {
        DAYBITES_API_PORT:String(pythonPort), DAYBITES_TEST_WEB_PORT:String(uiPort), DAYBITES_TEST_RUNTIME:runtime?"2":"1",
        DAYBITES_INVITES: JSON.stringify(Object.fromEntries(Array.from({length:14}, (_,i) =>
          ["fixture-" + i, "daybites-local-test-only-" + i]))),
      },
    },
  ],
});
