// node --test website/test_cropy_reference.mjs (with Python 3.11+ on PATH)
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { exampleSources, lookupReference } from "./ide/cropy-reference.js";

test("search the API of the running IDE, including inherited methods, units and source references", async t => {
  const output = mkdtempSync(join(tmpdir(), "cropy-index-"));
  t.after(() => rmSync(output, { recursive: true, force: true }));
  const python = process.env.PYTHON || (process.platform === "win32" ? "python" : "python3");
  const script = fileURLToPath(new URL("./build_reference.py", import.meta.url));
  const build = () => execFileSync(python, ["-B", script, output], { encoding: "utf8" }).trim();
  const reference = build();
  assert.match(reference, /^cropy-reference-[a-f0-9]{20}\.json$/);
  assert.equal(reference, build());
  const index = JSON.parse(readFileSync(join(output, reference), "utf8"));
  const runtime = { reference, wheel: `cropsimpy-${index.version}-py3-none-any.whl` };
  const request = t.mock.method(globalThis, "fetch", async (url, options) => {
    assert.equal(url.href, new URL("./_runtime/" + reference, import.meta.url).href);
    assert.equal(options.redirect, "error");
    return Response.json(index);
  });
  const find = async (query, limit) => (await lookupReference({ query, limit }, runtime)).results;
  const [method] = await find("Weather.from_json()");
  assert.match(method.signature, /^Weather\.from_json\(source: .* -> Weather$/);
  assert.match(method.text, /from cropsimpy.weather import Weather/);
  assert.match(method.url, /io\/serialization\/#cropsimpy.io.serialization.JsonMixin.from_json$/);
  assert.equal((await find("Weather.to_wth"))[0].kind, "instance method");
  assert.match((await find("WeatherDay.srad"))[0].text, /solar radiation, MJ m-2 d-1/);
  assert.match((await find("WeatherDay"))[0].text, /rhum: relative humidity, %/);
  assert.match((await find("Soil.from_sol"))[0].signature, /soil_id: str/);
  assert.match((await find("simulate"))[0].signature, /treatment: int, \*, weather:/);
  assert.match((await find("WTH format"))[0].text, /@DATE  SRAD  TMAX  TMIN  RAIN/);
  assert.match((await find("FileX format"))[0].text, /DSSAT experiment files/);
  assert.ok((await find("fortran IPWTH_alt.for")).some(x =>
    x.kind === "Fortran" && x.text.includes("Weather/IPWTH_alt.for")));
  assert.match((await find("ejemplo trigo"))[0].name, /^scripts\/wheat_.*\.py$/);
  assert.match((await exampleSources(runtime)).get("scripts/wheat_first_simulation.py"), /KSAS8101\.WHX/);
  assert.deepEqual(await find("Weather.nonexistent_api"), []);
  assert.ok(JSON.stringify(await find("weather", 5)).length < 4600);
  assert.equal(request.mock.callCount(), 1, "search terms never leave the IDE");
  await assert.rejects(lookupReference({ query: "Weather" }, { ...runtime, wheel: "cropsimpy-99.whl" }), /match/);
  await assert.rejects(lookupReference({ query: "Weather" }, { ...runtime, reference: "../other" }), /reference/);
  await assert.rejects(find("Weather", 99), /short API query/);
  assert.equal(request.mock.callCount(), 1);
});
