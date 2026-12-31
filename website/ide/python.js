/*
 * The Web IDE's connection to Python: the web worker of the site (/_runtime/worker.js), which
 * runs Pyodide with cropsimpy in this browser.
 *
 * When the page is cross-origin isolated, a run is stopped by interrupting Python (it raises
 * KeyboardInterrupt) and the session, with its loaded packages, survives. Otherwise, or when the
 * code does not respond, the worker is restarted.
 */

const WORKER = new URL("../_runtime/worker.js?v=5", import.meta.url);
const EXPERIMENTS = new Map([
  ["RI", "DTSP8502.RIX"],
  ["SG", "ITHY8001.SGX"],
  ["RY", "JKBG1101.RYX"],
  ["WH", "KSAS8101.WHX"], ["BA", "IEBR8201.BAX"], ["MZ", "UFGA8201.MZX"],
  ["SB", "CLMO8501.SBX"], ["CN", "NOTH1201.CNX"],
]);

const GENOTYPES = new Map([
  ["WHCRP", "WHCRP048"], ["BACRP", "BACRP048"],
  ["RI", "RICER048"],
  ["SG", "SGCER048"],
  ["RY", "RYCER048"],
  ["WH", "WHCER048"], ["WHAPS", "WHAPS048"], ["BA", "BACER048"], ["MZ", "MZCER048"], ["MZIXM", "MZIXM048"],
  ["SB", "SBGRO048"], ["CN", "CNGRO048"],
]);

export class Python extends EventTarget {
  constructor() {
    super();
    this.worker = null;
    this.nextId = 1;
    this.pending = new Map(); // id -> {resolve, reject, kind}
    this.running = null; // id of the run in progress
    this.state = "stopped"; // stopped | starting | ready | running
    this.interrupt = null;
  }

  #emit(type, detail) {
    this.dispatchEvent(new CustomEvent(type, { detail }));
  }

  #setState(state, text) {
    this.state = state;
    this.#emit("state", { state, text });
  }

  start() {
    if (this.worker) {
      return;
    }
    if (window.cropsimpyDesktop) {
      this.worker = window.cropsimpyDesktop.connect((message) => {
        if (message.type === "fatal") this.#fail(message.text);
        else this.#receive(message);
      });
      this.#setState("starting", "Starting native Python…");
      this.worker.postMessage({ type: "start" });
      return;
    }
    this.worker = new Worker(WORKER, { type: "module", name: "python" });
    this.worker.onmessage = ({ data }) => this.#receive(data);
    this.worker.onerror = (event) => {
      if (this.state !== "starting") {
        event.preventDefault(); // A late error of an interrupted run: Python is still there.
        return;
      }
      this.#emit("output", {
        stream: "stderr",
        text: `Python could not start: ${event.message ?? "the worker failed"}\n`,
      });
      this.#fail("Python could not start");
    };
    if (self.crossOriginIsolated && typeof SharedArrayBuffer === "function") {
      // Index 0 is Pyodide's interrupt; index 1 tells sleeping code that Stop was pressed.
      this.interrupt = new Uint8Array(new SharedArrayBuffer(2));
      this.worker.postMessage({ type: "init", interruptBuffer: this.interrupt.buffer });
    } else {
      this.interrupt = null;
    }
    this.#setState("starting", "Loading Python…");
    this.worker.postMessage({ type: "start" });
  }

  #fail(text) {
    for (const { reject } of this.pending.values()) {
      reject(new Error(text));
    }
    this.pending.clear();
    this.running = null;
    this.worker?.terminate();
    this.worker = null;
    this.#setState("stopped", text);
  }

  #receive(message) {
    const { type, id } = message;
    if (type === "status") {
      if (this.state !== "running") {
        const ready = message.text === "Ready";
        this.#setState(ready ? "ready" : "starting", message.text);
      } else if (message.text !== "Ready") {
        this.#emit("state", { state: "running", text: message.text });
      }
      return;
    }
    if (type === "output" || type === "figure" || type === "table") {
      this.#emit(type, message);
      return;
    }
    const waiting = this.pending.get(id);
    if (!waiting) {
      return;
    }
    this.pending.delete(id);
    if (type === "done" || type === "error") {
      this.running = null;
      this.#setState("ready", "Ready");
    }
    waiting.resolve(message);
  }

  /**
   * Run code. Resolves with the worker's "done" or "error" message.
   * @param {{code: string, filename: string, files: object, fresh: boolean, agent?: boolean}} run
   */
  run({ code, filename, files, linked = [], fresh, agent = false }) {
    this.start();
    const id = this.nextId;
    this.nextId += 1;
    this.running = id;
    if (this.interrupt) {
      this.interrupt.fill(0);
    }
    this.#setState("running", "Running…");
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject, kind: "run" });
      try {
        this.worker.postMessage({ type: "run", id, code, filename, cwd: "workspace", files, linked, fresh, agent });
      } catch (error) {
        this.#receive({ type: "error", id, text: String(error.message || error) });
      }
    });
  }

  /** Stop the run in progress. */
  async stop() {
    if (this.running === null) {
      return;
    }
    const id = this.running;
    if (this.interrupt) {
      // First the flag that sleeping code checks (webrun.py): an interrupt that arrives while
      // Python sleeps is lost in the event loop and leaves the sleep hanging. Then, for code
      // that computes without sleeping, Pyodide's interrupt.
      this.interrupt[1] = 1;
      const ended = () => this.running !== id;
      await new Promise((resolve) => setTimeout(resolve, 300));
      if (ended()) {
        return;
      }
      this.interrupt[0] = 2; // SIGINT
      const stopped = await new Promise((resolve) => {
        const check = setInterval(() => {
          if (this.running !== id) {
            clearInterval(check);
            resolve(true);
          }
        }, 50);
        setTimeout(() => {
          clearInterval(check);
          resolve(this.running !== id);
        }, 2000);
      });
      if (stopped) {
        return;
      }
    }
    this.restart("The run was stopped and Python restarted.");
  }

  restart(reason = "Python restarted.") {
    const waiting = this.running !== null ? this.pending.get(this.running) : null;
    this.worker?.terminate();
    this.worker = null;
    for (const [id, entry] of this.pending) {
      if (entry.kind === "run") {
        entry.resolve({ type: "error", id, text: `KeyboardInterrupt\n${reason}`, stopped: true });
      } else if (entry.kind === "input") {
        entry.reject(new Error(reason));
      } else {
        entry.resolve({ type: "reply", id, value: null });
      }
    }
    this.pending.clear();
    this.running = null;
    void waiting;
    this.start();
  }

  /** Use cropsimpy's input readers and writers without running a cell or changing the workspace. */
  async input(request) {
    this.start();
    if (request.action === "new" && ["experiment", "cultivar"].includes(request.kind)) {
      const genotype = request.kind === "cultivar";
      const template = (genotype ? GENOTYPES : EXPERIMENTS).get(request.crop || "WH");
      if (!template) throw new Error("Choose a supported crop.");
      const suffix = request.path?.match(/\.(cul|eco)$/i)?.[0].toUpperCase();
      if (genotype && !suffix) throw new Error("Choose a .CUL or .ECO file.");
      const name = genotype ? template + suffix : template;
      const file = await fetch(new URL(`../_runtime/files/${name}`, import.meta.url));
      if (!file.ok) throw new Error(`Could not load the ${name} example.`);
      request = { ...request, text: await file.text() };
    }
    if (!this.worker) throw new Error("Python is unavailable. Try again.");
    const id = this.nextId++;
    return new Promise((resolve, reject) => {
      this.pending.set(id, {
        resolve: (message) => {
          if (message.error || !message.value) {
            reject(new Error(message.error || "Python could not read this input."));
          } else {
            resolve(message.value);
          }
        },
        reject,
        kind: "input",
      });
      try {
        this.worker.postMessage({ type: "input", id, request });
      } catch (error) {
        this.pending.delete(id);
        reject(error);
      }
    });
  }

  /** Ask the editor's questions (completions, help, signatures); null when Python is busy. */
  ask(type, payload, timeout = 8000) {
    if (this.state !== "ready" || !this.worker) {
      return Promise.resolve(null);
    }
    const id = this.nextId;
    this.nextId += 1;
    return new Promise((resolve, reject) => {
      this.pending.set(id, {
        resolve: (message) => resolve(message.value ?? null),
        reject,
        kind: "ask",
      });
      this.worker.postMessage({ type, id, ...payload });
      setTimeout(() => {
        if (this.pending.has(id)) {
          this.pending.delete(id);
          resolve(null);
        }
      }, timeout);
    });
  }
}
