import assert from "node:assert/strict";
import test from "node:test";
import { Workspace } from "./ide/workspace.js";
import { PREVIEW_BYTES, parseCsv, shouldLink } from "./ide/linked-files.js";
import { zipFiles, unzipFiles } from "./ide/util.js";

test("a streamed CSV is visible to Python while its preview stays out of ZIP and Drive", async () => {
  const ws = new Workspace(null); // Linking must work without opening IndexedDB.
  const reads = [];
  const file = {
    name: "meteo.csv", size: 300_000_000,
    slice(start, end) {
      reads.push([start, end]);
      if (start === 0 && end === PREVIEW_BYTES) {
        return new Blob(['"station, id";date;temperature_F\nABC;01/01/2023;45,1\n', "x".repeat(end)]).slice(0, end);
      }
      if (start === -4096 && end === undefined) return new Blob(["ABC;31/12/2024;83,5\n"]);
      throw new Error("Unexpected input read");
    },
  };
  assert.equal(shouldLink(file), true);
  assert.equal(shouldLink({ name: "small.csv", size: 7 * 1024 ** 2 }), false);
  assert.equal(shouldLink({ name: "many.tsv", size: 8 * 1024 ** 2 }), true);
  const path = await ws.link(file);
  assert.equal(path, "linked/meteo.csv");
  assert.equal(ws.read(path).length, PREVIEW_BYTES);
  assert.deepEqual(ws.files(), [path]);
  assert.deepEqual(ws.linkedFiles(), [{ name: "meteo.csv", data: file }]);
  assert.equal(ws.isLinkFolder("linked"), true);
  const info = await ws.profileCsv(path);
  assert.equal(info.linked, true);
  assert.equal(info.bytes, file.size);
  assert.equal(info.delimiter, ";");
  assert.deepEqual(info.columns, ["station, id", "date", "temperature_F"]);
  assert.match(info.sample, /01\/01\/2023/);
  assert.match(info.tail, /31\/12\/2024/);
  assert.equal(info.truncated, true);
  assert.ok(info.sample.length <= 1200 && info.tail.length <= 512);
  assert.deepEqual(reads, [[0, PREVIEW_BYTES], [-4096, undefined]]);
  await assert.rejects(ws.write(path, ""), /read-only/);
  await assert.rejects(ws.rename("linked", "copy"), /read-only/);
  await assert.rejects(ws.writeMany({ "linked/oops": "data" }), /read-only/);
  await assert.rejects(ws.createFolder("linked/subfolder"), /read-only/);
  assert.equal(await ws.link(file), "linked/meteo (2).csv");
  ws.entries.set("script.py", { data: new TextEncoder().encode("print(4)") });
  assert.deepEqual(Object.keys(ws.snapshot()), ["script.py"]);
  const bytes = new Uint8Array(await zipFiles(ws.snapshot()).arrayBuffer());
  assert.deepEqual(Object.keys(await unzipFiles(bytes, { shared: true })), ["script.py"]);
  await ws.remove(path);
  assert.equal(ws.isLinked(path), false);
  await ws.remove("linked");
  assert.equal(ws.isLinkFolder("linked"), false);
  assert.deepEqual(ws.linkedFiles(), []);
});

test("regular CSV and TSV profiles support quoted delimiters, UTF-8, and bounded rows", async () => {
  const ws = new Workspace(null);
  const add = (name, text) => ws.entries.set(name, { data: new TextEncoder().encode(text) });
  add("data/tabla.tsv", '\uFEFF"clima, año"\tfecha\tmm\r\n2024\t01-01\t0,2\r\n');
  const result = await ws.profileCsv("data/tabla.tsv");
  assert.equal(result.delimiter, "\t");
  assert.deepEqual(result.columns, ["clima, año", "fecha", "mm"]);
  assert.equal(result.linked, false);
  assert.equal(result.truncated, false);
  assert.deepEqual(parseCsv('X;"A;B"\n1;"a""b"\n'), [["X", "A;B"], ["1", 'a"b']]);
  add("wide.csv", ("x".repeat(100) + ",").repeat(4000));
  const wide = await ws.profileCsv("wide.csv");
  assert.equal(wide.columns.length, 32);
  assert.equal(wide.columns[0].length, 48);
  assert.equal(wide.truncated, true);
  add("binary.csv", "\0x");
  await assert.rejects(ws.profileCsv("binary.csv"), /encoding/);
  await assert.rejects(ws.profileCsv("missing.csv"), /Choose/);
  await assert.rejects(ws.link({ name: "../bad.csv" }), /simple/);
  add("linked/existing.py", "print(4)");
  await assert.rejects(ws.link(new File(["data"], "test.tsv")), /Rename/);
});

test("linked names stay distinct on case- and normalization-insensitive filesystems", async () => {
  const ws = new Workspace(null);
  for (const [name, expected] of [
    ["Météo.csv", "Météo.csv"], ["météo.CSV", "météo (2).CSV"], ["Me\u0301te\u0301o.csv", "Me\u0301te\u0301o (3).csv"],
  ]) {
    assert.equal(await ws.link(new File(["test"], name)), "linked/" + expected);
  }
  assert.equal(ws.linkedFiles().length, 3);
});

test("agent results cannot delete files or clobber concurrent workspace and form edits", async () => {
  const ws = new Workspace(null);
  const old = { data: new Uint8Array([1]) };
  ws.entries.set("plot.txt", old);
  let version = 1;
  const tab = { path: "plot.txt", model: { getVersionId: () => version } };
  const tabs = [tab];
  const check = ws.guardAgentRun(tabs);
  const changed = { "plot.txt": [2], "result.csv": [3] };
  check({ changed }); // The same run may legitimately regenerate an unchanged output.
  assert.throws(() => check({ changed, deleted: ["input.py"] }), /cannot delete/);
  ws.entries.set("plot.txt", { data: new Uint8Array([9]) });
  assert.throws(() => check({ changed }), /conflicts/);
  ws.entries.set("plot.txt", old);
  ws.entries.set("result.csv", { data: new Uint8Array([8]) });
  assert.throws(() => check({ changed }), /conflicts/);
  ws.entries.delete("result.csv");
  tab.form = { dirty: true };
  assert.throws(() => check({ changed }), /conflicts/);
  tab.form = null;
  tab.dirty = true;
  assert.throws(() => check({ changed }), /conflicts/);
  tab.dirty = false;
  version++;
  assert.throws(() => check({ changed }), /conflicts/);
  check({ changed: { "unrelated.txt": [1] } });
  tabs.push({ path: "result.csv", dirty: true });
  assert.throws(() => check({ changed: { "result.csv": [3] } }), /conflicts/);
  assert.throws(() => check({ changed: { "plot.txt/child.csv": [0] } }), /conflicts/);
  assert.throws(() => check({ changed: { " plot.txt": [0] } }), /valid output/);
  ws.entries = new Map();
  assert.throws(() => check({ changed: { "new.py": [1] } }), /workspace changed/);
});

test("a quota error rolls back all batch outputs and preserves any newer edits", async () => {
  let tx;
  const ws = new Workspace({
    transaction() {
      return tx = { objectStore: () => ({ put() {} }), error: new Error("quota exceeded") };
    },
  });
  const old = { data: new Uint8Array([1]) };
  const latest = { data: new Uint8Array([9]) };
  ws.entries.set("input.csv", old);
  const changes = ws.writeMany({ "input.csv": [2], "out.csv": [3], "concurrent.csv": [5] });
  ws.entries.set("concurrent.csv", latest);
  tx.onabort();
  await assert.rejects(changes, /quota exceeded/);
  assert.equal(ws.entries.get("input.csv"), old);
  assert.equal(ws.entries.get("concurrent.csv"), latest);
  assert.equal(ws.isFile("out.csv"), false);
});

// Set CROPSIMPY_TEST_RUNTIME to a built _runtime directory for this offline Pyodide check.
const runtime = process.env.CROPSIMPY_TEST_RUNTIME;
test("Web IDE scripts know their path and reload edited helpers on fresh runs", { skip: !runtime }, async () => {
  const { readFile } = await import("node:fs/promises");
  const { resolve } = await import("node:path");
  const { pathToFileURL } = await import("node:url");
  const { Session } = await import("./runtime/session.mjs");
  const indexURL = resolve(runtime, "pyodide") + "/";
  const { loadPyodide } = await import(pathToFileURL(indexURL + "pyodide.mjs"));
  const session = new Session({ loadPyodide, indexURL,
    load: async path => new Uint8Array(await readFile(resolve(runtime, path))), post() {} });
  const filename = "scripts/run me.py";
  const run = (value, code, fresh = true) => session.run({
    id: value, code, filename, cwd: "workspace", fresh, files: {
      [filename]: new TextEncoder().encode(code),
      "scripts/units.py": new TextEncoder().encode("amount = " + value),
      "station.py": new TextEncoder().encode("name = 'UY'"),
    },
  });
  const check = "import units, station, sys\nfrom pathlib import Path\n" +
    "assert Path(__file__) == Path.cwd() / 'scripts/run me.py'\n" +
    "assert sys.argv == [__file__] and station.name == 'UY'\n";
  await run(1, check + "remember = units.amount\nassert remember == 1");
  await run(2, check + "assert remember == units.amount == 1", false);
  await assert.rejects(run(3, check + "assert units.amount == 3\nraise ValueError('expected error')"),
    error => error.traceback.includes("expected error"));
  assert.equal(session.pyodide.runPython("import sys; not any('/workspace' in p for p in sys.path)"), true);
  await run(4, check + "assert units.amount == 4 and 'remember' not in globals()");
});
