import assert from "node:assert/strict";
import test from "node:test";
import { createCropyMcp, validTool } from "./ide/cropy-mcp.js";

const rpc = (method, id, params) => ({ jsonrpc: "2.0", method, id, params });
const script = "my studies/season 1.py";
const inputs = {
  search_sdk: { query: "soil water", limit: 5 },
  inspect_sdk: { symbol: "SoilLayer.sdul" },
  lookup_reference: { query: "Weather.from_json", limit: 2 },
  profile_csv: { path: "linked/series.csv" },
  list_files: { prefix: "my studies/", offset: 0 },
  read_file: { path: "data/field.csv", start_line: 40, max_lines: 10 },
  write_file: { path: script, content: "print(1)\n" },
  replace_text: { path: script, before: "print(1)", after: "print(2)" },
  run_python: { code: "from pathlib import Path\nprint(Path.cwd())" },
  run_file: { path: script },
  list_examples: { query: "weather" },
  read_example: { path: "scripts/season.py" },
  copy_example: { path: "data/station.WTH", destination: "my studies/datos del año.WTH" },
  create_input: { path: "my studies/trigo.WHX", kind: "experiment", crop: "WH" },
  open_file: { path: "my studies/trigo.WHX", mode: "form" },
};

test("MCP handshake, protocol errors and structured tool results", async () => {
  const { request } = createCropyMcp({ list_files: () => ({ paths: ["main.py"] }) });
  assert.equal((await request({})).error.code, -32600);
  assert.equal((await request(rpc("tools/list", 1))).error.code, -32002);
  const initialized = await request(rpc("initialize", 2, {
    protocolVersion: "2025-11-25", clientInfo: { name: "test", version: "1" }, capabilities: {},
  }));
  assert.equal(initialized.result.protocolVersion, "2025-11-25");
  assert.deepEqual(initialized.result.capabilities, { tools: {} });
  assert.equal((await request(rpc("tools/list", 3))).error.code, -32002);
  assert.equal(await request(rpc("notifications/initialized")), undefined);
  assert.equal((await request(rpc("resources/read", 4))).error.code, -32601);
  assert.equal((await request(rpc("tools/call", 5, { name: "unknown" }))).error.code, -32602);
  const result = await request(rpc("tools/call", "a", { name: "list_files" }));
  assert.equal(result.id, "a");
  assert.equal(result.jsonrpc, "2.0");
  assert.deepEqual(result.result.structuredContent, { paths: ["main.py"] });
  assert.equal(result.result.content[0].text, '{"paths":["main.py"]}');
  const invalid = await request(rpc("tools/call", 6, { name: "list_files", arguments: { offset: -1 } }));
  assert.equal(invalid.result.isError, true);
});

test("one concurrent initialization and a fixed list of independent tool schemas", async () => {
  const mcp = createCropyMcp({ list_files: args => ({ ...args }) });
  const [tools, first, second] = await Promise.all([
    mcp.list(), mcp.call("list_files"), mcp.call("list_files", { prefix: "data/" }),
  ]);
  assert.deepEqual(tools.map(t => t.name), Object.keys(inputs));
  assert.ok(tools.every(t => t.description && t.inputSchema.type === "object" && !t.inputSchema.additionalProperties));
  assert.deepEqual(first, {});
  assert.deepEqual(second, { prefix: "data/" });
  tools.find(t => t.name === "list_files").inputSchema.properties.offset.minimum = -1;
  assert.equal(validTool("list_files", { offset: -1 }), false);
  assert.equal((await mcp.list()).find(t => t.name === "list_files").inputSchema.properties.offset.minimum, 0);
});

test("dispatches validated values to registered handlers only, without evaluating code", async () => {
  const handlers = Object.fromEntries(Object.keys(inputs).map(name => [name, async (args, signal) => {
    assert.ok(signal instanceof AbortSignal);
    return { name, args };
  }]));
  const mcp = createCropyMcp(handlers);
  for (const [name, args] of [
    ...Object.entries(inputs), ["list_files", {}], ["list_examples", {}], ["list_files", { prefix: "" }],
    ["create_input", { kind: "soil", path: "field.SOL" }], ["create_input", { kind: "weather", path: "site.WTH" }],
    ["create_input", { kind: "experiment", path: "field.SBX" }], ["open_file", { path: "study.json" }],
    ["read_example", { path: "scripts/trial.py", start_line: 121, max_lines: 120 }],
    ["copy_example", { path: "scripts/trial.py" }], ["read_file", { path: "x", start_line: 1, max_lines: 120 }],
    ["write_file", { path: "notes.txt", content: "" }], ["replace_text", { path: "x", before: "\n", after: "" }],
    ["run_python", { code: "raise RuntimeError()" }],
  ]) {
    assert.ok(validTool(name, args), name);
    assert.deepEqual(await mcp.call(name, args), { name, args });
  }
});

test("reject unsafe paths in every path position", () => {
  for (const path of [
    "", "/", "/home/file", "./f", "a/../f", "a//f", "a/./b", "\\\\root\\x", "C:\\docs\\x", "C:/x", "a:b",
    "a/ b", "a /b", "a/.. /b", "data/foo.", "data/../x", "a/CON.txt", "x/__proto__/y", "a/\0x",
    "data/%2e%2e/file", "a\nb", "x".repeat(256), "x/".repeat(64) + "file", "x/".repeat(514),
  ]) {
    assert.equal(validTool("read_file", { path }), false, path);
    assert.equal(validTool("copy_example", { path: "data/soil.SOL", destination: path }), false, path);
    if (path) assert.equal(validTool("list_files", { prefix: path }), false, path);
  }
});

test("reject unknown names, extra fields, invalid values and unbounded calls before dispatch", async () => {
  let calls = 0;
  const mcp = createCropyMcp(Object.fromEntries([...Object.keys(inputs), "exec"].map(name => [name, () => ++calls])));
  for (const [name, args] of [
    ["constructor", {}], ["exec", {}], ["run_file", { path: "x.zip" }], ["run_file", { path: "x.py", code: "x" }],
    ["create_input", { path: "file", kind: "weather", crop: "xx" }], ["create_input", { kind: "soil" }],
    ["read_file", { path: "x", max_lines: 0 }], ["read_file", { path: "x", max_lines: 121 }],
    ["read_file", { path: "x", start_line: 0 }], ["read_file", { path: "x", start_line: 10000001 }],
    ["list_files", { offset: 1000001 }], ["list_files", { offset: 1.2 }], ["list_files", { offset: "1" }],
    ["list_examples", { query: "x".repeat(121) }], ["open_file", { path: "file", mode: "exec" }],
    ["read_example", { path: "scripts/x.py", start_line: 0 }], ["read_example", { path: "data/x", max_lines: 121 }],
    ["read_example", { path: "website/code.js" }], ["copy_example", { path: "scripts/file.zip" }],
    ["run_python", { code: " " }], ["run_python", { code: "p".repeat(6001) }],
    ["write_file", { path: "x", content: "x".repeat(12001) }], ["replace_text", { path: "x", before: "", after: "" }],
    ["replace_text", { path: "x", before: "x", after: "x".repeat(6001) }], ["list_files", null],
    ["read_file", Object.create({ path: "x" })],
  ]) {
    assert.equal(validTool(name, args), false, name);
    await assert.rejects(mcp.call(name, args));
  }
  assert.equal(calls, 0);
});

test("preserves tool errors, cancels in-flight handlers and remains usable", async () => {
  let started;
  const ready = new Promise(resolve => { started = resolve; });
  const mcp = createCropyMcp({
    write_file: () => { throw new Error("File exists"); },
    run_file: (_, signal) => { started(signal); return new Promise(() => {}); },
    list_files: () => ({ ok: true }),
  });
  await assert.rejects(mcp.call("write_file", inputs.write_file), /File exists/);
  await assert.rejects(mcp.call("run_file", inputs.run_file, AbortSignal.abort()), { name: "AbortError" });
  const stop = new AbortController();
  const run = mcp.call("run_file", inputs.run_file, stop.signal);
  const handlerSignal = await ready;
  stop.abort();
  await assert.rejects(run, { name: "AbortError" });
  assert.equal(handlerSignal.aborted, true);
  assert.deepEqual(await mcp.call("list_files"), { ok: true });
});
