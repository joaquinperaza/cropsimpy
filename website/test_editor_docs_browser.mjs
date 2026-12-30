// The documentation of the editor's suggestions and hovers. Run with Playwright and a built
// _runtime directory: BROWSER_CHANNEL=chrome node website/test_editor_docs_browser.mjs path/to/_runtime
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { dirname, extname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const site = dirname(fileURLToPath(import.meta.url));
const runtime = resolve(process.argv[2]);
const origin = "https://ide.test";
const types = {
  ".js": "text/javascript", ".mjs": "text/javascript", ".json": "application/json",
  ".wasm": "application/wasm", ".css": "text/css", ".svg": "image/svg+xml", ".html": "text/html",
};
const setup = `from cropsimpy.management import Experiment
experiment = Experiment.from_filex("data/KSAS8101.WHX")
`;

const browser = await chromium.launch({ channel: process.env.BROWSER_CHANNEL });
const page = await browser.newPage({ viewport: { width: 1380, height: 880 }, deviceScaleFactor: 2 });
page.setDefaultTimeout(20000);
const errors = [];
page.on("pageerror", (e) => errors.push(e.message));
await page.route("**/*", async (route) => {
  const url = new URL(route.request().url());
  if (url.origin !== origin) return route.abort();
  const match = url.pathname.match(/^\/(ide|_runtime)\/(.*)$/);
  if (!match) return route.fulfill({ status: 404 });
  const folder = match[1] === "ide" ? join(site, "ide") : runtime;
  const name = resolve(folder, decodeURIComponent(match[2]) || "index.html");
  assert.ok(name.startsWith(folder + "/"));
  const body = await readFile(name).catch(() => null);
  if (!body) return route.fulfill({ status: 404 });
  return route.fulfill({ body, contentType: types[extname(name)] ?? "application/octet-stream" });
});

const details = page.locator(".suggest-details-container");
const row = page.locator(".suggest-widget .monaco-list-row.focused");

/** Type an expression at the end of the script and wait for its suggestion. */
async function suggest(expression, name) {
  await page.keyboard.press("Escape");
  await page.evaluate((text) => {
    const editor = monaco.editor.getEditors()[0];
    editor.setValue(text);
    editor.setPosition(editor.getModel().getFullModelRange().getEndPosition());
    editor.focus();
  }, setup + expression.slice(0, -1));
  await page.keyboard.type(expression.slice(-1));
  await row.filter({ hasText: name }).waitFor();
}
const shot = async (name) => {
  if (process.env.SHOTS) {
    await page.screenshot({ path: join(process.env.SHOTS, name + ".png"), clip: { x: 300, y: 60, width: 1000, height: 300 } });
  }
};

try {
  await page.goto(origin + "/ide/");
  await page.locator("#app:not(.loading) #python-status.python-ready").waitFor({ timeout: 60000 });
  await page.locator('#tree [data-path="main.py"]').click();

  // The comment of a field, which the API reference shows too.
  await suggest("experiment.fertilizers[0].applications[0].famn", "famn");
  await details.getByText("N applied, kg/ha").waitFor();
  assert.match(await row.innerText(), /famn: float \| None/);
  await shot("field");

  // The docstring of a method.
  await suggest("experiment.fertiliz", "fertilizer");
  await details.getByText("Return the fertilizer applications of a level.").first().waitFor();
  await shot("method");

  // A field without a comment keeps its type and opens no panel.
  await suggest("experiment.fertilizers[0].level", "level");
  await page.waitForTimeout(1500);
  assert.ok(await details.isHidden());
  assert.match(await row.innerText(), /level: int/);
  await shot("undocumented");

  // The hover reads the same comments.
  await suggest("experiment.treatments[0].cu", "cu");
  await page.keyboard.press("Escape");
  await page.locator(".view-line span", { hasText: /cu$/ }).last().hover();
  const box = await page.evaluate(() => {
    const editor = monaco.editor.getEditors()[0];
    const at = editor.getScrolledVisiblePosition(editor.getPosition());
    const rect = editor.getDomNode().getBoundingClientRect();
    return { x: rect.left + at.left - 6, y: rect.top + at.top + at.height / 2 };
  });
  await page.mouse.move(box.x, box.y);
  await page.locator(".monaco-hover").getByText("cultivar level").waitFor();
  await shot("hover");

  assert.deepEqual(errors, []);
  console.log("The editor documents its suggestions.");
} finally {
  await browser.close();
}
