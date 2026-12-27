import { test, expect } from "@playwright/test";
import { readFileSync } from "node:fs";
import vm from "node:vm";
import ts from "typescript";

function fixture(fetch) {
  const storage = () => {
    const data = new Map();
    return { getItem: key => data.get(key) || null, setItem: (key, value) => data.set(key, value), removeItem: key => data.delete(key) };
  };
  const environment = {
    process: { env: { NEXT_PUBLIC_REQUIRE_USER_API_KEY: "true" } },
    window: { location: { href: "https://studio.example/", origin: "https://studio.example" }, dispatchEvent() {} },
    sessionStorage: storage(), localStorage: storage(), Event: class {}, URL, fetch,
  };
  function load(file, require) {
    const module = { exports: {} };
    const source = ts.transpileModule(readFileSync(file, "utf8"), { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 } }).outputText;
    vm.runInNewContext(source, { ...environment, module, exports: module.exports, require });
    return module.exports;
  }
  const keys = load("src/lib/mageKey.ts", () => {});
  const studio = load("src/lib/studio.ts", () => keys);
  return { keys, studio };
}

test("an old 401 cannot clear a newer connection", async () => {
  let reply;
  const { keys, studio } = fixture(() => new Promise(resolve => { reply = resolve; }));
  keys.connectKey("mage_sk_test_old", false);
  const request = studio.api("/projects").catch(() => {});
  keys.connectKey("mage_sk_test_new", false);
  reply({ ok: false, status: 401, json: async () => ({ detail: "Check key" }) });
  await request;
  expect(keys.mageKey()).toBe("mage_sk_test_new");
});

test("credential requests reject redirects and external API URLs", async () => {
  let options;
  const { keys, studio } = fixture(async (_url, init) => { options = init; return { ok: true, json: async () => ({}) }; });
  keys.connectKey("mage_sk_test_redirect", false);
  await studio.api("/projects");
  expect(options.redirect).toBe("error");
  expect(() => keys.studioApiUrl("https://external.example/api/uploads/test")).toThrow();
});
