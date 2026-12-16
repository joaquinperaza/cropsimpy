// node --test website/test_cropy_search.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { workspaceTools } from "./ide/cropy-tools.js";

const { examples } = JSON.parse(readFileSync(new URL("./ide/examples/examples.json", import.meta.url)));
const runtime = { files: ["NOTH1201.WTH", "NOTH1201.CNX", "NO.SOL", "KSAS8101.WHX"] };

test("search the catalog in English and Spanish, allowing partial matches without loading scripts", async t => {
  const network = t.mock.method(globalThis, "fetch", () => assert.fail("Unexpected request"));
  const { call } = workspaceTools({ runtime, examples });
  const scripts = async query => (await call("list_examples", { query })).scripts.map(s => s.path);
  for (const query of ["Rotación", "cultivos antecesores", "experiment crop rotation"]) {
    assert.equal((await scripts(query))[0], "scripts/crop_sequence.py", query);
  }
  for (const query of ["fecha siembra fertilizante", "fechas de siembra y dosis de N",
    "sowing dates nitrogen 2027", "fecha siembra grilla trigo"]) {
    assert.equal((await scripts(query))[0], "scripts/wheat_sowing_date_nitrogen.py", query);
  }
  const crops = await scripts("soybean maize wheat");
  assert.ok(crops.slice(0, 3).includes("scripts/crop_sequence.py"));
  assert.ok(crops.includes("scripts/soybean_first_simulation.py"));
  assert.deepEqual(crops, await scripts("soja maíz trigo"));
  assert.ok((await scripts("matriz de escenarios")).includes("scripts/wheat_sowing_date_nitrogen.py"));
  assert.equal((await scripts("editar clima"))[0], "scripts/barley_rain_and_warming.py");
  assert.equal((await scripts("riego maíz"))[0], "scripts/maize_irrigation_scenarios.py");
  assert.equal((await scripts("agua del suelo trigo"))[0], "scripts/wheat_soil_water.py");
  assert.equal((await scripts("colza nitrógeno"))[0], "scripts/canola_nitrogen_response.py");
  assert.deepEqual(await scripts("scripts/weather_stream.py"), ["scripts/weather_stream.py"]);
  assert.deepEqual(await scripts("unknown-symbol-zzz"), []);
  assert.deepEqual((await call("list_examples", { query: "data/NOTH1201.CNX" })).data, ["data/NOTH1201.CNX"]);
  assert.equal(network.mock.callCount(), 0);
});

test("catalog limits and truncation still apply after ranking, including the last exact hit", async () => {
  const files = Array.from({ length: 90 }, (_, i) => "field" + i + ".WTH");
  const examples = files.map((file, i) => ({ file: "run" + i + ".py", title: "Wheat", crop: "wheat" }));
  examples.at(-1).title = "Wheat irrigation";
  const { call } = workspaceTools({ runtime: { files }, examples });
  const all = await call("list_examples");
  assert.equal(all.scripts.length, 25);
  assert.equal(all.data.length, 80);
  assert.equal(all.truncated, true);
  const part = await call("list_examples", { query: "field89.WTH wheat irrigation WTH" });
  assert.equal(part.scripts.length, 25);
  assert.equal(part.scripts[0].path, "scripts/run89.py");
  assert.equal(part.data.length, 80);
  assert.equal(part.data[0], "data/field89.WTH");
  assert.equal(part.truncated, true);
});
