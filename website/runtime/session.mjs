/*
 * A Python session: Pyodide with cropsimpy installed, ready to run the reader's code.
 *
 * Used by the web worker of the documentation and the Web IDE (worker.js), and by the build check
 * that runs every example (website/test_examples.mjs), so both run code the same way.
 *
 * What the code shows is sent with `post`: printed text, matplotlib figures, tables (see
 * webrun.py). In the Web IDE the code runs in a folder that mirrors the user's workspace, and the
 * files it creates or changes are sent back.
 */

const SUPPORT = "/home/pyodide/.webrun";
const HOME = "/home/pyodide";
const decoder = new TextDecoder();

/* Packages that a module needs without importing them by name in the user's code. */
const ALSO_NEEDS = { pandas: ["matplotlib"], seaborn: ["matplotlib", "pandas"] };

// Keep a closed numeric schema at the worker boundary, even when a script
// modifies objects in its own interpreter. This is a cross-check, not attestation.
function collectEvidence(observer) {
  let raw;
  try { raw = observer(); } finally { observer.destroy(); }
  if (typeof raw !== "string" || raw.length > 1024) return;
  const { seasons, plantingYears, unplanted, truncated } = JSON.parse(raw);
  if (!Number.isSafeInteger(seasons) || seasons < 0 || !Number.isSafeInteger(unplanted) ||
      unplanted < 0 || unplanted > seasons || !Array.isArray(plantingYears) ||
      plantingYears.length > Math.min(128, seasons - unplanted) ||
      !plantingYears.every((year, i) => Number.isInteger(year) && year >= 1 && year <= 9999 &&
        (!i || year > plantingYears[i - 1]))) return;
  return { seasons, plantingYears, unplanted, ...(truncated === true ? { truncated } : {}) };
}

export class Session {
  /**
   * @param {object} options
   * @param {Function} options.loadPyodide - Pyodide's loader.
   * @param {string} options.indexURL - Where Pyodide's files and packages are.
   * @param {(path: string) => Promise<Uint8Array>} options.load - Reads a runtime file.
   * @param {(message: object, transfer?: Transferable[]) => void} options.post - Receives output.
   */
  constructor({ loadPyodide, indexURL, load, post }) {
    this.loadPyodide = loadPyodide;
    this.indexURL = indexURL;
    this.load = load;
    this.post = post;
    this.current = null; // Id of the run in progress.
    this.namespace = null;
    this.interruptBuffer = null;
    this.ready = null;
    this.jedi = null;
  }

  start() {
    this.ready ??= this.#start().catch((error) => {
      this.ready = null; // Try again next time.
      throw error;
    });
    return this.ready;
  }

  async #start() {
    this.#status("Loading Python…");
    this.runtime = JSON.parse(decoder.decode(await this.load("runtime.json")));
    const pyodide = await this.loadPyodide({ indexURL: this.indexURL });
    this.pyodide = pyodide;

    this.#status("Installing cropsimpy…");
    // Into site-packages: by default the archive is unpacked in the working folder.
    const sitePackages = pyodide.runPython("import sysconfig; sysconfig.get_paths()['purelib']");
    // CPython in the worker loads the self-contained Emscripten side module on import.
    // Older sites and desktop bundles can still provide just the portable wheel.
    const install = async (wheel) => {
      pyodide.unpackArchive(await this.load(wheel), "wheel", { extractDir: sitePackages });
    };
    if (this.runtime.wasmWheel) {
      try {
        await install(this.runtime.wasmWheel);
        // Unpacking alone does not check that the browser can link the side module.
        pyodide.runPython('__import__("cropsimpy.core._cast") is not None');
      } catch (error) {
        console.warn("Could not install the accelerated cropsimpy wheel. Using Python.", error);
        this.#status("Using portable cropsimpy…");
        // A broken side module would still shadow the fallback after unpacking it.
        const suffix = pyodide.runPython("sysconfig.get_config_var('EXT_SUFFIX')");
        const binary = `${sitePackages}/cropsimpy/core/_cast${suffix}`;
        if (pyodide.FS.analyzePath(binary).exists) pyodide.FS.unlink(binary);
        await install(this.runtime.wheel);
      }
    } else {
      await install(this.runtime.wheel);
    }
    pyodide.FS.mkdirTree(SUPPORT);
    for (const name of ["webrun.py", "webrun_backend.py", "webrun_inputs.py"]) {
      pyodide.FS.writeFile(`${SUPPORT}/${name}`, await this.load(name));
    }
    pyodide.runPython(`import sys; sys.path.insert(0, ${JSON.stringify(SUPPORT)})`);
    this.webrun = pyodide.pyimport("webrun");
    this.inputs = pyodide.pyimport("webrun_inputs");
    this.findImports = pyodide.pyimport("pyodide.code").find_imports;
    this.webrun.setup((kind, payload) => this.#show(kind, payload), this.interruptBuffer ?? undefined);

    this.examples = await Promise.all(
      this.runtime.files.map(async (name) => [name, await this.load(`files/${name}`)]),
    );
    this.#streams();
    if (this.interruptBuffer) {
      pyodide.setInterruptBuffer(this.interruptBuffer);
    }
    this.#status("Ready");
  }

  /** The example files, as the Web IDE puts them in a new workspace: path -> bytes. */
  async exampleFiles() {
    await this.start();
    return Object.fromEntries(this.examples);
  }

  #status(text) {
    this.post({ type: "status", text });
  }

  #streams() {
    for (const stream of ["stdout", "stderr"]) {
      const streamDecoder = new TextDecoder();
      const write = (buffer) => {
        const text = streamDecoder.decode(buffer, { stream: true });
        if (text && this.current !== null) {
          this.post({ type: "output", id: this.current, stream, text });
        }
        return buffer.length;
      };
      if (stream === "stdout") {
        this.pyodide.setStdout({ write });
      } else {
        this.pyodide.setStderr({ write });
      }
    }
  }

  #show(kind, payload) {
    if (this.current === null) {
      return;
    }
    if (kind === "figure") {
      const png = payload instanceof Uint8Array ? payload : new Uint8Array(payload);
      this.post({ type: "figure", id: this.current, png }, [png.buffer]);
    } else if (kind === "table") {
      this.post({ type: "table", id: this.current, table: JSON.parse(payload) });
    }
  }

  async #loadPackages(code, pins) {
    const pyodide = this.pyodide;
    // The imports load only the packages this site serves. Pyodide's other packages (whose file
    // names are full addresses, see fetch_packages.mjs) come only with `%pip install`.
    this.served ??= new Set(
      Object.values(pyodide.lockfile.packages)
        .filter((entry) => !entry.file_name.includes("://"))
        .flatMap((entry) => entry.imports ?? []),
    );
    const imported = new Set(
      this.findImports(code)
        .toJs()
        .map((name) => name.split(".")[0]),
    );
    const extra = [...imported].flatMap((name) => ALSO_NEEDS[name] ?? []);
    const lines = [...imported, ...extra]
      .filter((name) => this.served.has(name) && !pins.has(name))
      .map((name) => `import ${name}`)
      .join("\n");
    await pyodide.loadPackagesFromImports(lines, {
      messageCallback: (message) => {
        if (message.startsWith("Loading")) {
          this.#status(message.replace(/^Loading /, "Loading packages: "));
        }
      },
      errorCallback: () => {},
    });
    if (imported.has("tqdm") && pyodide.loadedPackages.tqdm && !this.progressReady) {
      // Pyodide has no background threads. Keep tqdm's normal per-iteration updates.
      const cwd = pyodide.FS.cwd();
      try {
        pyodide.FS.chdir(SUPPORT); // Never import a workspace module during setup.
        pyodide.runPython("__import__('tqdm').tqdm.monitor_interval = 0");
        this.progressReady = true;
      } finally {
        pyodide.FS.chdir(cwd);
      }
    }
  }

  /**
   * Run code.
   *
   * @param {object} run
   * @param {number} run.id
   * @param {string} run.code
   * @param {string} [run.filename] - Shown in tracebacks.
   * @param {string} [run.cwd] - Working directory, relative to /home/pyodide.
   * @param {Record<string, Uint8Array>|null} [run.files] - The workspace (Web IDE), or null
   *   to put the example files in the working directory (documentation).
   * @param {boolean} [run.fresh] - Start from an empty namespace.
   * @param {boolean} [run.agent] - Include aggregate season evidence for an agent task.
   * @returns {Promise<{seconds: number, changed: object|null, deleted: string[], evidence?: object}>}
   */
  async run({ id, code, filename = "<exec>", cwd = "", files = null, linked = [], fresh = true, agent = false }) {
    await this.start();
    const { pyodide } = this;
    const directory = cwd ? `${HOME}/${cwd}` : HOME;

    if (files === null) {
      pyodide.FS.mkdirTree(directory);
      for (const [name, data] of this.examples) {
        pyodide.FS.writeFile(`${directory}/${name}`, data);
      }
    } else {
      pyodide.FS.chdir(HOME); // A folder cannot be removed while it is the working one.
      removeTree(pyodide.FS, directory);
      pyodide.FS.mkdirTree(directory);
      writeTree(pyodide.FS, directory, files);
    }
    pyodide.FS.chdir(directory);

    const pip = pipCommands(code);
    code = pip.code;
    if (pip.found) {
      await pyodide.loadPackage("micropip", { messageCallback: () => {} });
    }
    await this.#loadPackages(code, pip.pins);
    if (fresh || this.namespace === null) {
      this.namespace?.destroy();
      this.namespace = pyodide.toPy({ __name__: "__main__" });
    }
    if (this.interruptBuffer) {
      this.interruptBuffer.fill(0);
    }

    // Emscripten WORKERFS serves Blob slices synchronously in the worker. The
    // browser never copies the whole CSV into WebAssembly memory or IndexedDB.
    const mount = `${directory}/linked`;
    if (linked.length) {
      if (linked.some(({ name }) => !/^[^/\\]+\.(csv|tsv)$/i.test(name))) {
        throw new Error("Invalid linked input name.");
      }
      pyodide.FS.mkdir(mount);
      pyodide.FS.mount(pyodide.FS.filesystems.WORKERFS, { blobs: linked }, mount);
    }
    this.current = id;
    this.#status("Running…");
    const started = performance.now();
    let restore, observer, evidence;
    try {
      if (files !== null && agent) {
        // Set up before adding workspace directories to the import path.
        try { observer = this.webrun.observe_simulations(); } catch { /* optional on older builds */ }
      }
      if (files !== null) {
        // A new globals dict alone does not invalidate imported workspace helpers.
        // Keep installed packages warm. Match the native script path and argv.
        this.prepareScript ??= pyodide.runPython(`
def _prepare_script(script, fresh):
    import importlib, os, sys
    root = os.getcwd()
    if fresh:
        for name, module in list(sys.modules.items()):
            source = getattr(module, "__file__", None)
            if isinstance(source, str) and source.startswith(root + "/"):
                sys.modules.pop(name, None)
    importlib.invalidate_caches()
    previous = sys.path[:], sys.argv
    sys.path[1:1] = [os.path.dirname(script), root]
    sys.argv = [script]
    def restore():
        sys.path, sys.argv = previous
    return restore
_prepare_script`);
        const script = `${directory}/${filename}`;
        this.namespace.set("__file__", script);
        restore = this.prepareScript(script, fresh);
      }
      const value = await pyodide.runPythonAsync(code, { globals: this.namespace, filename });
      this.webrun.finish(value);
      value?.destroy?.();
    } catch (error) {
      try {
        this.webrun.flush_figures(); // What was drawn before the error.
      } catch {
        // Nothing more to show.
      }
      throw new RunError(error, filename);
    } finally {
      this.current = null;
      if (observer) {
        // Never mask a script error or skip restoring the workspace.
        try { evidence = collectEvidence(observer); } catch { /* evidence unavailable */ }
      }
      if (restore) {
        try { restore(); } finally { restore.destroy(); }
      }
      if (linked.length) {
        pyodide.FS.chdir(directory);
        pyodide.FS.unmount(mount);
        pyodide.FS.rmdir(mount);
      }
      this.#status("Ready");
    }
    const seconds = (performance.now() - started) / 1000;

    if (files === null) {
      return { seconds, changed: null, deleted: [] };
    }
    const after = readTree(pyodide.FS, directory);
    const changed = {};
    for (const [path, data] of Object.entries(after)) {
      if (!(path in files) || !sameBytes(files[path], data)) {
        changed[path] = data;
      }
    }
    const deleted = Object.keys(files).filter((path) => !(path in after));
    return { seconds, changed, deleted, ...(evidence ? { evidence } : {}) };
  }

  async input({ request }) {
    await this.start();
    const result = JSON.parse(this.inputs.edit_json(JSON.stringify(request)));
    if (result.error) throw new Error(result.error);
    return result.value;
  }

  async #jedi(method, { code, line, column, filename }, ...rest) {
    await this.start();
    this.jedi ??= this.pyodide.loadPackage("jedi", { messageCallback: () => {} });
    await this.jedi;
    // A JavaScript null would reach Python as jsnull, not None: leave it undefined.
    return JSON.parse(this.webrun[method](code, line, column, filename ?? undefined, ...rest));
  }

  complete(request) {
    return this.#jedi("complete", request);
  }

  describe(request) {
    return this.#jedi("describe", request, request.name);
  }

  help(request) {
    return this.#jedi("help_at", request);
  }

  signatures(request) {
    return this.#jedi("signatures", request);
  }
}

/** A Python exception, with the traceback cut to the frames of the user's code. */
export class RunError extends Error {
  constructor(error, filename) {
    const message = String(error?.message ?? error);
    super(message);
    this.fromPython = typeof error?.type === "string";
    this.pythonType = error?.type ?? null;
    this.traceback = this.fromPython ? tidyTraceback(message, filename) : message;
  }
}

export function tidyTraceback(message, filename) {
  const lines = message.split("\n");
  const first = lines.findIndex((line) => line.includes(`File "${filename}"`));
  if (first < 0) {
    return message.trimEnd();
  }
  return ["Traceback (most recent call last):", ...lines.slice(first)].join("\n").trimEnd();
}

/**
 * `%pip install name …` lines (or `!pip install`, as in Jupyter) become calls of
 * webrun.pip_install, on the same line so that the line numbers of tracebacks stay right.
 * Options (words that start with "-") and a trailing comment are ignored.
 */
const PIP_LINE = /^([ \t]*)[%!]pip[ \t]+install\b(.*)$/gm;

export function pipCommands(code) {
  let found = false;
  const pins = new Set();
  const converted = code.replace(PIP_LINE, (_, indent, rest) => {
    found = true;
    const requirements = rest
      .split("#")[0]
      .split(/\s+/)
      .map((word) => word.replace(/^["']|["']$/g, ""))
      .filter((word) => word && !word.startsWith("-"));
    // A bundled wheel loaded ahead of a version pin would mask that request in micropip.
    for (const requirement of requirements) {
      const match = /^([A-Za-z0-9_.-]+)[=<>!~]/.exec(requirement);
      if (match) pins.add(match[1].toLowerCase());
    }
    return `${indent}await __import__("webrun").pip_install(${JSON.stringify(requirements)})`;
  });
  return { code: converted, found, pins };
}

function removeTree(FS, path) {
  let stat;
  try {
    stat = FS.lstat(path);
  } catch {
    return;
  }
  if (FS.isDir(stat.mode)) {
    for (const name of FS.readdir(path)) {
      if (name !== "." && name !== "..") {
        removeTree(FS, `${path}/${name}`);
      }
    }
    FS.rmdir(path);
  } else {
    FS.unlink(path);
  }
}

function writeTree(FS, root, files) {
  for (const [path, data] of Object.entries(files)) {
    const slash = path.lastIndexOf("/");
    if (slash > 0) {
      FS.mkdirTree(`${root}/${path.slice(0, slash)}`);
    }
    FS.writeFile(`${root}/${path}`, data);
  }
}

function readTree(FS, root, prefix = "", out = {}) {
  for (const name of FS.readdir(prefix ? `${root}/${prefix}` : root)) {
    if (name === "." || name === ".." || name === "__pycache__") {
      continue;
    }
    const relative = prefix ? `${prefix}/${name}` : name;
    const stat = FS.stat(`${root}/${relative}`);
    if (FS.isDir(stat.mode)) {
      readTree(FS, root, relative, out);
    } else {
      out[relative] = FS.readFile(`${root}/${relative}`);
    }
  }
  return out;
}

function sameBytes(a, b) {
  if (a.length !== b.length) {
    return false;
  }
  for (let i = 0; i < a.length; i += 1) {
    if (a[i] !== b[i]) {
      return false;
    }
  }
  return true;
}
