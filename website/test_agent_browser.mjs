// Test the complete Cropy tool loop against local Monaco, IndexedDB and Pyodide.
// Only the Gemini service is simulated. All external requests are intercepted.
// BROWSER_CHANNEL=chrome node website/test_agent_browser.mjs path/to/_runtime
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { dirname, extname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const site = dirname(fileURLToPath(import.meta.url));
const runtime = resolve(process.argv[2]);
const origin = "https://ide.test";
const key = "test-key-never-in-content";
const path = "research/trial.py";
const question = "Give the third dryland plot a second look. Save the analysis under research, repair any errors and chart the canopy.";
const before = "treatment = treatment_from_notebook";
const after = "treatment = 3";
const source = `${before}
from pathlib import Path
from cropsimpy.core.simulation import simulate
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather
import matplotlib.pyplot as plt

cultivar = Cultivar.from_cul("data/WHCER048.CUL", "IB0488")
result = simulate(
    Experiment.from_filex("data/KSAS8101.WHX"), treatment,
    weather=Weather.from_wth("data/KSAS8101.WTH", "data/KSAS8201.WTH"),
    soil=Soil.from_sol("data/SOIL.SOL", "IBWH980018"),
    cultivar=cultivar,
    ecotype=Ecotype.from_eco("data/WHCER048.ECO", cultivar.eco),
    species=Species.from_spe("data/WHCER048.SPE"),
)
report = f"Plot {treatment} produced {result.summary['HWAM']:.0f} kg/ha"
print(report)
Path("research/summary.txt").write_text(report)
display([{"treatment": treatment, "yield": result.summary["HWAM"]}])
plt.plot([day["DAP"] for day in result.daily], [day["LAID"] for day in result.daily])
plt.show()
`;
const expected = "Plot 3 produced 4848 kg/ha"; // Native cropsimpy 0.0.5 yields 4847.501953125.
const calls = [
  ["list_files", { intent: "create_script" }],
  ["write_file", { path, content: source }],
  ["run_file", { path }],
  ["replace_text", { path, before, after }],
  ["run_file", { path }],
];
const mime = {
  ".js": "text/javascript", ".mjs": "text/javascript", ".json": "application/json",
  ".wasm": "application/wasm", ".css": "text/css", ".svg": "image/svg+xml", ".html": "text/html",
  ".ttf": "font/ttf", ".woff": "font/woff", ".woff2": "font/woff2",
};

const browser = await chromium.launch({ channel: process.env.BROWSER_CHANNEL });
const page = await browser.newPage({ viewport: { width: 1400, height: 940 } });
page.setDefaultTimeout(15000);
const $ = selector => page.locator(selector);
const send = $(".chat-compose .input-primary");
const agent = $("#cropy-agent");
const prompt = $("#assistant textarea");
const read = filename => page.evaluate(async name => {
  const { Workspace } = await import("./workspace.js");
  return (await Workspace.open()).readText(name);
}, filename);
const errors = Promise.withResolvers();
page.on("pageerror", errors.reject);
const paused = Promise.withResolvers();
const resume = Promise.withResolvers();
const finished = Promise.withResolvers();
let phase = "chat";
let step = 0;
let lastModel;
let chatRequests = 0;
let cancelledRequests = 0;
let rejected = 0, editStep = 0;
const editQuestion = "Change this example and run the saved file.";
const newExample = 'from math import sqrt\nprint("edited", int(sqrt(289)))\n';
const editOutput = "edited 17";

function assertToolResult(body) {
  // Gemini requires the complete signed model turn, then the matching tool result.
  assert.deepEqual(body.contents.at(-2), lastModel);
  const reply = body.contents.at(-1);
  assert.equal(reply.role, "user");
  const { functionResponse } = reply.parts[0];
  const { functionCall } = lastModel.parts[0];
  assert.equal(functionResponse.id, functionCall.id);
  assert.equal(functionResponse.name, functionCall.name);
  const result = functionResponse.response;
  assert.ok(result && typeof result === "object");
  switch (step) {
    case 1:
      assert.ok(result.files.some(name => name.startsWith("data/")));
      assert.ok(result.total >= result.files.length);
      break;
    case 2:
    case 4:
      assert.equal(result.path, path);
      break;
    case 3:
      assert.equal(result.ok, false);
      assert.match(result.error, /NameError/);
      assert.match(result.error, /treatment_from_notebook/);
      break;
    case 5:
      assert.equal(result.ok, true, result.error);
      assert.ok(result.output.includes(expected), result.output);
      assert.equal(result.figures, 1);
      assert.equal(result.tables, 1);
      assert.ok(result.changed.includes("research/summary.txt"));
      break;
    default:
      assert.fail("The agent sent an unexpected follow-up request");
  }
}

async function provider(route) {
  const req = route.request();
  const headers = { "Access-Control-Allow-Origin": origin, "Access-Control-Allow-Headers": "x-goog-api-key, content-type" };
  if (req.method() === "OPTIONS") return route.fulfill({ headers });
  assert.equal(req.method(), "POST");
  assert.equal(req.headers()["x-goog-api-key"], key);
  assert.ok(!req.postData().includes(key));
  const body = req.postDataJSON();
  const names = (body.tools ?? []).flatMap(tool => (tool.functionDeclarations ?? []).map(fn => fn.name));
  const reply = content => route.fulfill({ headers, json: { candidates: [{ content, finishReason: "STOP" }] } });
  const unexpectedWrite = { role: "model", parts: [{
    functionCall: { id: "unauthorized", name: "write_file", args: { path: "unexpected.py", content: "print(1)" } },
  }] };
  if (phase === "chat") {
    assert.equal(++chatRequests, 1);
    assert.ok(!names.includes("write_file"));
    return reply(unexpectedWrite); // A malicious reply must not opt the user in.
  }
  const call = (name, args) => reply({ role: "model", parts: [{ functionCall: { name, args } }] });
  if (phase === "stuck") {
    assert.ok(++rejected <= 3);
    return call("run_python", { intent: "edit_active", code: "print(1234)" });
  }
  if (phase === "edit") {
    const last = body.contents.at(-1).parts[0].functionResponse?.response;
    const path = "main.py";
    switch (editStep++) {
      case 0:
        assert.ok(body.contents.at(-1).parts.some(p => p.text?.includes(path)));
        assert.ok(body.contents.some(c => c.parts.some(p => p.text?.includes(editQuestion))));
        assert.ok(body.contents.some(c => c.parts.some(p => p.text?.includes("No workspace files changed."))));
        return call("list_files", { intent: "edit_active" });
      case 1:
        assert.equal(last.active, path);
        assert.ok(!names.includes("run_python") && !names.includes("run_file"));
        return call("read_file", { path });
      case 2:
        assert.equal(last.content, await read(path));
        assert.ok(last.revision);
        assert.ok(!names.includes("run_file"));
        return call("write_file", { path, revision: last.revision, content: newExample });
      case 3:
        assert.equal(last.path, path);
        assert.equal(await read(path), newExample);
        assert.ok(names.includes("run_file"));
        return call("run_file", { path });
      case 4:
        assert.equal(last.ok, true, last.error);
        assert.ok(last.output.includes(editOutput), last.output);
        return reply({ role: "model", parts: [{ text: "Edited main.py" }] });
      default:
        assert.fail("Unexpected request after editing main.py");
    }
  }
  if (step < calls.length) assert.ok(names.includes(calls[step][0]), "Missing expected tool");
  if (phase === "cancel") {
    assert.equal(++cancelledRequests, 1);
    paused.resolve();
    await resume.promise;
    // A cancelled fetch may have already disconnected.
    await reply(unexpectedWrite).catch(() => {});
    finished.resolve();
    return;
  }
  if (step) assertToolResult(body);
  else assert.ok(body.contents.at(-1).parts.some(part => part.text?.includes(question)));
  if (step === calls.length) {
    step++;
    return reply({ role: "model", parts: [{ text: expected + ". See the chart in Plots." }] });
  }
  const [name, args] = calls[step++];
  lastModel = { role: "model", parts: [{
    functionCall: { name, args, id: "tool-" + step },
    thoughtSignature: Buffer.from("unsigned-test-data-" + step).toString("base64"),
  }] };
  return reply(lastModel);
}

await page.route("**/*", async route => {
  try {
    const req = route.request();
    const url = new URL(req.url());
    assert.ok(!req.url().includes(key));
    if (url.origin === "https://generativelanguage.googleapis.com") return await provider(route);
    assert.equal(req.headers()["x-goog-api-key"], undefined);
    if (url.origin !== origin) return await route.abort();
    const match = url.pathname.match(/^\/(ide|_runtime)\/(.*)$/);
    if (!match) return await route.fulfill({ status: 404 });
    const folder = match[1] === "ide" ? join(site, "ide") : runtime;
    const name = resolve(folder, decodeURIComponent(match[2]) || "index.html");
    assert.ok(name.startsWith(folder + "/"));
    const body = await readFile(name).catch(() => null);
    if (!body) return await route.fulfill({ status: 404 });
    return await route.fulfill({ body, contentType: mime[extname(name)] ?? "application/octet-stream" });
  } catch (error) {
    errors.reject(error);
    await route.abort().catch(() => {});
  }
});

async function check() {
  await page.goto(origin + "/ide/");
  await $("#app:not(.loading) #python-status.python-ready").waitFor({ timeout: 90000 });
  await $("#assistant-toggle").click();
  assert.equal(await agent.isChecked(), false);
  await prompt.fill("What would be a good axis label?");
  await send.click();
  await $(".chat-setup input[type=password]").fill(key);
  const response = page.waitForResponse(r => r.url().startsWith("https://generativelanguage.googleapis.com/")
    && r.request().method() === "POST");
  await $(".chat-setup .input-primary").click();
  await response;
  assert.equal(chatRequests, 1);
  await send.filter({ hasText: "Send" }).waitFor();
  assert.equal(await read("unexpected.py"), null);
  await agent.check();
  await prompt.fill(question);
  phase = "agent";
  await send.click();
  await page.locator(".chat-message.assistant").filter({ hasText: expected }).waitFor({ timeout: 90000 });
  assert.equal(step, calls.length + 1);
  assert.ok(await $(".chat-tool").count() > 0);
  assert.equal(await read(path), source.replace(before, after));
  assert.equal(await read("research/summary.txt"), expected);
  assert.equal(await $("#plots .plot-card").count(), 1);
  assert.ok((await $("#console").textContent()).includes(expected));
  assert.ok(!(await $("#assistant").textContent()).includes(key));
  if (process.env.SHOTS) await page.screenshot({ path: join(process.env.SHOTS, "cropy-agent.png") });

  // Reproduce a model that tries to solve an edit with temporary Python cells.
  await $('#tree [data-path="main.py"]').click();
  const original = await read("main.py");
  assert.ok(original && original !== newExample);
  phase = "stuck";
  await prompt.fill(editQuestion);
  await send.click();
  await $(".chat-saved").filter({ hasText: "No workspace files changed." }).waitFor();
  assert.equal(rejected, 3);
  assert.equal(await read("main.py"), original);
  assert.ok(!(await $("#console").textContent()).includes("cropy-cell.py"));

  // A one-character follow-up still has the original task and target.
  phase = "edit";
  await prompt.fill("?");
  await send.click();
  await $(".chat-message.assistant").filter({ hasText: "Edited main.py" }).waitFor({ timeout: 90000 });
  assert.equal(editStep, 5);
  await $('.chat-saved button[title="Open research/summary.txt"]').click();
  await $('.chat-saved button[title="Open main.py"]').click();
  assert.equal(await page.evaluate(() => monaco.editor.getModels()
    .find(m => m.uri.path === "/main.py").getValue()), newExample);
  assert.ok((await $("#console").textContent()).includes(editOutput));
  assert.equal(await read("main.py"), newExample);
  if (process.env.SHOTS) await page.screenshot({ path: join(process.env.SHOTS, "cropy-edit.png") });

  phase = "cancel";
  await prompt.fill("One more iteration, please.");
  await send.click();
  await paused.promise;
  await send.filter({ hasText: "Stop" }).click();
  resume.resolve();
  await finished.promise;
  await send.filter({ hasText: "Send" }).waitFor();
  assert.equal(await read("unexpected.py"), null);
  assert.equal(await page.evaluate(secret => JSON.stringify(localStorage).includes(secret), key), false);
  await page.reload();
  await $("#app:not(.loading)").waitFor();
  await $("#assistant-toggle").click();
  assert.equal(await agent.isChecked(), false);
  assert.equal(await read(path), source.replace(before, after));
  assert.equal(await read("unexpected.py"), null);
  assert.equal(await read("main.py"), newExample);
  console.log("PASS Chat isolation, signed tools, Pyodide error correction, wheat yield, chart, table, blocked cells, follow-up, saved edit, reload and cancellation.");
}
const timeout = setTimeout(() => errors.reject(new Error("Agent browser test timed out")), 160000);
try {
  await Promise.race([check(), errors.promise]);
} catch (error) {
  console.error("Cropy phase", phase, "step", step, (await $("#assistant").innerText({ timeout: 1500 }).catch(() => "")).slice(-900));
  throw error;
} finally {
  clearTimeout(timeout);
  resume.resolve();
  await browser.close();
}
