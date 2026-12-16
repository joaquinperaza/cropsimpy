// Offline integration. Run with Playwright and a built _runtime directory.
// BROWSER_CHANNEL=chrome node website/test_inputs_browser.mjs path/to/_runtime
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { dirname, extname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const site = dirname(fileURLToPath(import.meta.url));
const runtime = resolve(process.argv[2]);
const origin = "https://ide.test";
const errors = [];
const calls = [];
let personal = false;
const types = {
  ".js": "text/javascript", ".mjs": "text/javascript", ".json": "application/json",
  ".wasm": "application/wasm", ".css": "text/css", ".svg": "image/svg+xml", ".html": "text/html",
  ".ttf": "font/ttf", ".woff": "font/woff", ".woff2": "font/woff2",
};

const browser = await chromium.launch({ channel: process.env.BROWSER_CHANNEL });
const page = await browser.newPage({ viewport: { width: 1380, height: 880 } });
page.setDefaultTimeout(12000);
page.on("pageerror", e => { console.error(e); errors.push(e.message); });
const screenshot = async name => {
  if (process.env.SHOTS) await page.screenshot({ path: join(process.env.SHOTS, name + ".png") });
};
await page.route("**/*", async route => {
  const req = route.request();
  const url = new URL(req.url());
  if (url.hostname === "cropsimpy-assistant.demo.workers.dev" || url.hostname === "generativelanguage.googleapis.com") {
    const headers = { "Access-Control-Allow-Origin": origin, "Access-Control-Allow-Headers": "x-goog-api-key, content-type" };
    if (req.method() === "OPTIONS") return route.fulfill({ headers });
    const body = req.postDataJSON();
    calls.push(body);
    if (url.hostname === "generativelanguage.googleapis.com") {
      assert.equal(req.headers()["x-goog-api-key"], "session-only");
      assert.ok(!JSON.stringify(body).includes("session-only"));
      const text = JSON.stringify({ text: "Cropy here." });
      return route.fulfill({ headers, json: { candidates: [{ content: { parts: [{ text }] } }] } });
    }
    assert.equal(req.headers()["x-goog-api-key"], undefined);
    const context = body.context || {};
    const edit = context.kind?.startsWith("soil") ?
      { path: context.name, before: '"description": "Test loam"', after: '"description": "Updated loam"' }
      : { path: context.name, before: "print(22)", after: "print(42)" };
    return route.fulfill({ headers, json: { text: "Review this change.", edit } });
  }
  if (url.origin !== origin) return route.abort();
  if (url.pathname === "/ide/assistant-config.json") {
    return route.fulfill({ json: { endpoint: personal ? "" : "https://cropsimpy-assistant.demo.workers.dev/chat" } });
  }
  const match = url.pathname.match(/^\/(ide|_runtime)\/(.*)$/);
  if (!match) return route.fulfill({ status: 404 });
  const folder = match[1] === "ide" ? join(site, "ide") : runtime;
  const name = resolve(folder, decodeURIComponent(match[2]) || "index.html");
  assert.ok(name.startsWith(folder + "/"));
  const body = await readFile(name).catch(() => null);
  if (!body) return route.fulfill({ status: 404 });
  return route.fulfill({ body, contentType: types[extname(name)] ?? "application/octet-stream" });
});

const $ = selector => page.locator(selector);
const click = selector => $(selector).click();
const hidden = async selector => assert.ok(await $(selector).isHidden(), selector + " should be hidden");
const shown = selector => $(selector).waitFor({ state: "visible" });
const home = () => click(".activity[data-command=showInputs]");
async function start(kind, path) {
  await home();
  await click("." + kind + " .input-primary");
  await $("#dialog-input").fill(path);
  await click("#dialog-ok");
  await shown(".input-bar." + kind);
  await hidden("#panel");
}
const get = path => page.evaluate(p => monaco.editor.getModels().find(m => m.uri.path === "/" + p).getValue(), path);
const set = (path, text) => page.evaluate(([p, v]) =>
  monaco.editor.getModels().find(m => m.uri.path === "/" + p).setValue(v), [path, text]);
const send = async text => {
  await $("#assistant textarea").fill(text);
  await click(".chat-actions .input-primary");
  await shown(".chat-proposal .input-primary");
};
try {
  await page.goto(origin + "/ide/");
  await page.locator("#app:not(.loading) #python-status.python-ready").waitFor({ timeout: 60000 });
  await hidden("#panel");
  await click('#tree [data-path="main.py"]');
  await shown("#panel");
  await click("#panel [data-command=togglePanel]");
  await home();
  await hidden("#panel");
  await screenshot("inputs");
  await click('.tab[title="main.py"]');
  await hidden("#panel");
  await click("#show-panel");
  await shown("#panel");
  await start("soil", "Test.SOL");
  await $(".input-host [aria-label=Description]").first().fill("Test loam");
  await click(".input-bar .input-primary");
  await page.getByText("Saved", { exact: true }).waitFor();
  assert.equal((await $("#assistant-toggle").innerText()).trim(), "Cropy");
  await click("#assistant-toggle");
  await shown(".chat-intro strong");
  assert.match(await $(".chat-intro strong").innerText(), /Cropy, the cropsimpy assistant/);
  await click(".chat-source input");
  await send("Update the description");
  assert.equal(calls.length, 1);
  assert.ok((await get("Test.SOL")).includes("Test loam"));
  await screenshot("soil-chat");
  await click(".chat-proposal .input-primary");
  await page.getByText(/Applied to draft/).waitFor();
  await click("#assistant-toggle");
  await click(".text-mode");
  await shown("#panel");
  const soil = await get("Test.SOL");
  assert.match(soil, /Updated loam/);
  await set("Test.SOL", "this is invalid");
  await page.waitForTimeout(700);
  await hidden("#editor-modes");
  await set("Test.SOL", soil);
  await click(".form-mode");
  await hidden("#panel");
  await start("weather", "Test.WTH");
  await $(".input-host [aria-label='Station name']").fill("River station");
  await screenshot("weather");
  await click(".text-mode");
  await shown("#panel");
  assert.match(await get("Test.WTH"), /River station/);
  await home();
  await $(".input-card select").selectOption("SB");
  await click(".experiment .input-primary");
  await $("#dialog-input").fill("Test.SBX");
  await click("#dialog-ok");
  await shown(".input-bar.experiment");
  await screenshot("experiment");
  await $(".input-host [aria-label=Description]").first().fill("Soybean experiment");
  await click(".text-mode");
  await shown("#panel");
  assert.match(await get("Test.SBX"), /Soybean experiment/);
  await start("weather", "Station.json");
  await click(".text-mode");
  await shown("#panel");
  assert.ok(JSON.parse(await get("Station.json")).days.length);
  await click(".form-mode");
  await shown(".input-bar.weather");
  await click('.tab[title="main.py"]');
  await set("main.py", "print(22)");
  await hidden("#editor-modes");
  await $("#upload-input").setInputFiles({
    name: "large.csv", mimeType: "text/csv", buffer: Buffer.from("a,b\n" + "1,2\n".repeat(50000) + "secret-tail"),
  });
  await click('.tab[title="main.py"]');
  await click("#assistant-toggle");
  await click(".chat-source input");
  await $("#assistant select").selectOption({ label: "large.csv" });
  await send("Replace 22 with 42");
  assert.ok(!JSON.stringify(calls.at(-1)).includes("secret-tail"));
  assert.ok(JSON.stringify(calls.at(-1)).includes("large.csv"));
  assert.equal(await get("main.py"), "print(22)");
  await click(".chat-proposal .input-primary");
  assert.equal(await get("main.py"), "print(42)");
  await set("main.py", "print(22)");
  await send("Edit it again");
  await set("main.py", "print(23)");
  await click(".chat-proposal .input-primary");
  assert.equal(await get("main.py"), "print(23)");
  await click("#assistant-toggle");
  await home();
  await page.setViewportSize({ width: 390, height: 775 });
  await home();
  await screenshot("inputs-mobile");
  personal = true;
  await page.setViewportSize({ width: 1260, height: 810 });
  await page.reload();
  await shown("#app:not(.loading)");
  await click("#assistant-toggle");
  await $(".chat-setup input").fill("session-only");
  await click(".chat-setup button");
  await $("#assistant textarea").fill("Who are you?");
  await click(".chat-compose .input-primary");
  await page.getByText("Cropy here.").waitFor();
  assert.equal(await page.evaluate(() => JSON.stringify(localStorage).includes("session-only")), false);
  await page.reload();
  await shown("#app:not(.loading)");
  await click("#assistant-toggle");
  await shown(".chat-setup input");
  assert.equal(await $(".chat-setup input").inputValue(), "");
  await screenshot("cropy-personal");
  assert.deepEqual(errors, []);
  console.log("Visual inputs, panel preferences, shared Cropy and session-only key, edit previews, stale edits and bounded CSV passed.");
} catch (error) {
  console.error((await page.locator("body").innerText()).slice(-1100));
  await screenshot("inputs-failure");
  throw error;
} finally {
  await browser.close();
}
