import test from "node:test";
import assert from "node:assert/strict";
import { qwenEndpoint, qwenSession } from "./ide/qwen.js";
import { createCropyMcp } from "./ide/cropy-mcp.js";
import { runAgent } from "./ide/cropy-agent.js";

const endpoint = "http://127.0.0.1:18766/v1/chat";
const runtime = { ideVersion: "0.0.10", wheel: "cropsimpy-0.0.3-py3-none-any.whl", cropyEndpoint: endpoint };
const payload = { messages: [{ role: "user", text: "Read rainfall for my wheat crop." }] };
const signal = AbortSignal.timeout(5000);

test("private previews require loopback or same-origin HTTPS, never an imported URL", () => {
  assert.equal(qwenEndpoint({}, {}), null);
  assert.equal(qwenEndpoint(runtime, new URL("http://127.0.0.1:18765/ide/")), endpoint);
  assert.equal(qwenEndpoint(runtime, new URL("app://cropsimpy/ide/index.html")), endpoint);
  assert.throws(() => qwenEndpoint(runtime, new URL("https://example.org/ide/")));
  assert.throws(() => qwenEndpoint({ cropyEndpoint: "https://arbitrary.example/v1/chat" },
    new URL("https://example.org/ide/")));
});

test("Hosted Cropy uses real MCP and sends an image only once across continuations", async t => {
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

test("a session pause never rotates a key or falls back to another provider", async t => {
  const f = t.mock.method(globalThis, "fetch", async () => Response.json({ error: "Session paused" },
    { status: 429, headers: { "Retry-After": "3600" } }));
  await assert.rejects(qwenSession(endpoint, runtime).ask(payload, signal),
    { status: 429, retryAfter: 3600, message: "Session paused" });
  assert.equal(f.mock.callCount(), 1);
});

test("old and new gateways show short service errors without losing retry information", async t => {
  const keys = qwenSession(endpoint, runtime);
  const replies = [
    [503, "The GPU is busy. Try again shortly.", "Cropy is busy. Try again shortly."],
    [422, "Cropy reached its GPU time limit. Split this task into smaller steps.",
      "Cropy reached its time limit. Split this task into smaller steps."],
    [422, "Gemma reached its output limit. Split the task into smaller edits.",
      "Cropy reached its output limit. Split the task into smaller edits."],
    [429, "Cropy has reached its quota. Retry in 60 seconds.", "Cropy has reached its quota. Retry in 60 seconds."],
    [503, { details: "upstream diagnostic" }, "Cropy is unavailable. Please retry."],
  ];
  let result;
  const f = t.mock.method(globalThis, "fetch", async () => result);
  for (const [status, error, message] of replies) {
    result = Response.json({ error }, { status, headers: { "Retry-After": "60" } });
    await assert.rejects(keys.ask(payload), { status, message, retryAfter: 60 });
  }
  assert.equal(f.mock.callCount(), replies.length);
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

const publicEndpoint = "https://cropy.agronomia.uy/v1/chat";
const hosted = { ...runtime, cropyEndpoint: publicEndpoint, cropySitekey: "0x" + "A".repeat(22) };
const site = new URL("https://cropsimpy.agronomia.uy/ide/");

test("public Cropy requires the exact IDE origin, gateway and widget sitekey", () => {
  assert.equal(qwenEndpoint(hosted, site), publicEndpoint);
  for (const url of ["https://example.com", "https://cropy.agronomia.uy", "app://cropsimpy", "http://cropsimpy.agronomia.uy"]) {
    assert.throws(() => qwenEndpoint(hosted, new URL(url)));
  }
  for (const cropyEndpoint of [site.origin + "/v1/chat", publicEndpoint + "?x", publicEndpoint + "#secret", publicEndpoint.replace("https", "http")]) {
    assert.throws(() => qwenEndpoint({ ...hosted, cropyEndpoint }, site));
  }
  assert.throws(() => qwenEndpoint({ ...hosted, cropySitekey: "" }, site));
});

function browser(t, solve = options => options.callback("verified"), status) {
  const slot = { append() {}, ownerDocument: { createElement: () => ({ remove() {} }) } };
  const turnstile = { render(_node, options) {
    assert.equal(options.sitekey, hosted.cropySitekey);
    assert.equal(options.action, "cropy");
    solve(options);
    return "id";
  }, remove(id) { assert.equal(id, "id"); } };
  globalThis.window = { turnstile };
  t.after(() => { delete globalThis.window; });
  t.mock.timers.enable({ apis: ["setTimeout", "Date"] });
  return qwenSession(publicEndpoint, hosted, slot, status);
}

test("a public chat is grouped only after the IDE notice and rotates independently of authentication", async t => {
  const keys = browser(t);
  const chats = [];
  t.mock.method(globalThis, "fetch", async (url, options) => {
    if (url.endsWith("/session")) return Response.json({ token: "signed", expires_in: 1800 });
    chats.push(JSON.parse(options.body).chat);
    return Response.json({ text: "ok" });
  });
  await keys.ask(payload);
  keys.newChat();
  await keys.ask(payload);
  await keys.ask(payload);
  keys.newChat();
  await keys.ask(payload);
  const local = qwenSession(endpoint, runtime);
  local.newChat();
  await local.ask(payload);
  assert.equal(chats[0], undefined);
  assert.match(chats[1], /^[0-9a-f]{32}$/);
  assert.equal(chats[1], chats[2]);
  assert.notEqual(chats[1], chats[3]);
  assert.equal(chats[4], undefined);
});

test("anonymous sessions refresh a continuation once, keeping its owner and tool results", async t => {
  const keys = browser(t);
  const requests = [], auth = [];
  let runs = 0;
  const mcp = createCropyMcp({ run_file: () => { runs++; return { ok: true }; } });
  t.mock.method(globalThis, "fetch", async (url, options) => {
    const { Authorization } = options.headers;
    assert.equal(options.credentials, "omit");
    assert.equal(options.redirect, "error");
    if (url === "https://cropy.agronomia.uy/v1/session") {
      auth.push(Authorization);
      assert.deepEqual(JSON.parse(options.body), { token: "verified" });
      return Response.json({ token: "signed." + auth.length, expires_in: 1800 });
    }
    assert.equal(url, publicEndpoint);
    assert.equal(Authorization, "Bearer signed." + auth.length);
    requests.push(options.body);
    if (requests.length === 1) return Response.json({ continuation: "nonce", calls: [
      { id: "a", name: "run_file", args: { intent: "run", path: "main.py" } }] });
    if (requests.length === 2) return Response.json({}, { status: 401 });
    return Response.json({ text: "Done" });
  });
  const result = await runAgent({ keys, mcp, payload, signal: new AbortController().signal });
  assert.equal(result.text, "Done");
  assert.deepEqual(auth, [undefined, "Bearer signed.1"]);
  assert.equal(requests[1], requests[2]);
  assert.equal(runs, 1);
  await keys.ask(payload);
  assert.equal(auth.length, 2);
  t.mock.timers.tick(1800000);
  await keys.ask(payload);
  assert.equal(auth.at(-1), "Bearer signed.2");
  t.mock.timers.tick(3000001);
  await keys.ask(payload);
  assert.deepEqual(auth, [undefined, "Bearer signed.1", "Bearer signed.2", undefined]);
});

test("a second 401 ends the turn without opening a direct provider connection", async t => {
  const keys = browser(t);
  const f = t.mock.method(globalThis, "fetch", async url => url === publicEndpoint ?
    Response.json({}, { status: 401 }) : Response.json({ token: "signed", expires_in: 1800 }));
  await assert.rejects(keys.ask(payload), /verify this session/);
  assert.equal(f.mock.callCount(), 4);
});

test("Stop aborts a pending widget before any request", async t => {
  const controller = new AbortController();
  const keys = browser(t, () => controller.abort());
  const f = t.mock.method(globalThis, "fetch", async () => { throw Error("unexpected fetch"); });
  await assert.rejects(keys.ask(payload, controller.signal), { name: "AbortError" });
  assert.equal(f.mock.callCount(), 0);
});

test("an unsolved widget times out without posting context", async t => {
  const keys = browser(t, options => options["timeout-callback"]());
  const f = t.mock.method(globalThis, "fetch", async () => { throw Error("unexpected fetch"); });
  await assert.rejects(keys.ask(payload), /timed out/);
  assert.equal(f.mock.callCount(), 0);
});

test("one-run approval checks the script, open editor revisions and imported inputs", async () => {
  const { runGuard, reviewPython } = await import("./ide/cropy-run.js");
  const { Workspace } = await import("./ide/workspace.js");
  const workspace = new Workspace(null);
  const source = "print(1)\n";
  const script = { data: new TextEncoder().encode(source) };
  workspace.entries.set("main.py", script);
  workspace.entries.set("weather.WTH", { data: new Uint8Array(20) });
  let version = 0;
  const tabs = [{ path: "main.py", model: {
    getVersionId: () => version, isDisposed: () => false, getValue: () => source,
  } }];
  const guard = () => runGuard(workspace, tabs, "main.py", source);
  const first = guard();
  assert.equal(first(), true);
  assert.equal(runGuard(workspace, tabs, "main.py", "print(2)")(), false);
  version++;
  assert.equal(first(), false);
  const second = guard();
  workspace.entries.set("weather.WTH", { data: new Uint8Array(20) });
  assert.equal(second(), false);
  const third = guard();
  workspace.entries.delete("main.py");
  assert.equal(third(), false);
  await assert.rejects(reviewPython("ab\u202E.py", source, new AbortController().signal), /control characters/);
  await assert.rejects(reviewPython("main.py", source, AbortSignal.abort()), { name: "AbortError" });
});

test("session verification reports the session timeout before sending a user question", async t => {
  const keys = browser(t);
  const message = "More than 10 unrelated questions. This session is paused for 60 min.";
  const request = t.mock.method(globalThis, "fetch", async () => Response.json({ error: message },
    { status: 429, headers: { "Retry-After": "3600" } }));
  await assert.rejects(keys.ask(payload), { status: 429, retryAfter: 3600, message });
  assert.equal(request.mock.callCount(), 1);
  assert.equal(request.mock.calls[0].arguments[0], "https://cropy.agronomia.uy/v1/session");
});

test("Turnstile reports only numeric diagnostics, before any network request", async t => {
  let error = "110200";
  const keys = browser(t, options => { assert.equal(options["error-callback"](error), true); });
  const request = t.mock.method(globalThis, "fetch", async () => { throw Error("unexpected request"); });
  await assert.rejects(keys.ask(payload), {
    message: "Turnstile (110200). Please ask the site owner to authorize cropsimpy.agronomia.uy in the Turnstile widget settings.",
  });
  error = 300010;
  await assert.rejects(keys.ask(payload), /Turnstile verification failed \(300010\)/);
  error = "110200-do-not-display";
  await assert.rejects(keys.ask(payload), { message: "Turnstile verification failed. Reload the IDE and try again." });
  assert.equal(request.mock.callCount(), 0);
});

test("widget render and script failures have separate diagnostics and never print exception text", async t => {
  const keys = browser(t, () => { throw Object.assign(new Error("private"), { code: 123456 }); });
  await assert.rejects(keys.ask(payload), { message: "Turnstile couldn’t open (123456). Reload the IDE and try again." });
  delete window.turnstile;
  globalThis.document = {
    createElement: () => ({ remove() {} }),
    head: { append(script) { queueMicrotask(() => script.onerror()); } },
  };
  t.after(() => { delete globalThis.document; });
  await assert.rejects(keys.ask(payload), /Couldn’t load Turnstile/);
});

test("session errors identify network, HTTP and response stages without disclosing data", async t => {
  const keys = browser(t);
  let status = 0;
  const request = t.mock.method(globalThis, "fetch", async url => {
    assert.equal(url, "https://cropy.agronomia.uy/v1/session");
    if (!status) throw Error("private");
    return new Response("private", { status });
  });
  await assert.rejects(keys.ask(payload), { message: "Couldn’t reach Cropy for verification. Check your connection and try again." });
  status = 403;
  await assert.rejects(keys.ask(payload), { status, message: "Cropy rejected verification (HTTP 403). Try again later." });
  status = 503;
  await assert.rejects(keys.ask(payload), { status, message: "Cropy verification is unavailable (HTTP 503). Try again later." });
  status = 200;
  await assert.rejects(keys.ask(payload), { message: "Cropy returned an invalid session. Reload the IDE and try again." });
  assert.equal(request.mock.callCount(), 4);
});

const queueURL = "https://cropy.agronomia.uy/v1/queue";
const flushQueue = () => new Promise(resolve => setImmediate(resolve));

function queueBrowser(t, poll, chat, status = { textContent: "Asking Cropy…" }) {
  const keys = browser(t, undefined, status);
  const requests = [];
  t.mock.method(globalThis, "fetch", async (url, options) => {
    requests.push({ url, options });
    if (url === publicEndpoint) return chat(options);
    if (url === queueURL) return poll(options);
    return Response.json({ token: "signed", expires_in: 1800 });
  });
  const tick = async ms => { t.mock.timers.tick(ms); await flushQueue(); };
  return { keys, status, requests, tick };
}

test("a public chat shows queue position, next and processing without sending user data again", async t => {
  const done = Promise.withResolvers();
  const positions = [null, 3, 1, 0];
  const { keys, status, requests, tick } = queueBrowser(t, () =>
    Response.json({ position: positions.shift() }), () => done.promise);
  const answer = keys.ask(payload);
  await flushQueue();
  await tick(999);
  assert.equal(requests.length, 2);
  await tick(1);
  assert.equal(status.textContent, "Asking Cropy…");
  await tick(2500);
  assert.equal(status.textContent, "In queue · #3");
  await tick(2500);
  assert.equal(status.textContent, "In queue · #1 (next)");
  await tick(2500);
  assert.equal(status.textContent, "Processing…");
  await tick(10000);
  assert.equal(requests.length, 6);
  for (const { url, options } of requests.slice(2)) {
    assert.equal(url, queueURL);
    assert.equal(options.method, "POST");
    assert.equal(options.body, "{}");
    assert.equal(options.headers.Authorization, "Bearer signed");
    assert.equal(options.redirect, "error");
    assert.equal(options.credentials, "omit");
    assert.equal(options.cache, "no-store");
  }
  done.resolve(Response.json({ text: "Done" }));
  assert.equal((await answer).text, "Done");
  assert.equal(status.textContent, "Asking Cropy…");
  await tick(10000);
  assert.equal(requests.length, 6);
});

test("only one poll runs at once and Stop cancels it without overwriting the next task", async t => {
  const controller = new AbortController();
  const slow = Promise.withResolvers();
  const { keys, status, requests, tick } = queueBrowser(t, () => slow.promise, ({ signal }) =>
    new Promise((_, reject) => signal.addEventListener("abort", () => reject(signal.reason))));
  const answer = keys.ask(payload, controller.signal);
  await flushQueue();
  await tick(1000);
  await tick(3500);
  assert.equal(requests.length, 3);
  controller.abort();
  assert.ok(requests[2].options.signal.aborted);
  await assert.rejects(answer, { name: "AbortError" });
  status.textContent = "A new task";
  slow.resolve(Response.json({ position: 4 }));
  await flushQueue();
  await tick(10000);
  assert.equal(status.textContent, "A new task");
  assert.equal(requests.length, 3);
});

test("a failed queue check never challenges the browser or retries the chat", async t => {
  const done = Promise.withResolvers();
  const { keys, status, requests, tick } = queueBrowser(t, () => Response.json({}, { status: 401 }), () => done.promise);
  const answer = keys.ask(payload);
  await flushQueue();
  await tick(1000);
  await tick(5000);
  assert.equal(status.textContent, "Asking Cropy…");
  assert.equal(requests.length, 3);
  done.resolve(Response.json({ text: "OK" }));
  assert.equal((await answer).text, "OK");
});

test("each Agent attempt restores the previous status on retry and error", async t => {
  const attempts = [Promise.withResolvers(), Promise.withResolvers()];
  let n = 0;
  const { keys, status, requests, tick } = queueBrowser(t, () => Response.json({ position: 2 }),
    () => attempts[n++].promise, { textContent: "Checking the script" });
  const task = keys.generate({ contents: [{ role: "user", parts: [{ text: "Read the file." }] }] });
  await flushQueue();
  await tick(1000);
  assert.equal(status.textContent, "In queue · #2");
  attempts[0].resolve(Response.json({}, { status: 401 }));
  await flushQueue();
  assert.equal(status.textContent, "Checking the script");
  await tick(1000);
  assert.equal(status.textContent, "In queue · #2");
  attempts[1].reject(new Error("offline"));
  await assert.rejects(task, /Could not reach Cropy/);
  assert.equal(status.textContent, "Checking the script");
  await tick(10000);
  assert.equal(requests.filter(r => r.url === queueURL).length, 2);
});
