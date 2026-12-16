import assert from "node:assert/strict";
import test from "node:test";
import { askGemini, sessionKeys, MODEL } from "./ide/gemini.js";

const question = { messages: [{ role: "user", text: "Describe this file." }] };

function answer(output = { text: "An experiment." }) {
  const parts = [{ text: "private", thought: true }, { text: JSON.stringify(output) }];
  return Response.json({ candidates: [{ content: { parts } }] });
}

test("send only the selected context to the fixed model, without tools or credentials in URLs", async t => {
  const network = t.mock.method(globalThis, "fetch", async () => answer());
  const payload = {
    messages: [...question.messages, { role: "assistant", text: "Which?" }, ...question.messages],
    context: { name: "active.py", kind: "python", text: "print(0)", references: [{ name: "a", text: "field" }] },
    tools: ["malicious"], endpoint: "https://attacker.example",
  };
  assert.deepEqual(await askGemini("fake-key", payload), { text: "An experiment." });
  const [endpoint, options] = network.mock.calls[0].arguments;
  assert.equal(endpoint, `https://generativelanguage.googleapis.com/v1beta/models/${MODEL}:generateContent`);
  assert.equal(options.headers["x-goog-api-key"], "fake-key");
  assert.equal(options.redirect, "manual");
  assert.doesNotMatch(options.body, /fake-key|malicious|attacker/);
  const body = JSON.parse(options.body);
  assert.match(body.systemInstruction.parts[0].text, /You are Cropy, the cropsimpy assistant/);
  assert.deepEqual(body.contents.map(c => c.role), ["user", "model", "user"]);
  assert.deepEqual(JSON.parse(body.contents.at(-1).parts[0].text.split("\n")[1]), payload.context);
  assert.equal(body.generationConfig.responseMimeType, "application/json");
});

test("validate message, reference and combined excerpt limits before contacting Gemini", async t => {
  const network = t.mock.method(globalThis, "fetch", async () => answer());
  for (const payload of [
    { messages: [] }, { messages: [{ role: "model", text: "bad" }] },
    { messages: [{ role: "user", text: "x".repeat(4001) }] },
    { ...question, context: { name: "file", text: "x".repeat(24001) } },
    { ...question, context: { references: [{}, {}, {}] } },
    { ...question, context: { name: "a", text: "x".repeat(24000), references: [{ name: "file", text: "1" }] } },
  ]) {
    await assert.rejects(askGemini("fake-key", payload), { status: 422 });
  }
  await assert.rejects(askGemini("key", question, AbortSignal.abort()), { name: "AbortError" });
  assert.equal(network.mock.callCount(), 0);
});

test("try every distinct personal key on transient 429 and retain the working key", async t => {
  const used = [];
  t.mock.method(globalThis, "fetch", async (_, options) => {
    used.push(options.headers["x-goog-api-key"]);
    return used.length > 3 ? answer() : Response.json({}, { status: 429 });
  });
  const pool = sessionKeys();
  assert.equal(pool.available, false);
  pool.set("first\r\nsecond\nsecond\nthird\n fourth ");
  await pool.ask(question);
  await pool.ask(question);
  assert.deepEqual(used, ["first", "second", "third", "fourth", "fourth"]);
  pool.set("");
  assert.equal(pool.available, false);
});

test("stop after one pass when all keys have a cooldown", async t => {
  const calls = t.mock.method(globalThis, "fetch", async () => Response.json({}, { status: 429 }));
  const pool = sessionKeys();
  pool.set("a\nb");
  await assert.rejects(pool.ask(question), { status: 429 });
  await assert.rejects(pool.ask(question), { status: 429 });
  assert.equal(calls.mock.callCount(), 2);
});

test("stop on daily quotas and other errors without exposing upstream details", async t => {
  const responses = [
    [Response.json({ error: { details: [{ quotaId: "PerDayPerProject-key1" }] } }, { status: 429 }), 429],
    [Response.json({ error: "key1" }, { status: 403 }), 403], [new Response("key1", { status: 500 }), 502],
    [Response.json({ promptFeedback: { blockReason: "SAFETY" } }), 422], [null, 503],
  ];
  let i = 0;
  const network = t.mock.method(globalThis, "fetch", async () => {
    const [response] = responses[i++];
    if (!response) throw new Error("key1");
    return response;
  });
  for (const [, status] of responses) {
    await assert.rejects(askGemini("key1", question), error =>
      error.status === status && !error.message.includes("key1"));
  }
  assert.equal(network.mock.callCount(), responses.length);
});

test("allow one exact active-file edit, reject references, oversized and ambiguous edits", async t => {
  let edit;
  t.mock.method(globalThis, "fetch", async () => answer({ text: "Review this.", edit }));
  const context = { name: "x.py", kind: "python", text: "a=0\nb=0", references: [{ name: "read.py", text: "a=0" }] };
  const payload = { ...question, context };
  const ask = () => askGemini("personal", payload);
  edit = { path: "x.py", before: "a=0", after: "a=1" };
  assert.deepEqual((await ask()).edit, edit);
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

test("form edits keep the field name and one scalar property", async t => {
  const context = { name: "x.sol", kind: "soil form", text: '{\n  "slb": 20,\n  "slll": 0.1\n}' };
  const edit = { path: context.name, before: '"slb": 20', after: '"slb": 25' };
  t.mock.method(globalThis, "fetch", async () => answer({ text: "Deeper layer.", edit }));
  const ask = () => askGemini("personal", { ...question, context });
  assert.deepEqual((await ask()).edit, edit);
  for (const value of ['"renamed": 25', '"slb": 25,\n  "new": 42', '"slb": 25, "new": 42']) {
    edit.after = value;
    assert.equal((await ask()).edit, undefined);
  }
});

test("preview mode needs no setup, prefers a saved personal key and reverts on forget", async t => {
  const used = [];
  t.mock.method(globalThis, "fetch", async (_, options) => {
    used.push(options.headers["x-goog-api-key"]);
    return answer();
  });
  const pool = sessionKeys([" shared ", "", "shared"]);
  assert.ok(pool.available);
  await pool.ask(question);
  pool.set("personal");
  await pool.ask(question);
  pool.set("");
  await pool.ask(question);
  assert.deepEqual(used, ["shared", "personal", "shared"]);
});

test("try each distinct preview credential once, including rejected keys and unavailable projects", async t => {
  const used = [];
  t.mock.method(globalThis, "fetch", async (_, options) => {
    const key = options.headers["x-goog-api-key"];
    used.push(key);
    if (key === "disabled") return Response.json({ error: "invalid API key" }, { status: 400 });
    if (key === "denied") return Response.json({}, { status: 403 });
    if (key === "daily") return Response.json({ error: { message: "daily quota" } }, { status: 429 });
    if (key === "busy") return Response.json({}, { status: 429 });
    return answer();
  });
  const defaults = ["disabled", "denied", "daily", "busy"];
  const pool = sessionKeys([...defaults, "busy", "working"]);
  await pool.ask(question);
  await pool.ask(question);
  assert.deepEqual(used, [...defaults, "working", "working"]);
  used.length = 0;
  const none = sessionKeys(defaults);
  await assert.rejects(none.ask(question), { status: 429 });
  await assert.rejects(none.ask(question), { status: 429 });
  assert.deepEqual(used, defaults);
});

test("validation and service errors do not consume other credentials", async t => {
  const net = t.mock.method(globalThis, "fetch", async () => new Response("", { status: 503 }));
  const pool = sessionKeys(["a", "b"]);
  await assert.rejects(pool.ask({ messages: [] }), { status: 422 });
  assert.equal(net.mock.callCount(), 0);
  await assert.rejects(pool.ask(question), { status: 502 });
  assert.equal(net.mock.callCount(), 1);
});

const pixel = {
  mimeType: "image/png",
  data: "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=",
};

test("send image parts alongside the current question and selected context only", async t => {
  const network = t.mock.method(globalThis, "fetch", async () => answer());
  const context = { name: "weather.WTH", kind: "text", text: "SITE", references: [] };
  const messages = [{ role: "user", text: "Help", images: [pixel] },
    { role: "assistant", text: "Show me." }, { role: "user", text: "Compare these." }];
  await askGemini("test", { messages, context, images: [{ ...pixel, fileUri: "https://invalid.example" }, pixel] });
  await askGemini("test", { messages });
  const [first, second] = network.mock.calls.map(c => JSON.parse(c.arguments[1].body));
  assert.deepEqual(first.contents[0].parts, [{ text: "Help" }]);
  const parts = first.contents.at(-1).parts;
  assert.deepEqual(parts.slice(0, 2), [{ inlineData: pixel }, { inlineData: pixel }]);
  assert.equal(JSON.parse(parts[2].text.split("\n")[1]).name, context.name);
  assert.equal(parts[3].text, "Compare these.");
  assert.doesNotMatch(JSON.stringify(second), /inlineData/);
});

test("reject invalid or oversized inline images before contacting Gemini", async t => {
  const network = t.mock.method(globalThis, "fetch", async () => answer());
  for (const images of [
    pixel, [null], [pixel, pixel, pixel, pixel], [{ ...pixel, mimeType: "image/svg+xml" }],
    [{ ...pixel, data: "https://invalid.example/" }], [{ ...pixel, data: pixel.data + "    " }],
    [{ ...pixel, data: "iVBORw0KGgoA" + "A".repeat(2 * 1024 * 1024) }],
  ]) await assert.rejects(askGemini("test", { ...question, images }), { status: 422 });
  assert.equal(network.mock.callCount(), 0);
});
