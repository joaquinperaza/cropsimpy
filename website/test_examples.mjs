/*
 * Runs every example of the site the way the browser runs them, and fails if one fails.
 *
 * The examples are the ```pyrun blocks of the package's docstrings and of the Markdown pages
 * (run in a folder with the example files, as the documentation does), and the examples of the
 * Web IDE (run in a workspace whose data/ folder holds the example files, as the IDE does).
 * They run with the same session code as the browser (runtime/session.mjs), with Pyodide and the
 * packages served by the site.
 *
 * Usage: node test_examples.mjs <runtime folder> <docs folder> <IDE examples folder>
 */

import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { join, resolve } from "node:path";
import { pathToFileURL } from "node:url";

const [runtimeDir, docsDir, ideDir] = process.argv.slice(2).map((path) => resolve(path));
const { loadPyodide } = await import(pathToFileURL(join(runtimeDir, "pyodide/pyodide.mjs")));
const { Session } = await import(pathToFileURL(join(runtimeDir, "session.mjs")));

const outputs = [];
const session = new Session({
  loadPyodide,
  indexURL: join(runtimeDir, "pyodide/"),
  load: async (path) => new Uint8Array(readFileSync(join(runtimeDir, path))),
  post: (message) => outputs.push(message),
});
await session.start();
const { wheel, wasmWheel } = session.runtime;
assert.match(wheel, /-py3-none-any\.whl$/);
assert.match(wasmWheel, /-pyemscripten_\d+_\d+_wasm32\.whl$/);
assert.equal(
  session.pyodide.runPython(`
from cropsimpy.core import acceleration, fortran
from cropsimpy.crops import utils
from cropsimpy.crops.crgro import _power
acceleration.ENABLED and fortran.single is acceleration.native.single and (
    utils.tabex_real is acceleration.native.tabex_real and _power.exp_real is acceleration.native.exp_real
)
`),
  true,
  "The Web IDE must load and use the Pyodide extension",
);
console.log(`PASS Pyodide accelerator: ${wasmWheel}`);

// Cropy scripts cannot rely on a prior interactive install or an external package URL.
assert.ok(session.runtime.packages.includes("tqdm"));
assert.doesNotMatch(session.pyodide.lockfile.packages.tqdm.file_name, /:\/\//);
await session.run({
  id: 0, filename: "progress.py", cwd: "workspace", files: {}, agent: true,
  code: "from tqdm import tqdm\nassert sum(tqdm(range(4))) == 6",
});
const progress = outputs.filter(m => m.type === "output" && m.stream === "stderr").map(m => m.text).join("");
assert.match(progress, /100%/);
assert.doesNotMatch(progress, /TqdmMonitorWarning/);
console.log("PASS Web IDE agent progress without a package install");

/* The examples in the docstrings, read from the installed package. */
const fromDocstrings = JSON.parse(
  session.pyodide.runPython(`
import importlib, inspect, json, pkgutil, re, textwrap

import cropsimpy

FENCE = re.compile(r"^([ \\t]*)\`\`\`pyrun[ \\t]*\\n(.*?)^\\1\`\`\`[ \\t]*$", re.S | re.M)


def documented(module):
    yield module.__name__, module.__doc__
    for name, value in vars(module).items():
        if getattr(value, "__module__", None) != module.__name__:
            continue
        if inspect.isclass(value):
            yield f"{module.__name__}.{name}", value.__doc__
            for member, attribute in vars(value).items():
                function = getattr(attribute, "__func__", attribute)
                if inspect.isfunction(function):
                    yield f"{module.__name__}.{name}.{member}", function.__doc__
        elif inspect.isfunction(value):
            yield f"{module.__name__}.{name}", value.__doc__


examples = []
modules = [cropsimpy] + [
    importlib.import_module(info.name)
    for info in pkgutil.walk_packages(cropsimpy.__path__, "cropsimpy.")
]
for module in modules:
    for name, doc in documented(module):
        for match in FENCE.finditer(inspect.cleandoc(doc or "")):
            examples.append([name, textwrap.dedent(match.group(2))])
json.dumps(examples)
`),
);

function markdownFiles(folder) {
  return readdirSync(folder, { withFileTypes: true }).flatMap((entry) => {
    const path = join(folder, entry.name);
    if (entry.isDirectory()) {
      return markdownFiles(path);
    }
    return entry.name.endsWith(".md") ? [path] : [];
  });
}

const fromPages = markdownFiles(docsDir).flatMap((path) => {
  const text = readFileSync(path, "utf8");
  return [...text.matchAll(/^```pyrun(?:[ \t]+\{[^}\n]*\})?[ \t]*\n([\s\S]*?)^```[ \t]*$/gm)].map((match) => [
    path.slice(docsDir.length + 1),
    match[1],
  ]);
});

const docs = [...fromDocstrings, ...fromPages].map(([name, code]) => ({ name, code, ide: false }));
const manifest = JSON.parse(readFileSync(join(ideDir, "examples.json"), "utf8"));
const ide = manifest.examples.map((example) => ({
  name: `ide/${example.file}`,
  code: readFileSync(join(ideDir, example.file), "utf8"),
  ide: true,
}));
if (docs.length === 0 || ide.length === 0) {
  console.error("No examples were found.");
  process.exit(1);
}

const dataFiles = Object.fromEntries(
  Object.entries(await session.exampleFiles()).map(([name, data]) => [`data/${name}`, data]),
);

// The IDE examples run in a session of their own, started afresh as a reader's browser starts
// it: the session above has imported every module of the package to read the docstrings.
const ideSession = new Session({
  loadPyodide,
  indexURL: join(runtimeDir, "pyodide/"),
  load: async (path) => new Uint8Array(readFileSync(join(runtimeDir, path))),
  post: (message) => outputs.push(message),
});

let failed = 0;
let id = 0;
for (const example of [...docs, ...ide]) {
  outputs.length = 0;
  id += 1;
  const run = example.ide
    ? { id, code: example.code, filename: example.name, cwd: "workspace", files: dataFiles }
    : { id, code: example.code };
  try {
    const result = await (example.ide ? ideSession : session).run(run);
    const kinds = (type) => outputs.filter((message) => message.type === type).length;
    const lines = outputs
      .filter((message) => message.type === "output")
      .map((message) => message.text)
      .join("")
      .split("\n")
      .filter(Boolean).length;
    const files = result.changed ? Object.keys(result.changed).length : 0;
    console.log(
      `ok    ${example.name}  (${result.seconds.toFixed(2)} s, ${lines} lines, ` +
        `${kinds("figure")} figures, ${kinds("table")} tables, ${files} files written)`,
    );
    if (lines + kinds("figure") + kinds("table") === 0) {
      console.log("      warning: the example shows nothing");
    }
  } catch (error) {
    failed += 1;
    console.log(`FAIL  ${example.name}`);
    console.log(String(error.traceback ?? error.message ?? error).split("\n").slice(-12).join("\n"));
  }
}

const total = docs.length + ide.length;
console.log(`${total - failed} of ${total} examples ran (${docs.length} documentation, ${ide.length} IDE).`);
process.exit(failed ? 1 : 0);
