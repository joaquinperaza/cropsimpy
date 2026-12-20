// node --test website/test_cropy_tools.mjs
import assert from "node:assert/strict";
import test from "node:test";
import { workspaceTools } from "./ide/cropy-tools.js";
import { Workspace } from "./ide/workspace.js";

const bytes = value => typeof value === "string" ? new TextEncoder().encode(value) : value;

// Use the production paths and free-name rules, replacing IndexedDB and the visual editor.
function fixture(initial = {}) {
  const workspace = new Workspace(null);
  const tabs = [];
  const runs = [];
  let current;
  workspace.write = async (path, value) => workspace.entries.set(path, { data: bytes(value) });
  for (const [path, value] of Object.entries(initial)) workspace.write(path, value);
  function openFile(path) {
    current = tabs.find(tab => tab.path === path);
    if (current) return current;
    const tab = { path, source: workspace.readText(path), undo: [], boundaries: 0 };
    const offset = (line, column) => tab.source.split("\n").slice(0, line - 1)
      .reduce((n, row) => n + row.length + 1, column - 1);
    tab.model = {
      getValue: () => tab.source,
      getPositionAt(index) {
        const rows = tab.source.slice(0, index).split("\n");
        return { lineNumber: rows.length, column: rows.at(-1).length + 1 };
      },
      pushStackElement() { tab.boundaries++; },
      pushEditOperations(_, [{ range, text }]) {
        tab.undo.push(tab.source);
        tab.source = tab.source.slice(0, offset(range.startLineNumber, range.startColumn)) +
          text + tab.source.slice(offset(range.endLineNumber, range.endColumn));
        tab.dirty = true;
      },
    };
    tabs.push(tab);
    return current = tab;
  }
  async function saveTab(tab) {
    if (tab.dirty) await workspace.write(tab.path, tab.source);
    tab.dirty = false;
  }
  const inputs = {
    async open(tab) { tab.form ??= { data: { text: tab.source }, dirty: false, version: 0 }; },
    async save(tab) {
      if (!tab.form?.dirty) return;
      if (tab.form.invalid) throw new Error("Invalid draft");
      tab.source = tab.form.data.text;
      tab.dirty = true;
      await saveTab(tab);
      tab.form.dirty = false;
    },
  };
  const options = {
    active: () => current, workspace, tabs, inputs, openFile, saveTab,
    async saveAll() {
      for (const tab of tabs) { await inputs.save(tab); await saveTab(tab); }
    },
    isText: (_, data) => !data.subarray(0, 8192).includes(0),
    python: { state: "ready", async input(request) {
      return { text: request.action === "new" ? request.kind + " " + request.format : request.data.text };
    } },
    async runCode(code, path, fresh, { signal }) {
      runs.push({ code, path, fresh, signal });
      return { ok: true, output: "calculated 42", seconds: 1.3, figures: 1, tables: 2, changed: ["yield.csv"] };
    },
    examples: [{ file: "example.py", crop: "wheat", title: "Run a crop" }, { file: "../other.py" }],
    runtime: { files: ["asset.WTH", "../other", "https://invalid", "credentials.json"] },
  };
  return { ...options, runs, ...workspaceTools(options), options };
}

test("workspace reads reflect Monaco and page large files without exposing credentials", async () => {
  const { call, openFile } = fixture({
    "input.py": "disk", "binary.zip": new Uint8Array([0, 1]),
    "table.csv": "line,amount\n" + "é,2\n".repeat(75000) + "last,9",
    "large.txt": "z".repeat(150000), "config.py": 'password = "sensitive-value"',
    ".env": "secret", ".ssh/server": "secret", "auth/credentials.json": "secret",
    ...Object.fromEntries(Array.from({ length: 103 }, (_, i) => ["series/" + i + ".txt", "ok"])),
  });
  const tab = openFile("input.py");
  tab.source = "edited\nsecond\nthird";
  const page = await call("list_files");
  assert.equal(page.active, "input.py");
  assert.equal(page.total, 108);
  assert.doesNotMatch(JSON.stringify(page), /credentials|\.env|\.ssh/);
  const next = await call("list_files", { offset: page.next_offset });
  assert.equal(next.next_offset, null);
  assert.equal(page.files.length + next.files.length, page.total);
  assert.equal((await call("list_files", { prefix: "series/" })).total, 103);
  const edited = await call("read_file", { path: tab.path, start_line: 2, max_lines: 1 });
  assert.equal(edited.content, "second\n");
  assert.equal(edited.next_line, 3);
  const sample = await call("read_file", { path: "table.csv" });
  assert.equal(sample.next_line, 13);
  assert.doesNotMatch(sample.content, /last/);
  assert.equal((await call("read_file", { path: "table.csv", start_line: 75002 })).content, "last,9");
  const long = await call("read_file", { path: "large.txt" });
  assert.equal(long.content.length, 5000);
  assert.equal(long.truncated, true);
  for (const path of ["binary.zip", "../input.py", ".env", ".ssh/server", "auth/credentials.json", "config.py"]) {
    await assert.rejects(call("read_file", { path }));
  }
});

test("new writes cannot overwrite and exact replacements create one Monaco undo unit", async () => {
  const { workspace, call, active } = fixture();
  const path = "work/study.py";
  const content = "same\nsame\nprint('old')\n";
  await assert.rejects(call("write_file", { path, content: "  " }), /nonempty/);
  await call("write_file", { path, content });
  assert.equal(active().path, path);
  for (const name of [path, "work", path + "/x", "../bad", ".env"]) {
    await assert.rejects(call("write_file", { path: name, content: "replacement" }));
  }
  for (const before of ["same", "missing"]) {
    await assert.rejects(call("replace_text", { path, before, after: "oops" }), /exact match/);
  }
  assert.equal(workspace.readText(path), content);
  await call("replace_text", { path, before: "same\nprint('old')", after: "print('new')" });
  assert.equal(workspace.readText(path), "same\nprint('new')\n");
  assert.deepEqual(active().undo, [content]);
  assert.equal(active().boundaries, 2);
});

test("Cropy can create a cultivar or ecotype catalog only with its crop and extension", async () => {
  const { workspace, call, active } = fixture();
  const create = (path, crop) => call("create_input", { path, kind: "cultivar", ...(crop && { crop }) });
  await assert.rejects(create("wheat.CUL"));
  await assert.rejects(create("soy.json", "SB"));
  await assert.rejects(create("soy.SPE", "SB"));
  for (const path of ["wheat.CUL", "wheat.eco"]) {
    await create(path, "WH");
    assert.equal(workspace.readText(path), "cultivar dssat");
    assert.ok(active().form);
  }
});

test("input templates, dirty form reads, source edits and validation stay in sync", async () => {
  const { workspace, call, active } = fixture();
  await call("create_input", { path: "profile.SOL", kind: "soil" });
  await call("create_input", { path: "days.json", kind: "weather" });
  assert.equal(workspace.readText("days.json"), "weather json");
  const path = "trial.SBX";
  await assert.rejects(call("create_input", { path, kind: "experiment", crop: "WH" }));
  await call("create_input", { path, kind: "experiment", crop: "SB" });
  await assert.rejects(call("create_input", { path, kind: "experiment", crop: "SB" }));
  const draft = active().form;
  draft.dirty = true;
  draft.data.text = "current draft";
  const read = await call("read_file", { path });
  assert.equal(read.content, "current draft");
  assert.equal(read.draft, true);
  assert.equal(workspace.readText(path), "experiment dssat");
  draft.invalid = true;
  await assert.rejects(call("open_file", { path, mode: "text" }), /Invalid draft/);
  assert.equal(active().form, draft);
  draft.invalid = false;
  await call("replace_text", { path, before: "current", after: "edited" });
  assert.equal(workspace.readText(path), "edited draft");
  assert.equal(active().form, null);
  await call("open_file", { path, mode: "form" });
  assert.equal(active().form.data.text, "edited draft");
});

test("only exact bundled assets can be read or copied, with fresh names and cancellable requests", async t => {
  const { call, workspace } = fixture({ "data/asset.WTH": "mine" });
  const network = t.mock.method(globalThis, "fetch", async (url, options) => {
    assert.equal(options.redirect, "error");
    assert.ok(options.signal instanceof AbortSignal);
    assert.match(url.href, /\/(?:ide\/examples\/example\.py|_runtime\/files\/asset\.WTH)$/);
    return new Response("one\ntwo\nthree");
  });
  const catalog = await call("list_examples");
  assert.deepEqual(catalog.data, ["data/asset.WTH"]);
  assert.equal(catalog.scripts[0].path, "scripts/example.py");
  assert.equal((await call("list_examples", { query: "WHEAT" })).scripts.length, 1);
  for (const path of ["data/not-there", "scripts/../other.py", "data/credentials.json", "http://wrong"]) {
    await assert.rejects(call("read_example", { path }));
  }
  assert.equal(network.mock.callCount(), 0);
  const sample = await call("read_example", { path: "scripts/example.py", start_line: 2, max_lines: 1 });
  assert.equal(sample.content, "two\n");
  const copy = await call("copy_example", { path: "data/asset.WTH" });
  assert.equal(copy.path, "data/asset (2).WTH");
  assert.equal(workspace.readText("data/asset.WTH"), "mine");
  await call("copy_example", { path: "scripts/example.py", destination: "different.py" });
  assert.equal(workspace.readText("different.py"), "one\ntwo\nthree");
  await assert.rejects(call("copy_example", { path: "data/asset.WTH", destination: "different.py" }));
  await assert.rejects(call("copy_example", { path: "data/asset.WTH" }, AbortSignal.abort()), { name: "AbortError" });
});

test("the copied weather library reports the import for its actual workspace path", async t => {
  const { call } = fixture();
  t.mock.method(globalThis, "fetch", async () => new Response("def convert_csv(): pass"));
  const path = "scripts/weather_stream.py";
  const first = await call("copy_example", { path });
  assert.equal(first.python_import, "from scripts.weather_stream import convert_csv");
  const second = await call("copy_example", { path, destination: "weather.py" });
  assert.equal(second.python_import, "from weather import convert_csv");
  await assert.rejects(call("copy_example", { path, destination: "not valid.py" }), /importable/);
});

test("run tools use saved drafts and current scripts, block overlapping jobs and bound output", async () => {
  const { call, active, openFile, workspace, runs, python, options } = fixture({ "my.py": "old", "notes": "v1" });
  const script = openFile("my.py");
  script.source = "print(42)";
  script.dirty = true;
  await call("open_file", { path: "notes", mode: "form" });
  active().form.dirty = true;
  active().form.data.text = "v2";
  const result = await call("run_file", { path: "my.py" });
  assert.equal(workspace.readText("notes"), "v2");
  assert.equal(active().path, "my.py");
  assert.equal(runs[0].code, "print(42)");
  assert.equal(runs[0].fresh, true);
  assert.equal(result.output, "calculated 42");
  assert.equal(result.tables, 2);
  assert.deepEqual(result.changed, ["yield.csv"]);
  await call("run_python", { code: "print(8)" });
  assert.equal(runs[1].code, "print(8)");
  assert.ok(runs[1].signal instanceof AbortSignal);
  python.state = "running";
  await assert.rejects(call("run_python", { code: "print(2)" }), /busy/);
  assert.equal(runs.length, 2);
  python.state = "ready";
  const limited = workspaceTools({ ...options, runCode: async () => ({
    ok: false, error: 'api_key = "private-value"', output: "x".repeat(50000), changed: [".env", "actual.csv"],
  }) });
  const failure = await limited.call("run_python", { code: "raise RuntimeError()" });
  assert.equal(failure.ok, false);
  assert.doesNotMatch(failure.error, /private-value/);
  assert.ok(failure.output.length < 3300);
  assert.deepEqual(failure.changed, ["actual.csv"]);
  const rejected = workspaceTools({ ...options, saveAll: async () => {
    throw new Error('Invalid row: password = "sensitive-value"');
  } });
  await assert.rejects(rejected.call("run_python", { code: "print(8)" }), /Sensitive output omitted/);
});

test("rewrite only a fully read, still current script and keep one undo step", async () => {
  const original = "print('first')\n";
  const text = "from math import sqrt\nprint(sqrt(81))\n";
  const path = "examples/experiment.py";
  const { call, workspace, active, openFile } = fixture({
    [path]: original, "other.py": original, "big.py": "print(1)\n".repeat(1000), "data.csv": original,
  });
  const initial = await call("read_file", { path });
  assert.ok(initial.revision);
  assert.equal((await call("read_file", { path: "big.py" })).revision, undefined);
  assert.equal((await call("read_file", { path: "data.csv" })).revision, undefined);
  const write = (revision, target = path, content = text) =>
    call("write_file", { path: target, content, revision });
  await assert.rejects(write(initial.revision, "other.py"), /revision/);
  await assert.rejects(write(initial.revision, "data.csv"), /revision/);
  await assert.rejects(write(initial.revision, path, ""), /nonempty/);
  const tab = openFile(path);
  tab.source += "print('manual edit')\n";
  await assert.rejects(write(initial.revision), /changed since/);
  assert.equal(workspace.readText(path), original);
  const current = await call("read_file", { path });
  assert.equal(current.content, tab.source);
  await write(current.revision);
  assert.equal(workspace.readText(path), text);
  assert.equal(workspace.readText("other.py"), original);
  assert.equal(active(), tab);
  assert.deepEqual(tab.undo, [current.content]);
  await assert.rejects(write(current.revision), /revision/);
  await assert.rejects(call("replace_text", { path, before: "sqrt(81)", after: "sqrt(81)" }), /would not change/);
});

test("Cropy can replace only an unchanged new draft, even if the draft exceeds the read limit", async () => {
  const { call, runtime, openFile } = fixture();
  runtime.cropyEndpoint = "http://127.0.0.1:18766/v1/chat";
  const script = "print(1)\n".repeat(900);
  const path = "new.py";
  const { revision } = await call("write_file", { path, content: script });
  assert.ok(revision);
  const next = await call("write_file", { path, content: "print(2)", revision });
  assert.ok(next.revision && next.revision !== revision);
  assert.equal(openFile(path).source, "print(2)");
  await call("write_file", { path, content: "print(3)", revision: next.revision });
  const patch = await call("replace_text", { path, before: "print(3)", after: "print(4)" });
  openFile(path).source = "concurrent edit";
  await assert.rejects(call("write_file", { path, content: "print(5)", revision: patch.revision }), /changed since/);
  assert.equal(openFile(path).source, "concurrent edit");
  await assert.rejects(call("write_file", { path, content: "print(3)", revision }));
  const other = await call("write_file", { path: "another.py", content: script });
  openFile(other.path).source = "user change";
  await assert.rejects(call("write_file", { path: other.path, content: "print(4)", revision: other.revision }),
    /changed since/);
  assert.equal(openFile(other.path).source, "user change");
});

test("repairs and runs cannot adopt a concurrent user edit to a script Cropy just wrote", async () => {
  const { call, options, active, workspace, runs } = fixture();
  options.runtime.cropyEndpoint = "https://example.invalid";
  const path = "analysis.py", content = "print(1)\n", edited = content + "print('my addition')\n";
  const { revision } = await call("write_file", { path, content });
  const tab = active();
  tab.source = edited;
  tab.dirty = true;
  // The requested patch still matches, but a later rewrite would erase the addition.
  await assert.rejects(call("replace_text", { path, before: "print(1)", after: "print(2)" }), /changed/);
  await assert.rejects(call("run_file", { path }), /changed/);
  await assert.rejects(call("write_file", { path, content: "print(3)", revision }), /changed/);
  assert.equal(tab.source, edited);
  assert.equal(tab.dirty, true);
  assert.deepEqual(tab.undo, []);
  assert.equal(workspace.readText(path), content);
  assert.equal(runs.length, 0);
  // A fresh task explicitly running this file uses the user's latest version.
  await workspaceTools(options).call("run_file", { path });
  assert.equal(runs[0].code, edited);
});

test("a workspace change during local review cannot be run or silently overwritten", async () => {
  const { call, options, workspace, runs } = fixture();
  options.runtime.cropyEndpoint = "https://example.invalid";
  const path = "analysis.py", content = "print(1)", updated = "print(4)";
  const { revision } = await call("write_file", { path, content });
  options.python.input = async () => {
    await workspace.write(path, updated);
    return { issues: [] };
  };
  await assert.rejects(call("run_file", { path }), /changed/);
  await assert.rejects(call("replace_text", { path, before: "print(1)", after: "print(2)" }), /changed/);
  await assert.rejects(call("write_file", { path, content: "print(3)", revision }), /changed/);
  assert.equal(workspace.readText(path), updated);
  assert.equal(runs.length, 0);
});

test("a compact Python script can be read in full without relaxing explicit ranges or the size cap", async () => {
  const path = "analysis.py", script = "# example\n".repeat(180);
  const { call } = fixture({ [path]: script, "long.py": script.repeat(4) });
  const whole = await call("read_file", { path });
  assert.equal(whole.content, script);
  assert.ok(whole.revision);
  const part = await call("read_file", { path, max_lines: 120 });
  assert.equal(part.next_line, 121);
  assert.equal(part.revision, undefined);
  const large = await call("read_file", { path: "long.py" });
  assert.equal(large.truncated, true);
  assert.ok(large.content.length <= 5000);
  assert.equal(large.revision, undefined);
});

test("local SDK diagnostics reach the agent before execution and an edited draft can pass", async () => {
  const { call, options, runs } = fixture({ "existing.py": "print(0)" });
  options.runtime.cropyEndpoint = "https://example.invalid";
  const reviews = [];
  options.python.input = async ({action, text}) => {
    assert.equal(action, "review_script");
    reviews.push(text);
    return { issues: text.includes("wrong") ? ["line 1: wrong attribute"] : [] };
  };
  await call("write_file", {path:"new.py", content:"print(wrong)"});
  const bad = await call("run_file", {path:"new.py"});
  assert.equal(bad.ok, false);
  assert.match(bad.error, /line 1: wrong attribute/);
  assert.equal(runs.length, 0);
  await call("replace_text", {path:"new.py", before:"wrong", after:"1"});
  assert.equal((await call("run_file", {path:"new.py"})).ok, true);
  assert.equal((await call("run_file", {path:"existing.py"})).ok, true);
  assert.equal((await call("run_python", {code:"print(wrong)"})).ok, false);
  assert.deepEqual(reviews, ["print(wrong)", "print(1)", "print(wrong)"]);
  assert.equal(runs.length, 2);
});
