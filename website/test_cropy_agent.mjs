// Exercise real JSON-RPC dispatch and Gemini serialization without models, keys or network.
import assert from "node:assert/strict";
import test from "node:test";
import { agent, agentInstructions, runAgent } from "./ide/cropy-agent.js";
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
  const [fn] = request.tools.flatMap(t => t.functionDeclarations);
  assert.equal(fn.name, tool.name);
  assert.equal(fn.description, tool.description);
  assert.deepEqual(fn.parametersJsonSchema.required, ["intent", ...tool.inputSchema.required]);
  assert.equal(fn.parametersJsonSchema.properties.intent.type, "string");
  assert.deepEqual(fn.parametersJsonSchema.properties.prefix, tool.inputSchema.properties.prefix);
  assert.equal(tool.inputSchema.properties.intent, undefined);
});

test("parallel calls execute in order, preserving signatures, IDs and response roles", async t => {
  const events = [];
  const parts = [
    { ...call("read-a", "read_file", { intent: "inspect", path: "a.txt" }), thoughtSignature: "AAECAwQ=" },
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
    if (n === 1) return answer(call("save", "write_file", { intent: "create", ...args }));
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
  }, () => answer(call("start", "run_file", { intent: "run", path: "main.py" }),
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
  }, n => n === 1 ? answer(call("read", "read_file", { intent: "inspect", path: "notes.txt" })) : answer({ text: "Omitted." }));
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
      call("next-" + n + "-" + i, "list_files", { intent: "inspect", offset: n * batch + i }))));
    await assert.rejects(run(), /limit/i);
    assert.ok(requests.length <= 18);
    assert.ok(count <= 36);
    assert.ok(count >= (batch === 1 ? 17 : 32));
  });
}

test("a request to edit the open script must save there before executing it", async t => {
  const path = "workspace/a.py";
  const events = [];
  const names = request => request.tools[0].functionDeclarations.map(tool => tool.name);
  const { run, requests } = harness(t, {
    list_files() { return { files: [path, "b.py"], active: path }; },
    read_file(args) { return { ...args, content: "old", revision: "v1" }; },
    write_file(file) { events.push(["written", file]); return { path: file.path }; },
    run_python() { assert.fail("A console cell cannot replace a requested edit."); },
    run_file(args) { events.push(["ran", args.path]); return { ok: true, changed: ["output.csv"] }; },
  }, n => {
    switch (n) {
      case 1: return answer(call("list", "list_files", { intent: "edit_active" }));
      case 2: return answer(call("cell", "run_python", { code: "print(55)" }));
      case 3: return answer(call("wrong", "write_file", { path: "new.py", content: "pass" }));
      case 4: return answer(call("read", "read_file", { path }));
      case 5: return answer({ text: "Done" }); // A premature claim must be challenged.
      case 6: return answer(call("edit", "write_file", { path, content: "print(55)", revision: "v1" }));
      case 7: return answer(call("run", "run_file", { path }));
      default: return answer({ text: "Saved and ran the script." });
    }
  });
  const saved = [];
  const reply = await run({ activePath: path, onSaved: file => saved.push(file) });
  assert.match(reply.text, /Saved and ran/);
  assert.deepEqual(events, [["written", { path, content: "print(55)", revision: "v1" }], ["ran", path]]);
  assert.deepEqual(saved, [path, "output.csv"]);
  assert.ok(requests[0].contents.at(-1).parts[0].text.includes(path));
  assert.equal(names(requests[1]).includes("run_python"), false);
  assert.equal(names(requests[1]).includes("run_file"), false);
  assert.equal(names(requests[6]).includes("run_file"), true);
  assert.match(responses(requests[2])[0].response.error, /Save/);
  assert.match(responses(requests[3])[0].response.error, /original/);
  assert.match(requests[5].contents.at(-1).parts[0].text, /no requested file was saved/i);
});

test("a create request cannot consume its entire budget on temporary cells or report a fake save", async t => {
  let executions = 0;
  const { run, requests } = harness(t, {
    run_python() { executions++; return { ok: true, changed: [] }; },
  }, n => answer(call("cell-" + n, "run_python", { intent: n === 1 ? "create_script" : "inspect", code: "print(1)" })));
  await assert.rejects(run(), /repeated an unavailable action/);
  assert.equal(executions, 0);
  assert.equal(requests.length, 3);
});

test("an edit task stops offering more inspections when it is time to save", async t => {
  const { run, requests } = harness(t, {
    list_files: () => ({ files: ["example.py"] }),
  }, n => n <= 6 ? answer(call("read-" + n, "list_files", { intent: "edit" }))
    : answer({ text: "Claimed a change without a tool" }));
  await assert.rejects(run(), /could not save/);
  const names = requests[6].tools[0].functionDeclarations.map(t => t.name);
  assert.ok(names.includes("write_file") && names.includes("replace_text"));
  assert.ok(!names.includes("run_file") && !names.includes("list_files"));
});

test("simple questions can inspect Python without touching an editor or accumulating console cells", async t => {
  let count = 0;
  const { run, requests } = harness(t, {
    run_python: () => ({ output: String(++count), ok: true, changed: [] }),
  }, n => n < 4 ? answer(call(String(n), "run_python", { intent: "inspect", code: "print(1)" }))
    : answer({ text: "Only inspected." }));
  const saved = [];
  const answerText = await run({ onSaved: file => saved.push(file) });
  assert.equal(answerText.text, "Only inspected.");
  assert.equal(count, 2);
  assert.deepEqual(saved, []);
  assert.equal(requests[2].tools[0].functionDeclarations.some(t => t.name === "run_python"), false);
});

test("a copied input cannot stand in for a requested simulation script", async t => {
  const data = "data/site.WTH";
  const path = "simulation.py";
  const saved = [];
  const { run, requests } = harness(t, {
    copy_example(args) { return { path: args.path }; },
    write_file(args) { return { path: args.path }; },
  }, n => {
    if (n === 1) return answer(call("copy", "copy_example", { intent: "create_script", path: data }));
    if (n === 2) return answer({ text: "Ready" });
    if (n === 3) return answer(call("write", "write_file", { path, content: "print(5)" }));
    return answer({ text: "Saved the script." });
  });
  await run({ onSaved: file => saved.push(file) });
  assert.deepEqual(saved, [data, path]);
  assert.ok(!requests[1].tools[0].functionDeclarations.some(t => t.name === "run_file"));
  assert.match(requests[2].contents.at(-1).parts[0].text, /Python script/);
});

test("editing this example without an active file never guesses a target", async t => {
  const { run, requests } = harness(t, {}, () =>
    answer(call("edit", "read_file", { path: "main.py", intent: "edit_active" })));
  await assert.rejects(run(), /Open the file/);
  assert.equal(requests.length, 1);
});

test("the same screenshot remains visible through tool calls without consuming the text budget", async t => {
  const photo = { mimeType: "image/jpeg", data: "/9j/" + "A".repeat(120000) };
  const { run, requests } = harness(t, {
    list_files() { return { files: ["field.py"] }; },
  }, n => n === 1 ? answer(call("list", "list_files", { intent: "inspect" }))
    : answer({ text: "The screenshot shows an error." }));
  await run({ payload: { ...payload, images: [photo] }, activePath: "field.py" });
  assert.equal(requests.length, 2);
  for (const { contents } of requests) {
    assert.deepEqual(contents.flatMap(c => c.parts).filter(p => p.inlineData), [{ inlineData: photo }]);
  }
});

// Simulate the gateway while preserving the production MCP dispatcher and tool filters.
async function qwenSteps(handlers, steps, activePath = "main.py") {
  const requests = [];
  const keys = { qwen: true, async generate(request) {
    const step = steps[requests.length] ?? { text: "Finished" };
    requests.push(structuredClone(request));
    return { parts: Array.isArray(step) ? step : [step] };
  } };
  await runAgent({ keys, mcp: createCropyMcp(handlers), payload, activePath });
  return requests;
}

test("Gemma keeps complete script revisions local, scoped to path and consumed by edits", async () => {
  const a = "main.py", b = "other.py", writes = [];
  const revision = crypto.randomUUID();
  const requests = await qwenSteps({
    read_file: ({ path }) => ({ path, start_line: 1, truncated: false, content: "pass", revision }),
    write_file(args) { writes.push(args); return { path: args.path }; },
  }, [
    call("read", "read_file", { intent: "edit", path: a }),
    call("other", "write_file", { path: b, content: "print(0)", revision: "invented" }),
    call("write", "write_file", { path: a, content: "print(1)" }),
    call("retry", "write_file", { path: a, content: "print(2)" }),
    call("refresh", "read_file", { path: a }),
    call("correct", "write_file", { path: a, content: "print(3)", revision: "invented" }),
  ]);
  assert.deepEqual(writes, [{ path: a, content: "print(1)", revision }, { path: a, content: "print(3)", revision }]);
  assert.ok(!JSON.stringify(requests).includes(revision));
  for (const i of [2, 4]) assert.match(responses(requests[i])[0].response.error, /read_file/);
});

test("Gemma cannot authorize a rewrite from excerpts, withheld reads or another file", async () => {
  for (const change of [{ truncated: true }, { start_line: 2 }, { path: "different.py" },
    { content: "API_KEY=credential-kept-private" }, { content: "x".repeat(9000) }]) {
    let writes = 0;
    const path = "main.py", revision = crypto.randomUUID();
    const requests = await qwenSteps({
      read_file: () => ({ path, start_line: 1, truncated: false, content: "pass", revision, ...change }),
      write_file() { writes++; return { path }; },
    }, [
      call("read", "read_file", { intent: "edit_active", path }),
      call("write", "write_file", { path, content: "print(5)", revision: "bad" }),
      { text: "Which part should I change?" },
    ]);
    assert.equal(writes, 0);
    assert.ok(!JSON.stringify(requests).includes(revision));
    assert.match(responses(requests[2])[0].response.error, /replace_text/);
  }
});

test("a new Gemma script never overwrites a read example or the active file, even after saving", async () => {
  const path = "main.py", writes = [];
  const requests = await qwenSteps({
    read_file: ({ path }) => ({ path, start_line: 1, truncated: false, content: "pass", revision: "local" }),
    write_file(args) {
      if (args.path === "existing.py") throw new Error("To edit this script use its revision from read_file, or use replace_text.");
      writes.push(args);
      return { path: args.path };
    },
    replace_text(args) { writes.push(args); return { path: args.path }; },
    copy_example(args) { writes.push(args); return { path: args.destination }; },
  }, [
    call("active", "write_file", { intent: "create_script", path, content: "print(1)" }),
    call("copy", "copy_example", { path: "scripts/demo.py", destination: path }),
    call("collision", "write_file", { path: "existing.py", content: "print(2)" }),
    call("read", "read_file", { path: "existing.py" }),
    call("overwrite", "write_file", { path: "existing.py", content: "print(3)" }),
    call("new", "write_file", { path: "simulation.py", content: "print(4)" }),
    call("overwrite-active", "replace_text", { path, before: "pass", after: "print(5)" }),
    call("reread", "read_file", { path: "simulation.py" }),
    call("correct", "write_file", { path: "simulation.py", content: "print(6)" }),
  ]);
  assert.deepEqual(writes, [{ path: "simulation.py", content: "print(4)" },
    { path: "simulation.py", content: "print(6)", revision: "local" }]);
  for (const i of [1, 2, 3, 5, 7]) assert.match(responses(requests[i])[0].response.error, /new, unused .py/);
});

test("Gemma has two targeted recovery reads after ten lookups without reopening general browsing", async () => {
  const reads = [];
  const requests = await qwenSteps({
    list_files: () => ({ files: [] }),
    read_file({ path }) { reads.push(path); return { path, content: "x" }; },
    write_file: ({ path }) => ({ path }),
  }, [
    ...Array.from({ length: 10 }, (_, offset) => call(offset, "list_files", { intent: "create_script", offset })),
    call("collision", "write_file", { path: "main.py", content: "pass" }),
    ...["main.py", "site.txt", "extra.txt"].map(path => call(path, "read_file", { path })),
    call("new", "write_file", { path: "simulation.py", content: "print(4)" }),
  ]);
  const names = i => requests[i].tools[0].functionDeclarations.map(t => t.name);
  assert.ok(!names(10).includes("list_files"));
  assert.ok(names(11).includes("read_file"));
  assert.ok(!names(13).includes("read_file"));
  assert.deepEqual(reads, ["main.py", "site.txt"]);
});

test("Gemma reuses SDK context and local revisions while Gemini keeps its exact revision workflow", () => {
  assert.equal(agent, agentInstructions());
  assert.match(agent, /exact\s+revision from read_file/);
  assert.match(agent, /Use list_files/);
  assert.doesNotMatch(agentInstructions(true), /revision|first list_examples/);
  assert.match(agentInstructions(true), /use the SDK/);
  assert.match(agentInstructions(true), /search_sdk/);
  assert.match(agentInstructions(true), /inspect_sdk/);
  assert.match(agentInstructions(true), /read_example are available on demand/);
});

test("Gemma can adapt a new script copy, but copying alone cannot enable execution", async () => {
  for (const destination of ["demo.py", undefined]) {
    const source = "scripts/example.py";
    const path = destination ?? "scripts/example (2).py";
    const events = [];
    const requests = await qwenSteps({
      copy_example(args) { events.push(["copy", args.destination]); return { path }; },
      replace_text(args) { events.push(["edited", args.path]); return { path: args.path }; },
      run_file(args) { events.push(["ran", args.path]); return { ok: true }; },
    }, [
      call("copy", "copy_example", { intent: "create_script", path: source, ...(destination && { destination }) }),
      call("edit", "replace_text", { path, before: "n=5", after: "n=7" }),
      call("run", "run_file", { path }),
    ], source);
    assert.deepEqual(events, [["copy", destination], ["edited", path], ["ran", path]]);
    const canRun = i => requests[i].tools[0].functionDeclarations.some(t => t.name === "run_file");
    assert.equal(canRun(1), false);
    assert.equal(canRun(2), true);
  }
});

test("Gemma cannot preplan a rewrite in the same batch as the read", async () => {
  const path = "main.py", writes = [];
  const requests = await qwenSteps({
    read_file: () => ({ path, content: "original", start_line: 1, truncated: false, revision: "local" }),
    write_file(args) { writes.push(args); return { path }; },
  }, [
    [call("read", "read_file", { intent: "edit_active", path }),
      call("blind", "write_file", { path, content: "blind" })],
    call("informed", "write_file", { path, content: "updated" }),
  ]);
  assert.match(responses(requests[1])[1].response.error, /read_file/);
  assert.deepEqual(writes, [{ path, content: "updated", revision: "local" }]);
});

test("Cropy can finish its own draft on the next round without sending a revision to Gemma", async () => {
  const path = "draft.py", revision = crypto.randomUUID(), next = crypto.randomUUID(), written = [];
  const requests = await qwenSteps({
    write_file(args) {
      written.push(args);
      return written.length === 1 ? { path, revision } : written.length === 2 ? { path, revision: next } : { path };
    },
  }, [
    [call("new", "write_file", { intent: "create_script", path, content: "pass" }),
      call("batch", "write_file", { path, content: "print(0)" })],
    call("complete", "write_file", { path, content: "print(1)" }),
    call("repair", "write_file", { path, content: "print(2)" }),
    call("duplicate", "write_file", { path, content: "print(3)" }),
  ]);
  assert.deepEqual(written, [{ path, content: "pass" }, { path, content: "print(1)", revision },
    { path, content: "print(2)", revision: next }]);
  assert.ok(!JSON.stringify(requests).includes(next));
  assert.ok(!JSON.stringify(requests).includes(revision));
  assert.match(responses(requests[1])[1].response.error, /read_file/);
  assert.match(responses(requests[4])[0].response.error, /read_file/);
});

test("Gemma can inspect the SDK before creating a script, but must save a real file", async () => {
  const events = [];
  const requests = await qwenSteps({
    run_python: () => { events.push("diagnose"); return { ok: true, output: "signature" }; },
    write_file: ({ path }) => { events.push("save"); return { path }; },
    run_file: () => { events.push("execute"); return { ok: true }; },
  }, [
    call("a", "run_python", { intent: "create_script", code: "print('info')" }),
    call("b", "run_python", { code: "print('more')" }),
    call("c", "write_file", { path: "study.py", content: "print(1)" }),
    call("d", "run_file", { path: "study.py" }),
  ]);
  const names = i => requests[i].tools[0].functionDeclarations.map(t => t.name);
  assert.ok(!names(2).includes("run_python") && !names(2).includes("run_file"));
  assert.ok(names(3).includes("run_file") && !names(3).includes("run_python"));
  assert.deepEqual(events, ["diagnose", "diagnose", "save", "execute"]);
});

test("a failed new script cannot be verified by running an unrelated workspace file", async () => {
  const ran = [];
  const requests = await qwenSteps({
    write_file: ({ path }) => ({ path }),
    run_file({ path }) {
      ran.push(path);
      return ran.length === 1 ? { ok: false, error: "Invalid input" } : { ok: true };
    },
    replace_text: ({ path }) => ({ path }),
  }, [
    call("save", "write_file", { intent: "create_script", path: "study.py", content: "print(x)" }),
    call("first", "run_file", { path: "study.py" }),
    call("unrelated", "run_file", { path: "main.py" }),
    call("fix", "replace_text", { path: "study.py", before: "x", after: "1" }),
    call("retry", "run_file", { path: "study.py" }),
  ]);
  assert.match(responses(requests[3])[0].response.error, /study\.py/);
  assert.deepEqual(ran, ["study.py", "study.py"]);
});
