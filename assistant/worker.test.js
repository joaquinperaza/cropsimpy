import assert from "node:assert/strict";
import test from "node:test";
import { askGemini, MODEL } from "../website/ide/gemini.js";
import { createWorker } from "./worker.js";

const origin = "https://cropsimpy.agronomia.uy";
const question = { messages: [{ role: "user", text: "Describe this file." }] };
const ok = { limit: async () => ({ success: true }) };
const denied = { limit: async () => ({ success: false }) };
const environment = { GEMINI_APIKEYS: " key1\r\nkey1\n \n key2 \n", CLIENT_LIMIT: ok, UPSTREAM_LIMIT: ok };
function post(worker, { path = "/chat", method = "POST", country = "UY", headers, payload = question,
  body = JSON.stringify(payload), env } = {}) {
  const request = new Request("https://test.example" + path, {
    method,
    headers: { Origin: origin, "Content-Type": "application/json", "CF-Connecting-IP": "192.0.2.1", ...headers },
    body: method === "POST" ? body : undefined,
  });
  request.cf = { country };
  return worker.fetch(request, { ...environment, ...env });
}

function answer(output = { text: "An experiment." }) {
  const parts = [{ text: "private", thought: true }, { text: JSON.stringify(output) }];
  return Response.json({ candidates: [{ content: { parts } }] });
}

test("restrict origins, methods, media types, free regions and request sizes before any network call", async t => {
  const network = t.mock.method(globalThis, "fetch", async () => answer());
  const worker = createWorker();
  for (const client of [origin, "app://cropsimpy"]) {
    const response = await post(worker, { method: "OPTIONS", headers: { Origin: client } });
    assert.equal(response.status, 204);
    assert.equal(response.headers.get("Access-Control-Allow-Origin"), client);
    assert.equal(response.headers.get("Access-Control-Allow-Methods"), "POST");
  }
  const evil = await post(worker, { headers: { Origin: origin + ".attacker.org" } });
  assert.equal(evil.status, 403);
  assert.equal(evil.headers.has("Access-Control-Allow-Origin"), false);
  const cases = [
    [{ path: "/other" }, 404], [{ method: "GET" }, 405], [{ country: "GB" }, 403],
    [{ country: "ES" }, 403], [{ country: "XX" }, 403], [{ headers: { "Content-Type": "text/plain" } }, 415],
    [{ env: { GEMINI_APIKEYS: " \n " } }, 503], [{ env: { CLIENT_LIMIT: denied } }, 429],
    [{ env: { UPSTREAM_LIMIT: denied } }, 429], [{ env: { CLIENT_LIMIT: undefined } }, 503],
    [{ body: "x".repeat(192 * 1024 + 1) }, 413], [{ headers: { "Content-Length": "999999" } }, 413],
    [{ body: "{" }, 400], [{ payload: { messages: [] } }, 400],
    [{ payload: { messages: [{ role: "model", text: "bad" }] } }, 400],
    [{ payload: { messages: [{ role: "user", text: "x".repeat(4001) }] } }, 400],
    [{ payload: { ...question, context: { name: "file", text: "x".repeat(24001) } } }, 400],
    [{ payload: { ...question, context: { references: [{}, {}, {}] } } }, 400],
    [{ payload: { ...question, context: { name: "a", text: "x".repeat(24000),
      references: [{ name: "file", text: "1" }] } } }, 400],
  ];
  for (const [options, status] of cases) {
    assert.equal((await post(worker, options)).status, status);
  }
  assert.equal(network.mock.callCount(), 0);
});

test("spend one request on the fixed model, with selected context and no client tools", async t => {
  const network = t.mock.method(globalThis, "fetch", async () => answer());
  const payload = {
    messages: [...question.messages, { role: "assistant", text: "Which?" }, ...question.messages],
    context: { name: "active.py", kind: "python", text: "print(0)", references: [{ name: "a", text: "field" }] },
    tools: ["malicious"], endpoint: "https://attacker.example",
  };
  const response = await post(createWorker(), { payload, headers: { Origin: "app://cropsimpy" } });
  assert.equal(response.headers.get("Cache-Control"), "no-store");
  assert.deepEqual(await response.json(), { text: "An experiment." });
  const [endpoint, options] = network.mock.calls[0].arguments;
  assert.equal(endpoint, `https://generativelanguage.googleapis.com/v1beta/models/${MODEL}:generateContent`);
  assert.equal(options.headers["x-goog-api-key"], "key1");
  assert.equal(options.redirect, "manual");
  assert.doesNotMatch(options.body, /key1|malicious|attacker/);
  const body = JSON.parse(options.body);
  assert.match(body.systemInstruction.parts[0].text, /You are Cropy/);
  assert.deepEqual(body.contents.map(c => c.role), ["user", "model", "user"]);
  assert.deepEqual(JSON.parse(body.contents.at(-1).parts[0].text.split("\n")[1]), payload.context);
  assert.equal(body.generationConfig.responseMimeType, "application/json");
});

test("one transient 429 fails over to a distinct key and skips the cooling key", async t => {
  const calls = [];
  t.mock.method(globalThis, "fetch", async (_, options) => {
    calls.push(options.headers["x-goog-api-key"]);
    return calls.length === 1 ? Response.json({}, { status: 429 }) : answer();
  });
  const worker = createWorker();
  assert.equal((await post(worker)).status, 200);
  assert.equal((await post(worker)).status, 200);
  assert.deepEqual(calls, ["key1", "key2", "key2"]);
});

test("preserve Retry-After, deduplicate keys, bound attempts and avoid retry loops", async t => {
  const network = t.mock.method(globalThis, "fetch", async () => Response.json(
    { error: { details: [{ retryDelay: "34.1s" }] } }, { status: 429, headers: { "Retry-After": "21" } },
  ));
  const worker = createWorker();
  for (let i = 0; i < 2; i++) {
    const response = await post(worker);
    assert.equal(response.status, 429);
    assert.ok(Number(response.headers.get("Retry-After")) >= 34);
  }
  assert.equal(network.mock.callCount(), 2);
  await post(createWorker(), { env: { GEMINI_APIKEYS: "a\nb\nc\nd" } });
  assert.equal(network.mock.callCount(), 5);
});

test("stop on daily quotas, all other failures, blocked replies or network errors and redact details", async t => {
  const responses = [
    [Response.json({ error: { details: [{ quotaId: "PerDayPerProject-key1" }] } }, { status: 429 }), 429],
    [Response.json({ error: "key1" }, { status: 403 }), 502], [new Response("key1", { status: 500 }), 502],
    [Response.json({ promptFeedback: { blockReason: "SAFETY" } }), 422], [null, 503],
  ];
  let i = 0;
  const network = t.mock.method(globalThis, "fetch", async () => {
    const [response] = responses[i++];
    if (!response) throw new Error("key1");
    return response;
  });
  for (const [, status] of responses) {
    const response = await post(createWorker());
    assert.equal(response.status, status);
    assert.doesNotMatch(await response.text(), /key1/);
  }
  assert.equal(network.mock.callCount(), responses.length);
});

test("allow one exact active-file edit, reject references, oversized and ambiguous edits", async t => {
  let edit;
  t.mock.method(globalThis, "fetch", async () => answer({ text: "Review this.", edit }));
  const context = { name: "x.py", kind: "python", text: "a=0\nb=0", references: [{ name: "read.py", text: "a=0" }] };
  const payload = { ...question, context };
  edit = { path: "x.py", before: "a=0", after: "a=1" };
  assert.deepEqual((await (await post(createWorker(), { payload })).json()).edit, edit);
  const ask = () => askGemini("personal", payload);
  for (const change of [{ path: "read.py" }, { before: "0" }, { before: "absent" },
    { before: "" }, { after: "x".repeat(3001) }]) {
    edit = { path: "x.py", before: "a=0", after: "a=1", ...change };
    assert.deepEqual(await ask(), { text: "Review this." });
  }
  context.text = "";
  edit = { path: "x.py", before: "", after: "print(1)" };
  assert.deepEqual((await ask()).edit, edit);
  payload.context = { name: "", text: "", references: context.references };
  assert.equal((await ask()).edit, undefined);
});

test("form edits keep the field name and one line", async t => {
  const context = { name: "x.sol", kind: "soil form", text: '{\n  "slb": 20,\n  "slll": 0.1\n}' };
  const edit = { path: context.name, before: '"slb": 20', after: '"slb": 25' };
  t.mock.method(globalThis, "fetch", async () => answer({ text: "Deeper layer.", edit }));
  const ask = () => askGemini("personal", { ...question, context });
  assert.deepEqual((await ask()).edit, edit);
  edit.after = '"renamed": 25';
  assert.equal((await ask()).edit, undefined);
  edit.after = '"slb": 25,\n  "new": 42';
  assert.equal((await ask()).edit, undefined);
});
