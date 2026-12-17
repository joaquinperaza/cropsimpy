// Set CROPSIMPY_TEST_RUNTIME to a built _runtime directory for this offline Pyodide test.
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { resolve } from "node:path";
import test from "node:test";
import { pathToFileURL } from "node:url";
import { Session } from "./runtime/session.mjs";

const runtime = process.env.CROPSIMPY_TEST_RUNTIME;
test("only agent runs report completed seasons, even when the script prints misleading totals", { skip: !runtime }, async () => {
  const indexURL = resolve(runtime, "pyodide") + "/";
  const { loadPyodide } = await import(pathToFileURL(indexURL + "pyodide.mjs"));
  const session = new Session({ loadPyodide, indexURL,
    load: async path => new Uint8Array(await readFile(path === "webrun.py"
      ? new URL("./runtime/webrun.py", import.meta.url) : resolve(runtime, path))), post() {} });
  const files = Object.fromEntries(Object.entries(await session.exampleFiles()).map(([path, bytes]) => ["data/" + path, bytes]));
  let id = 0;
  const run = (code, agent = true) => session.run({ id: ++id, code, agent,
    files, filename: "user.py", cwd: "workspace" });
  const crop = `
from cropsimpy.core.simulation import simulate
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather
exp = Experiment.from_filex("data/IEBR8201.BAX")
cv = Cultivar.from_cul("data/BACER048.CUL", exp.cultivar(exp.treatment(1).cu).ingeno)
for treatment in [1, 3]:
    result = simulate(exp, treatment, weather=Weather.from_wth("data/IEBR8201.WTH", "data/IEBR8301.WTH"),
        soil=Soil.from_sol("data/IB.SOL", "IBBA980008"), cultivar=cv,
        ecotype=Ecotype.from_eco("data/BACER048.ECO", cv.eco),
        species=Species.from_spe("data/BACER048.SPE"), outputs={"Summary.OUT"})
print("27 seasons, 1966-1992")
`;
  const empty = { seasons: 0, plantingYears: [], unplanted: 0 };
  assert.deepEqual((await run(crop)).evidence, { ...empty, seasons: 2, plantingYears: [1982] });
  assert.deepEqual((await run("print('simulated 12 seasons')")).evidence, empty);
  assert.ok(!("evidence" in await run("print('hello')", false)));
  await assert.rejects(run("raise ValueError('original error')"), e => e.traceback.includes("original error"));
  const py = session.pyodide;
  assert.equal(py.runPython("import sys; all(sys.monitoring.get_tool(i) is None for i in (3, 4))"), true);

  // If the interpreter is already instrumented, never reserve its tools or block the run.
  py.runPython("for i in (3, 4): sys.monitoring.use_tool_id(i, 'test-id')");
  assert.ok(!("evidence" in await run("print('runs normally')")));
  assert.equal(py.runPython("all(sys.monitoring.get_tool(i) == 'test-id' for i in (3, 4))"), true);
  py.runPython("for i in (3, 4): sys.monitoring.free_tool_id(i)");
  assert.deepEqual((await run("pass")).evidence, empty);

  // The observer runs in the same interpreter. Do not forward arbitrary fields
  // or let failures in its cleanup mask the script's actual exception.
  py.runPython(`import webrun
webrun.observe_simulations = lambda: lambda: '{"seasons":0,"plantingYears":[],"unplanted":0,"note":"private"}'`);
  assert.deepEqual((await run("pass")).evidence, empty);
  py.runPython("webrun.observe_simulations = lambda: lambda: 1 / 0");
  assert.ok(!("evidence" in await run("pass")));
  await assert.rejects(run("raise ValueError('script failed')"), e => e.traceback.includes("script failed"));
});
