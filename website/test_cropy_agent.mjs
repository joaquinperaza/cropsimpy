// Exercise real JSON-RPC dispatch and Gemini serialization without models, keys or network.
import assert from "node:assert/strict";
import test from "node:test";
import { runAgent } from "./ide/cropy-agent.js";
import { createCropyMcp } from "./ide/cropy-mcp.js";
import { MODEL, sessionKeys } from "./ide/gemini.js";

const payload = {
  messages: [
    { role: "user", text: "What can you edit?" },
    { role: "assistant", text: "Workspace files." },
    { role: "user", text: "Leé dos entradas y comparalas." },
  ],
};

const call = (id, name, args) => ({ functionCall: { id, name, args } });
const answer = (...parts) => Response.json({
  candidates: [{ finishReason: "STOP", content: { role: "model", parts } }],
});
const responses = request => request.contents.at(-1).parts.map(part => part.functionResponse);

function harness(t, handlers, respond) {
  const mcp = createCropyMcp(handlers);
  const keys = sessionKeys();
  keys.set("test-key-one\ntest-key-two");
  const requests = [], used = [];
  const fetch = t.mock.method(globalThis, "fetch", async (_, options) => {
    requests.push(JSON.parse(options.body));
    used.push(options.headers["x-goog-api-key"]);
    if (requests.length > 24) return new Response("", { status: 500 });
    return respond(requests.length);
  });
  const run = (options = {}) => runAgent({
    mcp, keys, payload, signal: new AbortController().signal, ...options,
  });
  return { mcp, run, requests, used, fetch };
}

test("discovers function declarations from MCP and returns only visible model text", async t => {
  const { mcp, run, fetch, requests } = harness(t, {}, () =>
    answer({ thought: true, text: "private" }, { text: "Aquí está el resultado." }));
  const [tool] = await mcp.list();
  tool.description = "Only this tool is currently available.";
  const list = t.mock.method(mcp, "list", async () => [tool]);
  assert.equal((await run()).text, "Aquí está el resultado.");
  assert.ok(list.mock.callCount() >= 1);
  const [url, options] = fetch.mock.calls[0].arguments;
  assert.equal(url, "https://generativelanguage.googleapis.com/v1beta/models/" + MODEL + ":generateContent");
  assert.equal(options.credentials, "omit");
  assert.doesNotMatch(options.body, /test-key-one|test-key-two/);
  const [request] = requests;
  assert.deepEqual(request.contents.map(c => c.role), ["user", "model", "user"]);
  assert.deepEqual(request.tools.flatMap(t => t.functionDeclarations), [
    { name: tool.name, description: tool.description, parametersJsonSchema: tool.inputSchema },
  ]);
});

test("parallel calls execute in order, preserving signatures, IDs and response roles", async t => {
  const events = [];
  const parts = [
    { ...call("read-a", "read_file", { path: "a.txt" }), thoughtSignature: "AAECAwQ=" },
    call("read-b", "read_file", { path: "b.txt" }),
  ];
  const { run, requests } = harness(t, {
    async read_file({ path }) {
      events.push("start " + path);
      await Promise.resolve();
      events.push("end " + path);
      return { path, content: "input " + path };
    },
  }, n => n === 1 ? answer(...parts) : answer({ text: "Listo." }));
  const updates = [];
  const result = await run({ onTool(name, args) {
    updates.push([name, args.path]);
    return () => updates.push(["finish", args.path]);
  } });
  assert.equal(result.text, "Listo.");
  assert.deepEqual(events, ["start a.txt", "end a.txt", "start b.txt", "end b.txt"]);
  assert.deepEqual(updates, [
    ["read_file", "a.txt"], ["finish", "a.txt"], ["read_file", "b.txt"], ["finish", "b.txt"],
  ]);
  assert.equal(requests.length, 2);
  assert.deepEqual(requests[1].contents.at(-2), { role: "model", parts });
  assert.equal(requests[1].contents.at(-1).role, "user");
  const reply = responses(requests[1]);
  assert.deepEqual(reply.map(r => [r.id, r.name]), [["read-a", "read_file"], ["read-b", "read_file"]]);
  assert.match(JSON.stringify(reply[0].response), /input a\.txt/);
  assert.match(JSON.stringify(reply[1].response), /input b\.txt/);
});

test("a 429 after a file write retries only the failed request", async t => {
  const written = [];
  const args = { path: "notes.txt", content: "run 1" };
  const { run, requests, used } = harness(t, {
    write_file(file) { written.push(file); return { path: file.path }; },
  }, n => {
    if (n === 1) return answer(call("save", "write_file", args));
    if (n === 2) return Response.json({}, { status: 429, headers: { "Retry-After": "30" } });
    return answer({ text: "Saved." });
  });
  assert.equal((await run()).text, "Saved.");
  assert.deepEqual(used, ["test-key-one", "test-key-one", "test-key-two"]);
  assert.deepEqual(written, [args]);
  assert.deepEqual(requests[2], requests[1]);
  assert.equal(responses(requests[2])[0].id, "save");
});

test("cancellation interrupts an active tool and skips the rest of its batch", { timeout: 3000 }, async t => {
  const started = Promise.withResolvers();
  const abort = new AbortController();
  let writes = 0;
  const { run, requests } = harness(t, {
    run_file(_, signal) {
      started.resolve(signal);
      return new Promise(() => {});
    },
    write_file() { writes++; return {}; },
  }, () => answer(call("start", "run_file", { path: "main.py" }),
    call("later", "write_file", { path: "untouched.txt", content: "skip" })));
  const work = run({ signal: abort.signal });
  const running = await started.promise;
  abort.abort();
  await assert.rejects(work, { name: "AbortError" });
  assert.ok(running.aborted);
  assert.equal(writes, 0);
  assert.equal(requests.length, 1);
  await assert.rejects(run({ signal: abort.signal }), { name: "AbortError" });
  assert.equal(requests.length, 1);
});

test("sensitive tool results are withheld from all subsequent model requests", async t => {
  const { run, requests } = harness(t, {
    read_file: () => ({ content: "API_KEY=credential-must-remain-local" }),
  }, n => n === 1 ? answer(call("read", "read_file", { path: "notes.txt" })) : answer({ text: "Omitted." }));
  assert.equal((await run()).text, "Omitted.");
  assert.doesNotMatch(JSON.stringify(requests), /credential-must-remain-local/);
  const [{ response }] = responses(requests[1]);
  assert.equal(response.ok, false);
  assert.ok(response.error);
});

for (const [batch, limit] of [[1, "model rounds"], [4, "tools"]]) {
  test("caps repeated " + limit + " without extra side effects", async t => {
    let count = 0;
    const { run, requests } = harness(t, {
      list_files() { count++; return { files: [] }; },
    }, n => answer(...Array.from({ length: batch }, (_, i) =>
      call("next-" + n + "-" + i, "list_files", { offset: n * batch + i }))));
    await assert.rejects(run(), /limit/i);
    assert.ok(requests.length <= 18);
    assert.ok(count <= 36);
    assert.ok(count >= (batch === 1 ? 17 : 32));
  });
}
