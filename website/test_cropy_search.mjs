// node --test website/test_cropy_search.mjs
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { lookupReference, rankedExamples, sdkExamples, sdkTerms } from "./ide/cropy-reference.js";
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

test("a transposed letter is resolved from vocabulary rather than named exceptions", () => {
  for (const [typo, word] of [["miaze", "maize"], ["trgio", "trigo"], ["braley", "barley"],
    ["nitroegn", "nitrogen"]]) {
    assert.deepEqual(sdkTerms(typo), sdkTerms(word));
  }
  assert.deepEqual([...sdkTerms("WeatherDay.tmxa")], ["weatherday.tmxa"]);
});

test("rank transferable operations, matching site and real SDK symbols from this build", async t => {
  const folder = mkdtempSync(join(tmpdir(), "cropy-ranked-"));
  t.after(() => rmSync(folder, { recursive: true, force: true }));
  const script = fileURLToPath(new URL("./build_reference.py", import.meta.url));
  const python = process.env.PYTHON || (process.platform === "win32" ? "python" : "python3");
  const reference = execFileSync(python, ["-B", script, folder], { encoding: "utf8" }).trim();
  const index = JSON.parse(readFileSync(join(folder, reference), "utf8"));
  const runtime = { reference, wheel: "cropsimpy-" + index.version + "-py3-none-any.whl" };
  const fetch = t.mock.method(globalThis, "fetch", async url => {
    assert.equal(url.href, new URL("./_runtime/" + reference, import.meta.url).href);
    return Response.json(index);
  });
  const original = await sdkExamples(runtime);
  for (const [query, expected] of [
    ["población en trigo", "maize_plant_population"],
    ["cambiar temperaturas en maíz", "barley_rain_and_warming"],
    ["WeatherDay.tmax", "barley_rain_and_warming"],
    ["riego en trigo", "maize_irrigation_scenarios"],
    ["agua por capa en cebada", "wheat_soil_water"],
    ["nitratos en el perfil de trigo", "maize_soil_nitrogen"],
    ["season rain in Uruguay", "wheat_uruguay_seasons"],
    ["LWAD SWAD CHWAD", "wheat_growth_partitioning"],
  ]) {
    const [best] = await rankedExamples(query, runtime);
    assert.equal(best?.name, "scripts/" + expected + ".py", query);
    assert.ok(original.includes(best));
  }
  assert.match((await rankedExamples("Ashland", runtime))[0].site, /ASHLAND/);
  const [weather] = await rankedExamples("TMIN TMAX", runtime);
  assert.ok(weather.writes.includes("tmax") && weather.writes.includes("tmin"));
  assert.ok(weather.symbols.includes("day.rain"));
  assert.deepEqual(await rankedExamples("nonexistent_xyz", runtime), []);
  assert.deepEqual(await rankedExamples("", runtime), original);
  assert.deepEqual(await rankedExamples("wheat", {}), []);
  const find = async query => (await lookupReference({ query }, runtime)).results[0];
  assert.match((await find("SoilLayer.wcres")).text, /wcres: residual water content/);
  assert.match((await find("SimulationResult.soil_water")).text, /soil_water: SoilWat.OUT/);
  assert.equal((await find("TMAX")).name, "WeatherDay");
  const api = await lookupReference({ query: "soil_water", limit: 1, includeExamples: false }, runtime);
  assert.equal(api.results[0].name, "SimulationResult");
  assert.equal((await find("soil_water")).kind, "example");
  assert.equal(fetch.mock.callCount(), 1);
});
