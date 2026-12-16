import test from "node:test";
import assert from "node:assert/strict";
import { qwenEndpoint, qwenSession } from "./ide/qwen.js";
import { createCropyMcp } from "./ide/cropy-mcp.js";
import { runAgent } from "./ide/cropy-agent.js";

const endpoint = "http://127.0.0.1:18766/v1/chat";
const runtime = { ideVersion: "0.0.10", wheel: "cropsimpy-0.0.3-py3-none-any.whl", cropyEndpoint: endpoint };
const payload = { messages: [{ role: "user", text: "Read rainfall for my wheat crop." }] };
const signal = AbortSignal.timeout(5000);

test("only local preview or same-origin HTTPS may opt in, never an imported URL", () => {
  assert.equal(qwenEndpoint({}, {}), null);
  assert.equal(qwenEndpoint(runtime, new URL("http://127.0.0.1:18765/ide/")), endpoint);
  assert.equal(qwenEndpoint(runtime, new URL("app://cropsimpy/ide/index.html")), endpoint);
  assert.throws(() => qwenEndpoint(runtime, new URL("https://example.org/ide/")));
  assert.throws(() => qwenEndpoint({ cropyEndpoint: "https://arbitrary.example/v1/chat" },
    new URL("https://example.org/ide/")));
});

test("Qwen uses real MCP and sends an image only once across continuations", async t => {
  const requests = [];
  t.mock.method(globalThis, "fetch", async (url, options) => {
    assert.equal(url, endpoint);
    assert.equal(options.credentials, "omit");
    assert.equal(options.redirect, "error");
    assert.deepEqual(Object.keys(options.headers), ["Content-Type"]);
    const body = JSON.parse(options.body);
    requests.push(body);
    if (!body.continuation) return Response.json({
      continuation: "nonce", calls: [{ id: "a", name: "list_files", args: { intent: "inspect" } }],
    });
    return Response.json({ text: "Found a station" });
  });
  const mcp = createCropyMcp({ list_files: () => ({ files: ["weather.WTH"] }) });
  const images = [{ mimeType: "image/png", data: "iVBORw0KGgo=" }];
  const result = await runAgent({ keys: qwenSession(endpoint, runtime), mcp, signal, payload: { ...payload, images } });
  assert.equal(result.text, "Found a station");
  assert.deepEqual(requests[0].images, images);
  assert.equal(requests[0].rules, undefined);
  assert.ok(requests[0].tools.includes("read_file"));
  assert.ok(requests[0].tools.every(t => typeof t === "string"));
  assert.equal(requests[0].question, payload.messages[0].text);
  assert.deepEqual(Object.keys(requests[1]).sort(), ["continuation", "results", "tools"]);
  assert.equal(requests[1].results[0].response.files[0], "weather.WTH");
  assert.equal(requests[1].results[0].id, "a");
  assert.equal(requests.length, 2);
});

test("plain chat stays inert, valid proposals keep the existing review checks", async t => {
  const keys = qwenSession(endpoint, runtime);
  const reply = text => Response.json({ text });
  const edit = { path: "w.py", before: "n=1", after: "n=3" };
  const context = { name: "w.py", kind: "python", text: "n=1" };
  const f = t.mock.method(globalThis, "fetch", async () => reply("Weather.from_json(path)"));
  assert.deepEqual(await keys.ask(payload, signal), { text: "Weather.from_json(path)" });
  f.mock.mockImplementation(async () => reply(JSON.stringify({ text: "Use 3", edit })));
  assert.deepEqual(await keys.ask({ ...payload, context }, signal), { text: "Use 3", edit });
  assert.deepEqual(await keys.ask(payload, signal), { text: "Use 3" });
  f.mock.mockImplementation(async () => reply('{"text":"truncated'));
  await assert.rejects(keys.ask(payload, signal), /incomplete/);
});

test("busy inference accepts the same results without rerunning an IDE tool", async t => {
  const body = [];
  const keys = qwenSession(endpoint, runtime);
  let runs = 0;
  const mcp = createCropyMcp({ run_file: () => { runs++; return { ok: true }; } });
  t.mock.method(globalThis, "fetch", async (_url, request) => {
    body.push(request.body);
    if (body.length === 1) return Response.json({ continuation: "nonce",
      calls: [{ id: "a", name: "run_file", args: { intent: "run", path: "main.py" } }] });
    if (body.length === 2) return Response.json({ error: "Busy" }, { status: 503, headers: { "Retry-After": "0.25" } });
    return Response.json({ text: "Done" });
  });
  const result = await runAgent({ keys, mcp, payload, signal });
  assert.equal(result.text, "Done");
  assert.equal(body[1], body[2]);
  assert.equal(runs, 1);
});

test("a ban never rotates a key or falls back to another provider", async t => {
  const f = t.mock.method(globalThis, "fetch", async () => Response.json({ error: "IP blocked" },
    { status: 429, headers: { "Retry-After": "3600" } }));
  await assert.rejects(qwenSession(endpoint, runtime).ask(payload, signal),
    { status: 429, retryAfter: 3600, message: "IP blocked" });
  assert.equal(f.mock.callCount(), 1);
});

test("local budget supports longer tasks but cuts repeated lookups short", async () => {
  let n = 0;
  const mcp = createCropyMcp({ list_files: args => ({ offset: args.offset }) });
  const keys = { qwen: true, async generate() {
    return { parts: [n === 25 ? { text: "done" } :
      { functionCall: { name: "list_files", args: { intent: "inspect", offset: n++ } } }] };
  } };
  assert.equal((await runAgent({ keys, mcp, payload, signal })).text, "done");
  keys.generate = async () => ({ parts: [{ functionCall: { name: "list_files", args: { intent: "inspect" } } }] });
  await assert.rejects(runAgent({ keys, mcp, payload, signal }), /same lookup/);
});
