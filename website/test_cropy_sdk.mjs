// node --test website/test_cropy_sdk.mjs (with Python 3.11+ on PATH)
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { declaration, runAgent } from "./ide/cropy-agent.js";
import { createCropyMcp } from "./ide/cropy-mcp.js";
import { errorReference, sdkContext } from "./ide/cropy-sdk.js";
import { dataReaders, inspectSdk, searchSdk } from "./ide/cropy-reference.js";
import { qwenSession } from "./ide/qwen.js";

const endpoint = "http://127.0.0.1:18766/v1/chat";
const canola = "Simulación de canola con fechas de siembra de abril a junio y dosis de N de 0 a 100 kg/ha. " +
  "Generá una matriz de rendimientos para el 1 y 15 de cada mes y dosis de 0, 25, 50, 75 y 100 kg/ha.";
const payload = text => ({ messages: [{ role: "user", text }] });

function buildIndex() {
  const output = mkdtempSync(join(tmpdir(), "cropy-sdk-"));
  try {
    const python = process.env.PYTHON || (process.platform === "win32" ? "python" : "python3");
    const builder = fileURLToPath(new URL("./build_reference.py", import.meta.url));
    const reference = execFileSync(python, ["-B", builder, output], { encoding: "utf8" }).trim();
    const index = JSON.parse(readFileSync(join(output, reference), "utf8"));
    const runtime = { reference, ideVersion: "test", wheel: "cropsimpy-" + index.version + "-py3-none-any.whl" };
    return { index, runtime };
  } finally {
    rmSync(output, { recursive: true, force: true });
  }
}

const { index, runtime } = buildIndex();
const signature = index.entries.find(e => e.name === "Weather.from_json").signature;

test("hosted memory matches the IDE reference and agents request console progress", () => {
  const exporter = fileURLToPath(new URL("../services/cropy/export-profile.mjs", import.meta.url));
  const profile = JSON.parse(execFileSync(process.execPath, [exporter], {
    encoding: "utf8", maxBuffer: 4 * 1024 * 1024,
  }));
  assert.equal(profile.catalog.reference, runtime.reference);
  assert.equal(profile.catalog.version, index.version);
  assert.ok(profile.catalog.items.some(([name, sig]) => name === "Weather.from_json" && sig === signature));
  for (const rules of [profile.agent, profile.sdk.agent]) {
    assert.match(rules, /from tqdm import tqdm/);
  }
});

function mockFetch(t, chat, reference = runtime.reference) {
  const requests = [];
  t.mock.method(globalThis, "fetch", async (url, options) => {
    assert.equal(options.redirect, "error");
    if (url === endpoint) {
      requests.push(JSON.parse(options.body));
      return Response.json(chat(requests.length));
    }
    assert.equal(url.href, new URL("./_runtime/" + reference, import.meta.url).href);
    return reference === runtime.reference ? Response.json(index) : new Response(null, { status: 404 });
  });
  return requests;
}

function workspace(t, missing) {
  // Retrieval can only ask about the availability of bundled inputs and a free output path.
  const paths = [], unexpected = [];
  const files = new Proxy({
    freePath: () => "analysis (2).py",
    isFile(path) { paths.push(path); return path !== missing; },
  }, {
    get(obj, key) {
      if (!Object.hasOwn(obj, key)) unexpected.push(key);
      return obj[key];
    },
  });
  t.after(() => assert.deepEqual(unexpected, [], "SDK retrieval must never read file contents"));
  return { files, paths };
}

test("the agent receives the console progress API only in builds that include it", async t => {
  mockFetch(t);
  const request = { question: canola, agent: true };
  const guide = await sdkContext(request, { ...runtime, packages: ["tqdm"] });
  assert.ok(guide.length <= 4000);
  assert.match(guide, /from tqdm import tqdm/);
  assert.doesNotMatch(await sdkContext(request, runtime), /from tqdm import tqdm/);
});

test("an analysis gets SDK facts without a bundled script, cultivar or baseline", async t => {
  mockFetch(t);
  const { files, paths } = workspace(t);
  const sample = index.entries.find(e => e.name === "scripts/canola_nitrogen_response.py");
  const guide = await sdkContext({ question: canola, history: [], agent: true }, runtime, files);
  assert.ok(guide.length <= 4000 && !guide.includes(sample.setup));
  assert.ok(!guide.includes(sample.baseline));
  const spanish = await sdkContext({question: "Simulá colza", agent: true}, runtime, files);
  assert.ok(spanish.includes("Canola=CN"));
  assert.ok(!spanish.includes("Wheat=WH"));
  assert.ok(guide.includes("analysis (2).py"));
  assert.match(guide, /FertilizerApplication|[Ff]ertilizer/);
  assert.doesNotMatch(guide, /apps\[0\]|assert abs|for i, app|data\/|sample IDs|template/);
  assert.deepEqual(paths, []);
  const missing = "data/NOTH1201.WTH";
  const alternate = await sdkContext({ question: canola, history: [], agent: true },
    runtime, workspace(t, missing).files);
  assert.equal(guide, alternate);
});

test("Chat and Agent get the package output definitions with units", async t => {
  mockFetch(t);
  for (const agent of [false, true]) {
    const text = await sdkContext({question: "¿Qué miden hwam y ADAT en DSSAT?", agent}, runtime);
    assert.ok(text.includes("HWAM = Yield at harvest maturity (kg [dm]/ha)"));
    assert.ok(text.includes("ADAT = Anthesis date (YrDoy)"));
    assert.ok(!text.includes("HIAM = "));
  }
});

test("SDK discovery separates exact imports, fields and return types from example search", async t => {
  mockFetch(t);
  for (const [query, name] of [["fecha de siembra", "Planting"], ["condiciones iniciales", "InitialConditions"],
    ["fecha juliana", "from_yrdoy"], ["fertilización", "FertilizerApplication"],
    ["cropsimpy.core.dates.from_yrdoy", "from_yrdoy"], ["SoilLayer.sdul", "SoilLayer"]]) {
    const {results} = await searchSdk({ query, limit: 8 }, runtime);
    assert.ok(results.some(r => r.symbol === name), JSON.stringify(results));
    assert.ok(results.every(r => !/example|fortran/i.test(r.kind)));
  }
  const inspect = symbol => inspectSdk({symbol}, runtime);
  const planting = await inspect("cropsimpy.management.Experiment.planting");
  assert.equal(planting.import, "from cropsimpy.management import Experiment");
  assert.match(planting.signature, /level: int\) -> Planting \| None/);
  assert.ok(planting.related.includes("Planting"));
  assert.equal((await inspect("Planting")).fields.pdate, "datetime.date | None");
  assert.match((await inspect("SoilLayer.sdul")).documentation, /upper limit/i);
  for (const symbol of ["Weather", "WeatherDay", "Cultivar", "Field"]) {
    assert.equal((await inspect(symbol)).dataclass, "mutable");
  }
  assert.equal((await inspect("OutputDays")).dataclass, "frozen");
  assert.match((await inspect("from_yrdoy")).signature, /-> datetime\.date/);
  assert.ok((await inspect("Experiment")).members.includes("initial_condition"));
  assert.equal((await inspect("Experiment.nonexistent")).found, false);
  const ambiguous = await inspect("Inputs");
  assert.equal(ambiguous.found, false);
  for (const { symbol } of ambiguous.suggestions.filter(r => r.symbol.endsWith(".Inputs"))) {
    assert.equal((await inspect(symbol)).symbol, "Inputs");
  }
  await assert.rejects(searchSdk({query:"x", limit:11}, runtime), /short SDK/);
  await assert.rejects(inspect(""), /exact SDK/);
});

test("ordered crops surface a sequence, unlike crop comparisons and dates of operations", async t => {
  mockFetch(t);
  const guide = question => sdkContext({ question, agent: true }, runtime);
  for (const question of [
    "Iniciá el suelo con soja o maíz y compará el rendimeinto del trigo siguiente con igual manejo",
    "cebada después de colza", "barley followed by soybean", "wheat after maize",
  ]) {
    const { results } = await searchSdk({ query: question, limit: 3 }, runtime);
    assert.ok(results.some(r => r.symbol === "simulate_sequence"), question);
    const sdk = await guide(question);
    assert.match(sdk, /from cropsimpy\.core\.session import (simulate_sequence|Session)/, question);
    assert.ok(sdk.length <= 4000);
  }
  for (const question of [
    "Compará rendimientos de soja y maíz en el mismo suelo",
    "Riego de trigo y cebada la siguiente semana", "barley and canola next year",
    "Trigo y maíz con nitrógeno 20 días después de la siembra",
  ]) {
    assert.doesNotMatch(await guide(question), /simulate_sequence|Session\(/, question);
  }
});

test("retrieval keeps named SDK methods first in a crowded query", async t => {
  mockFetch(t);
  const { files } = workspace(t);
  const guide = question => sdkContext({ question, history: [], agent: true }, runtime, files);
  const many = await guide("Simulá trigo, cebada, maíz, soja y canola por fecha de siembra y dosis de N. " +
    "Consultá Experiment.from_filex, FertilizerApplication, WeatherDay y Soil.from_sol.");
  assert.ok(many.length > 0 && many.length <= 4000);
  const mixed = await guide("Mostrame Weather.from_json() en una matriz de dosis de N y fechas " +
    "de siembra para trigo, cebada, maíz, soja y canola. Incluí Experiment.from_filex y Soil.from_sol.");
  assert.ok(mixed.length <= 4000);
  assert.ok(mixed.includes(signature), "the first requested signature must survive a crowded guide");
  for (const name of ["Experiment.from_filex", "Soil.from_sol"]) {
    const other = index.entries.find(entry => entry.name === name).signature;
    if (mixed.includes(other)) assert.ok(mixed.indexOf(signature) < mixed.indexOf(other),
      "serve the first requested symbol before later ones");
  }
});

test("Cropy sends local SDK context on the first Agent call only, and exact signatures in Chat", async t => {
  const requests = mockFetch(t, n => n === 1 ? { continuation: "step2", calls: [
    { id: "1", name: "list_examples", args: { intent: "inspect", query: "canola" } },
  ] } : { text: "ok" });
  const { files, paths } = workspace(t);
  const keys = qwenSession(endpoint, runtime, undefined, undefined, files);
  const mcp = createCropyMcp({ list_examples: () => ({ scripts: [] }) });
  const signal = new AbortController().signal;
  await runAgent({ keys, mcp, payload: payload(canola), signal });
  assert.equal(requests.length, 2);
  assert.equal(requests[0].question, canola);
  assert.ok(!requests[0].sdk.includes("NOTH1201.CNX") && requests[0].sdk.length <= 4000);
  assert.deepEqual(Object.keys(requests[1]).sort(), ["continuation", "results", "tools"]);
  assert.equal(requests[1].continuation, "step2");
  const checks = paths.length;
  await keys.ask(payload("¿Qué parámetros tiene Weather.from_json()?"), signal);
  assert.ok(requests[2].sdk.includes(signature));
  assert.equal(requests[2].agent, false);
  assert.equal(paths.length, checks);
});

test("old manifests and an unavailable index still allow a Cropy question without stale API data", async t => {
  const unavailable = "cropy-reference-" + "0".repeat(20) + ".json";
  const requests = mockFetch(t, () => ({ text: "ok" }), unavailable);
  for (const reference of [undefined, unavailable]) {
    const keys = qwenSession(endpoint, { ...runtime, reference });
    assert.deepEqual(await keys.ask(payload("Weather.from_json()")), { text: "ok" });
    // The marker selects the modern server schema without reusing a cached signature.
    assert.equal(requests.at(-1).sdk, reference ?
      "SDK index unavailable. Check the current IDE examples for API details." : undefined);
  }
  assert.equal(requests.length, 2);
});

test("exported Cropy profiles preserve legacy MCP schemas and keep SDK edit revisions local", async () => {
  const exporter = fileURLToPath(new URL("../services/cropy/export-profile.mjs", import.meta.url));
  const profile = JSON.parse(execFileSync(process.execPath, [exporter], { encoding: "utf8" }));
  const tools = await createCropyMcp({}).list();
  for (const section of ["initial", "tools"]) {
    const legacy = profile[section];
    const sdk = { ...legacy, ...profile.sdk[section] };
    assert.deepEqual(Object.keys(sdk).sort(), tools.map(tool => tool.name).sort());
    for (const tool of tools) {
      const { parametersJsonSchema } = declaration(tool, section === "initial");
      assert.deepEqual(legacy[tool.name].function.parameters, parametersJsonSchema);
      const expected = structuredClone(parametersJsonSchema);
      if (tool.name === "write_file") {
        assert.ok(expected.properties.revision);
        delete expected.properties.revision;
      }
      assert.deepEqual(sdk[tool.name].function.parameters, expected);
    }
  }
});

test("new operations on the same crop retrieve different code and classes", async t => {
  mockFetch(t);
  const { files } = workspace(t);
  const guide = question => sdkContext({ question, agent: true }, runtime, files);
  const queries = [
    ["Simulá trigo con riego automático", /Irrigation/],
    ["Mostrá la humedad del suelo por capa en trigo", /SoilLayer/],
    ["Graficá el índice de área foliar del trigo", /leaf area/i],
    ["Aumentá la temperatura durante el primer tercio del ciclo del trigo", /WeatherDay|warming/],
    ["Compará tres escenarios de precipitación en trigo", /rain/i],
    ["Rotación de soja maíz y trigo", /Session|simulate_sequence/],
  ];
  const answers = new Set();
  for (const [query, expected] of queries) {
    const sdk = await guide(query);
    assert.match(sdk, expected);
    assert.ok(sdk.length <= 4000);
    assert.doesNotMatch(sdk, /day\.srad \*=|control\.general\.sdate =|app\.famn =|plt\.subplots|session\.run\(/);
    answers.add(sdk);
  }
  assert.equal(answers.size, queries.length);
});

test("only explicit catalog requests surface other experiments and their date ranges", async t => {
  mockFetch(t);
  const { files } = workspace(t);
  const guide = question => sdkContext({ question, agent: true }, runtime, files);
  const local = await guide("Compará dos dosis de N en colza en Uruguay");
  const unrelated = await guide("Compará dos dosis de N en colza en Noruega");
  assert.doesNotMatch(local, /La Estanzuela|26 seasons|1966-1991/);
  const examples = await guide("Ejemplos de clima en La Estanzuela Uruguay");
  assert.match(examples, /La Estanzuela/);
  assert.match(examples, /scripts\//);
  assert.doesNotMatch(local, /scripts\/.*\.py/);
  assert.doesNotMatch(local, /NOTH1201.CNX/);
  assert.doesNotMatch(local, /from_filex\('data\/KSAS/);
  assert.doesNotMatch(unrelated, /La Estanzuela/);
  const unspecified = await guide("Compará tres cultivares de cualquier cultivo");
  assert.doesNotMatch(unspecified, /Source template|experiment = /);
  assert.doesNotMatch(await guide("Simulá arroz en Uruguay"), /Source template/);
});

test("history may rank references but is never pasted into the guide", async t => {
  mockFetch(t);
  const history = [{ text: "private previous question about barley" }, { text: "private previous result" }];
  const { files } = workspace(t);
  const sdk = await sdkContext({question:"Ahora hacelo con trigo",agent:true,history},runtime,files);
  assert.doesNotMatch(sdk, /private previous|IEBR8201.BAX/);
  assert.doesNotMatch(sdk, /KSAS8101.WHX/);
});

test("Python diagnostics find actual build signatures without guessing external APIs", async t => {
  mockFetch(t);
  const method = await errorReference("TypeError: Cultivar.from_cul() missing 1 required positional argument: 'cultivar_id'", runtime);
  assert.match(method.signature, /cultivar_id/);
  assert.match((await errorReference("AttributeError: 'Ecotype' object has no attribute 'xyz'", runtime)).signature, /^Ecotype\(/);
  assert.equal(await errorReference("TypeError: UnrelatedLibrary.wrong() missing arguments", runtime), undefined);
  assert.equal(await errorReference("ValueError: not valid", runtime), undefined);
  assert.equal(await errorReference("TypeError: Cultivar.from_cul() missing arguments", {}), undefined);
});

test("an inventory exposes only real reader signatures for the formats present", async t => {
  mockFetch(t);
  const functions = await dataReaders(["field/trial.MZX", "field/my-site.SOL", "inputs/A.wth", "B.WTH", "script.py"], runtime);
  assert.ok(functions.some(f => f.includes("Experiment.from_filex(")));
  assert.equal(functions.filter(f => f.includes("from_wth")).length, 1);
  assert.ok(functions.some(f => f.includes("read_sol_ids(")));
  assert.ok(functions.some(f => f.includes("Soil.from_sol(") && f.includes("soil_id")));
  assert.ok(!functions.some(f => /my-site|Cultivar|\.py\b/.test(f)));
  assert.deepEqual(await dataReaders(["unrecognized.ABC"], runtime), []);
  assert.deepEqual(await dataReaders(["file.sol"], {}), []);
});

test("published method bindings are based on real treatment records and SDK entry points", async t => {
  mockFetch(t);
  const { files } = workspace(t);
  const guide = await sdkContext({ question: "Estudiá la densidad de siembra de la cebada", agent: true }, runtime, files);
  for (const accessor of guide.matchAll(/experiment\.(\w+)\(t\.(\w+)\)/g)) {
    assert.ok(index.entries.some(e => e.name === "Experiment." + accessor[1]));
    assert.ok(index.entries.find(e => e.name === "Treatment").signature.includes(accessor[2] + ":"));
  }
  assert.ok(guide.includes("Cultivar.from_cul(path=cul_path, cultivar_id=experiment.cultivar(t.cu).ingeno)"));
  assert.ok(guide.includes("Ecotype.from_eco(path=eco_path, ecotype_id=cultivar.eco)"));
  assert.ok(guide.includes("Soil.from_sol(path=sol_path, soil_id=experiment.field(t.fl).id_soil)"));
  assert.ok(guide.includes("Species.from_spe(path=spe_path)"));
  assert.match(guide, /Weather \(mutable dataclass\), WeatherDay \(mutable dataclass\)/);
  assert.match(guide, /copy\.deepcopy.*station metadata.*assign fields/);
  assert.match(guide, /experiment\.planting\(t\.mp\) -> Planting \| None/);
  assert.match(guide, /experiment\.initial_condition\(t\.ic\) -> InitialConditions \| None/);
  assert.match(guide, /experiment\.fertilizer\(t\.mf\) -> Fertilizer \| None/);
  assert.match(guide, /experiment\.environment\(t\.me\) -> EnvironmentModifications \| None/);
  assert.match(guide, /simulate\(experiment: Experiment, treatment: int/);
});

test("the build indexes documented arithmetic and units from package source", async t => {
  mockFetch(t);
  const files = workspace(t).files;
  const guide = await sdkContext({question: "Agua disponible en los primeros 60 cm del suelo, en mm", agent: true}, runtime, files);
  assert.ok(index.calculations.length > 10);
  assert.match(guide, /Available water capacity.*mm/);
  const source = guide.split("\n").find(line => line.startsWith("Related SDK source"));
  const record = index.calculations.find(([path]) => source.includes(path));
  assert.ok(record, "the formula must be retrieved from this build");
  assert.ok(index.calculations.some(([path, note]) => path === record[0] && /each layer/i.test(note)),
    "the local comment remains searchable alongside the result's units");
  assert.ok(guide.includes(record[2]), "keep the complete chain through the output and unit conversion");
  assert.match(guide, /s\.dul\[layer\].* - .*s\.ll\[layer\]/);
  assert.match(guide, /s\.dlayr\[layer\]/);
  assert.match(guide, /self\.totaw = .*10\.0/);
  assert.doesNotMatch(guide, /sw_avail|swdelts/);
  assert.match(guide, /sdul: .*upper limit/i);
  assert.doesNotMatch(await sdkContext({question:"mm",agent:true}, runtime, files), /Related SDK source/);
});

test("variety requests get catalog IDs from the installed SDK only for available file pairs", async t => {
  mockFetch(t);
  const { files } = workspace(t);
  const guide = (question, ws = files) => sdkContext({ question, agent: true }, runtime, ws);
  const wheat = index.entries.find(e => e.crop === "wheat" && e.cultivars?.length);
  const all = await guide("Compará tres cultivares de cualquier cultivo");
  assert.ok(all.length <= 4000 && all.includes(wheat.cultivars[0].id));
  assert.match(all, /cultivar\.eco/);
  const focused = await guide("Compare wheat varieties and fertilizer");
  assert.match(focused, /fmcd .*famn .*datetime.date/);
  assert.match(focused, /result.summary\['NICM'\]/);
  assert.doesNotMatch(all, /fmcd/);
  assert.match(focused, /WHCER048\.CUL/);
  assert.doesNotMatch(focused, /MZCER048\.CUL/);
  for (const suffix of ["CUL", "ECO"]) {
    const missing = workspace(t, "data/WHCER048." + suffix);
    assert.doesNotMatch(await guide("Compare wheat cultivars", missing.files), /WHCER048\.CUL/);
  }
  assert.doesNotMatch(await guide("Compare wheat yields"), /Sample cultivar IDs/);
  const cropsim = await guide("Compare wheat cultivars with CSCRP048");
  assert.match(cropsim, /model="CSCRP048"/);
  assert.match(cropsim, /WHCRP048\.CUL/);
  assert.doesNotMatch(cropsim, /WHCER048\.CUL/);
  assert.doesNotMatch(await sdkContext({ question: "Compare cultivars", agent: false }, runtime, files), /Sample cultivar IDs/);
});
