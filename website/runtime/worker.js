/*
 * Runs Python for the documentation's live examples and for the Web IDE.
 *
 * A module web worker that keeps one Python session (session.mjs): Pyodide, CPython compiled to
 * WebAssembly, with the real cropsimpy wheel. Nothing runs on a server and nothing is fetched
 * from another site: everything is served from the folder this script is in.
 *
 * Messages it receives:
 *   {id, code}                                   run code (documentation)
 *   {type: "run", id, code, filename, cwd, files, fresh}   run code in the workspace (Web IDE)
 *   {type: "init", interruptBuffer}              a SharedArrayBuffer to interrupt a run
 *   {type: "start"}                              load Python now
 *   {type: "examples", id}                       the example files, for a new workspace
 *   {type: "input", id, request}                 read or write a model input
 *   {type: "complete" | "help" | "signatures", id, code, line, column}
 *   {type: "describe", id, code, line, column, name}   document one of the completions
 *
 * Messages it sends: status, output, figure, table, done (with the files a run changed),
 * error, reply (to examples and to the editor's questions).
 */

import { loadPyodide } from "./pyodide/pyodide.mjs";
import { Session } from "./session.mjs?v=5";

const BASE = new URL("./", self.location.href);

async function load(path) {
  // Local builds can change the wheel without changing its package version.
  const response = await fetch(new URL(path, BASE), { cache: "no-cache" });
  if (!response.ok) {
    throw new Error(`Could not load ${path} (${response.status})`);
  }
  return new Uint8Array(await response.arrayBuffer());
}

const session = new Session({
  loadPyodide,
  indexURL: new URL("pyodide/", BASE).href,
  load,
  post: (message, transfer = []) => self.postMessage(message, transfer),
});

const OLD_BROWSER =
  "\n\nThis browser could not run Python. The live examples need a recent version of Chrome, " +
  "Edge, Firefox or Safari.";

async function handle(message) {
  const type = message.type ?? "run";
  const { id } = message;
  try {
    if (type === "start") {
      await session.start();
    } else if (type === "run") {
      const result = await session.run(message);
      const transfer = Object.values(result.changed ?? {}).map((data) => data.buffer);
      self.postMessage({ type: "done", id, ...result }, transfer);
    } else if (type === "examples") {
      const files = await session.exampleFiles();
      self.postMessage({ type: "reply", id, value: files });
    } else if (type === "input" || type === "complete" || type === "describe" || type === "help" || type === "signatures") {
      self.postMessage({ type: "reply", id, value: await session[type](message) });
    }
  } catch (error) {
    if (type === "run") {
      const text = error.fromPython ? error.traceback : `${error.message ?? error}${OLD_BROWSER}`;
      self.postMessage({ type: "error", id, text, pythonType: error.pythonType ?? null });
    } else {
      self.postMessage({ type: "reply", id, value: null, error: String(error?.message ?? error) });
    }
  }
}

let queue = Promise.resolve(); // One message at a time, in order.

self.onmessage = ({ data }) => {
  if (data.type === "init") {
    session.interruptBuffer = new Uint8Array(data.interruptBuffer);
    return;
  }
  queue = queue.then(() => handle(data));
};

// An interrupted run can leave callbacks of Python's event loop that fail later (time.sleep
// waiting when Stop was pressed). They are not the user's errors: keep them out of the page.
self.addEventListener("error", (event) => event.preventDefault());
self.addEventListener("unhandledrejection", (event) => event.preventDefault());
