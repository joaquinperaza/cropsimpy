/*
 * Offline Playwright test against the built site's actual runtime. From the repo root:
 *   BROWSER_CHANNEL=chrome node website/test_acceleration_browser.mjs path/to/_runtime
 * Omit BROWSER_CHANNEL to use Playwright's Chromium. No test code runs on a server.
 */
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { dirname, extname, join, resolve, sep } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";
import { unzipFiles, zipFiles } from "./ide/util.js";

const ide = join(dirname(fileURLToPath(import.meta.url)), "ide");
const runtime = resolve(process.argv[2]);
const config = JSON.parse(await readFile(join(runtime, "runtime.json"), "utf8"));
const { wasmWheel, wheel } = config;
const origin = "https://ide.test";
const types = {
  ".js": "text/javascript", ".mjs": "text/javascript", ".json": "application/json",
  ".wasm": "application/wasm", ".css": "text/css", ".svg": "image/svg+xml", ".html": "text/html",
  ".ttf": "font/ttf", ".woff": "font/woff", ".woff2": "font/woff2",
};

// Use the public "Run on the Web IDE" entry point. Save a digest of all daily and summary
// variables for each treatment, including their unrounded values before plotting.
let code = `
import hashlib, json, sys
from cropsimpy.core import acceleration, fortran
from cropsimpy.crops import utils
from cropsimpy.crops.crgro import _power
assert sys.platform == "emscripten"
print("Acceleration", acceleration.ENABLED)
if acceleration.ENABLED:
    assert fortran.single is acceleration.native.single
    assert utils.tabex_real is acceleration.native.tabex_real
    assert _power.exp_real is acceleration.native.exp_real
    print(acceleration.native.__file__)

def record(crop, simulation):
    data = [dict(simulation.summary), list(simulation.daily)]
    encoded = json.dumps(data, default=str, sort_keys=True).encode()
    print("RESULT", crop, simulation.trtnum, hashlib.sha256(encoded).hexdigest())
`;
const examples = [
  ["maize_first_simulation", 'record("MZCER", result)', 1],
  ["soybean_first_simulation", 'record("soybean", result)', 1],
  ["canola_nitrogen_response", 'for r in results: record("canola", r)', 4],
  ["wheat_nwheat", 'for r in runs: record("WHAPS", r)', 6],
  ["maize_ixim", 'record("MZIXM", result)', 1],
  ["wheat_cropsim", 'record("CSCRPWH", cropsim)\nrecord("CSCERWH", ceres)', 2],
  ["barley_cropsim", 'record("CSCRPBA", result)', 1],
  ["rice_nitrogen", 'for r in results: record("RICER", r)', 6],
  ["sorghum_nitrogen", 'for r in results: record("SGCER", r)', 3],
  ["potato_first_simulation", 'record("PTSUB", result)', 1],
];
for (const [file, check] of examples) {
  const source = await readFile(join(ide, "examples", file + ".py"), "utf8");
  // Keep variables local to each example so a missing result cannot use a previous run.
  // Static imports let Pyodide discover plotting and table dependencies.
  const body = (source + "\n" + check).split("\n").map((line) => "    " + line).join("\n");
  code += "\ndef " + file + "():\n" + body + "\n" + file + "()\n";
}
const treatmentCount = examples.reduce((total, [, , count]) => total + count, 0);

async function simulate(browser, mode) {
  const context = await browser.newContext({ serviceWorkers: "block" });
  const page = await context.newPage();
  const requested = [];
  const errors = [];
  const warnings = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("console", (message) => {
    if (message.type() === "warning") warnings.push(message.text());
  });
  await context.route("**/*", async (route) => {
    const url = new URL(route.request().url());
    // Sign-in is irrelevant and no external site should be contacted.
    if (url.origin !== origin) return route.fulfill({ status: 204 });
    const match = url.pathname.match(/^\/(ide|_runtime)\/(.*)$/);
    if (!match) return route.fulfill({ status: 404 });
    const root = match[1] === "ide" ? ide : runtime;
    const name = decodeURIComponent(match[2]) || "index.html";
    const path = resolve(root, name);
    assert.ok(path.startsWith(root + sep));
    if (name === "runtime.json" && mode === "portable") {
      return route.fulfill({ json: { ...config, wasmWheel: undefined } });
    }
    if (name === wasmWheel || name === wheel) requested.push(name);
    if (name === wasmWheel && mode === "missing") return route.fulfill({ status: 404 });
    let body = await readFile(path);
    if (name === wasmWheel && mode === "broken") {
      // The ZIP opens normally, but the browser cannot link the damaged side module.
      const files = await unzipFiles(body);
      const binary = Object.keys(files).find((file) => file.endsWith(".so"));
      assert.ok(binary);
      files[binary] = new Uint8Array(4);
      body = Buffer.from(await zipFiles(files).arrayBuffer());
    }
    return route.fulfill({
      body, contentType: types[extname(path)] ?? "application/octet-stream",
      headers: { "Cross-Origin-Opener-Policy": "same-origin", "Cross-Origin-Embedder-Policy": "require-corp" },
    });
  });
  try {
    await page.goto(`${origin}/ide/#name=check_${mode}&code=${Buffer.from(code).toString("base64url")}`);
    await page.locator(".console-ok, .console-error").first().waitFor({ state: "attached", timeout: 300000 });
    const text = await page.locator("#console").textContent();
    assert.match(text, new RegExp(`✓ Finished.*${examples.length} figures`));
    assert.ok(text.includes("Acceleration " + (mode === "native" ? "True" : "False")));
    assert.deepEqual(errors, []);
    if (mode === "native") {
      assert.deepEqual(requested, [wasmWheel]);
      assert.match(text, /_cast\.cpython-\d+-wasm32-emscripten\.so/);
    } else if (mode === "portable") {
      assert.deepEqual(requested, [wheel]);
    } else {
      assert.deepEqual(requested, [wasmWheel, wheel]);
      assert.ok(warnings.some((message) => message.includes("Using Python")));
    }
    const records = text.match(/RESULT \w+ \d+ [a-f0-9]{64}/g) ?? [];
    assert.equal(records.length, treatmentCount, text);
    return records;
  } finally {
    await context.close();
  }
}

const browser = await chromium.launch({ channel: process.env.BROWSER_CHANNEL });
try {
  console.log(`Chromium ${browser.version()}, Pyodide ${config.pyodide}`);
  const reference = await simulate(browser, "native");
  console.log("PASS", wasmWheel, ...reference);
  for (const mode of ["portable", "missing", "broken"]) {
    assert.deepEqual(await simulate(browser, mode), reference, mode);
    console.log(`PASS ${mode} matches all ${treatmentCount} treatments in the accelerated Web IDE`);
  }
} finally {
  await browser.close();
}
