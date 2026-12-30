// One private CPython interpreter per editor window. The renderer never chooses the
// executable, the working directory or the subprocess arguments.
const { spawn, spawnSync } = require("node:child_process");
const { mkdtempSync, rm } = require("node:fs");
const { tmpdir } = require("node:os");
const path = require("node:path");
const { createInterface } = require("node:readline");

function startSession(resources, post) {
  const windows = process.platform === "win32";
  const python = path.join(resources, "python", windows ? "python.exe" : "bin/python3.13");
  const cwd = mkdtempSync(path.join(tmpdir(), "cropsimpy-"));
  const child = spawn(python, ["-I", "-u", "-B", "-X", "utf8", path.join(resources, "runner.py")], {
    cwd, detached: !windows, windowsHide: true, stdio: "pipe",
  });
  let closed = false;
  let diagnostic = "";
  function fail(error) {
    if (closed) return;
    post({ type: "fatal", text: error.message || String(error) });
    stop();
  }
  child.on("error", fail);
  child.stdin.on("error", fail);
  child.stderr.setEncoding("utf8");
  child.stderr.on("data", (s) => { diagnostic = (diagnostic + s).slice(-4096); });
  createInterface({ input: child.stdout, crlfDelay: Infinity }).on("line", (line) => {
    if (closed) return;
    try {
      const event = JSON.parse(line);
      if (event.type === "done") {
        event.changed = Object.fromEntries(Object.entries(event.changed).map(([key, value]) =>
          [key, Uint8Array.from(Buffer.from(value, "base64"))]));
      }
      if (event.type === "figure") event.png = Uint8Array.from(Buffer.from(event.png, "base64"));
      post(event);
    } catch (error) {
      fail(error);
    }
  });
  child.once("close", (code) => {
    if (!closed) fail(new Error(diagnostic || "Python stopped unexpectedly (exit " + code + ")."));
    rm(cwd, { recursive: true, force: true, maxRetries: 4 }, () => {});
  });
  function stop() {
    if (closed) return;
    closed = true;
    if (!child.pid || child.exitCode !== null || child.signalCode !== null) return;
    if (windows) {
      const kill = path.join(process.env.SystemRoot, "System32", "taskkill.exe");
      const result = spawnSync(kill, ["/T", "/PID", String(child.pid), "/F"], {
        windowsHide: true, timeout: 4000, stdio: "ignore",
      });
      if (result.status !== 0) child.kill();
    } else {
      try { process.kill(-child.pid, "SIGKILL"); } catch { child.kill(); }
    }
  }
  function send(message) {
    if (closed || !["run", "input", "complete", "describe", "help", "signatures"].includes(message.type)) return;
    try {
      if (message.type === "run") {
        message.files = Object.fromEntries(Object.entries(message.files).map(([key, bytes]) =>
          [key, Buffer.from(bytes).toString("base64")]));
      }
      child.stdin.write(JSON.stringify(message) + "\n");
    } catch (error) {
      fail(error);
    }
  }
  return { send, stop };
}
module.exports = { startSession };
