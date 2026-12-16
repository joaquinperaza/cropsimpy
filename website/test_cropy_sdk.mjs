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
import { sdkContext } from "./ide/cropy-sdk.js";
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

test("Spanish scenarios use the real experiment, loader calls and recorded fertilizer baseline", async t => {
  mockFetch(t);
  const { files, paths } = workspace(t);
  const sample = index.entries.find(e => e.name === "scripts/canola_nitrogen_response.py");
  const guide = await sdkContext({ question: canola, history: [], agent: true }, runtime, files);
  assert.ok(guide.length <= 4000 && guide.includes(sample.setup));
  assert.ok(guide.includes(sample.baseline));
  assert.match(sample.baseline, /2012-04-10/);
  assert.match(sample.baseline, /\b4 kg N\/ha/);
  assert.ok(guide.includes("analysis (2).py"));
  for (const field of ["sdate", "pdate", "fdate", "famn", "NICM", "HWAM"]) {
    assert.ok(guide.toLowerCase().includes(field.toLowerCase()), field);
  }
  assert.deepEqual(new Set(paths), new Set(sample.setup.match(/data\/[\w.-]+/g)));
  const missing = "data/NOTH1201.WTH";
  const alternate = await sdkContext({ question: canola, history: [], agent: true },
    runtime, workspace(t, missing).files);
  assert.notEqual(guide, alternate);
  assert.ok(alternate.includes(missing));
});

test("rotations and preceding crops use a continuous session, with bounded context for many inputs", async t => {
  mockFetch(t);
  const { files } = workspace(t);
  const guide = question => sdkContext({ question, history: [], agent: true }, runtime, files);
  for (const question of ["Rotación de cultivos", "Compará trigo con soja o maíz como antecesores",
    "Quiero sembrar trigo después de soja"]) {
    const text = await guide(question);
    assert.match(text, /Session\(["']Q["']\)/);
    assert.match(text, /session\.run\(/i);
    assert.ok(text.includes("scripts/crop_sequence.py"));
    assert.doesNotMatch(text, /Experiment\.from_filex\(['"]data\/(?:KSAS|CLMO|UFGA)/,
      "a continuous sequence cannot use independent example sites");
    assert.ok(text.length <= 4000);
  }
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

test("Qwen sends local SDK context on the first Agent call only, and exact signatures in Chat", async t => {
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
  assert.ok(requests[0].sdk.includes("NOTH1201.CNX") && requests[0].sdk.length <= 4000);
  assert.deepEqual(Object.keys(requests[1]).sort(), ["continuation", "results", "tools"]);
  assert.equal(requests[1].continuation, "step2");
  const checks = paths.length;
  await keys.ask(payload("¿Qué parámetros tiene Weather.from_json()?"), signal);
  assert.ok(requests[2].sdk.includes(signature));
  assert.equal(requests[2].agent, false);
  assert.equal(paths.length, checks);
});

test("old manifests and an unavailable index still allow a Qwen question without stale API data", async t => {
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

test("exported Qwen profiles preserve legacy MCP schemas and keep SDK edit revisions local", async () => {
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

test("weeks after sowing use independent weather windows, while a preceding crop still uses a sequence", async t => {
  mockFetch(t);
  const { files } = workspace(t);
  const guide = question => sdkContext({ question, agent: true }, runtime, files);
  for (const question of [
    "Compare 50% shade in weeks after sowing until harvest on wheat / miaze and canola. Mark anthesis.",
    "Compará el sombreo en trigo, maíz y colza cada semana después de la siembra.",
  ]) {
    const sdk = await guide(question);
    assert.ok(sdk.length <= 4000);
    assert.doesNotMatch(sdk, /crop_sequence|Session\("Q"\)/);
    for (const item of ["KSAS8101.WHX", "UFGA8201.MZX", "NOTH1201.CNX", "srad", "from_yrdoy",
      "PDAT", "ADAT", "HDAT", "deepcopy", "range(0,D,7)", "plt.subplots", "(a-p).days/7"]) assert.ok(sdk.includes(item), item);
  }
  for (const question of ["Compare wheat after maize and soybean", "Soja y maíz, comparar el trigo siguiente",
    "Compará trigo tras la soja", "Maize followed by wheat"]) {
    assert.match(await guide(question), /Session\("Q"\)/);
  }
});

test("weather follow-ups inherit the previous crops and date logic without copying previous replies", async t => {
  mockFetch(t);
  const history = [
    { text: "Rendimiento del trigo con reducciones de radiación en cada tercio" }, { text: "private previous result" },
    { text: "Ahora lo mismo para maíz y canola en el mismo panel" }, { text: "private previous result" },
  ];
  const { files } = workspace(t);
  const sdk = await sdkContext({ question: "Ahora usaste el largo del clima como largo del ciclo", history, agent: true }, runtime, files);
  assert.doesNotMatch(sdk, /private previous|crop_sequence|Available new Python path/);
  assert.match(sdk, /edit_active/);
  assert.match(sdk, /radiation reduction/);
  assert.doesNotMatch(sdk, /\(a-p\).days\/7/);
  for (const item of ["KSAS8101.WHX", "UFGA8201.MZX", "NOTH1201.CNX", "(h-p).days+1", "i*D//k", "day.date-p"]) {
    assert.ok(sdk.includes(item), item);
  }
  const fresh = await sdkContext({ question: "Simulá cebada", history, agent: true }, runtime, files);
  assert.match(fresh, /IEBR8201.BAX/);
  assert.match(fresh, /Available new Python path/);
  assert.doesNotMatch(fresh, /KSAS8101|NOTH1201|UFGA8201/);
});

test("open cultivar comparisons select a usable crop and expose SDK-verified IDs with their ecotypes", async t => {
  mockFetch(t);
  const { files } = workspace(t);
  const guide = question => sdkContext({ question, agent: true }, runtime, files);
  const sdk = await guide("Compare the response to N for 3 cultivars of whatever crop you have");
  const example = index.entries.find(e => e.crop === "maize" && e.setup);
  assert.ok(sdk.includes(example.setup));
  for (const {id, name, eco} of example.cultivars.slice(0, 3)) {
    for (const field of [id, name, eco]) assert.ok(sdk.includes(field), field);
  }
  assert.ok(sdk.length <= 4000);
  assert.match(sdk, /famn/);
  assert.match(sdk, /University of Florida/);
  assert.match(sdk, /Recorded irrigation 13 mm/);
  assert.match(sdk, /app.famn = target - applied/);
  assert.match(sdk, /NICM/);
  assert.match(sdk, /sum\(original\[:i\+1\]\)\/total/);
  assert.match(sdk, /assert abs\(s\["NICM"\] - rate\)/);
  assert.doesNotMatch(sdk, /control.general.sdate = min/);
  const explicit = await guide("Simulá la respuesta al N de cualquier variedad de colza");
  assert.match(explicit, /NOTH1201.CNX/);
  assert.doesNotMatch(explicit, /UFGA8201/);
});

test("new tasks, weekly planting dates and flowering-time fertilizer stay independent of shade and rotations", async t => {
  mockFetch(t);
  const { files } = workspace(t);
  const guide = (question, history = []) => sdkContext({ question, history, agent: true }, runtime, files);
  const history = [{ text: "Rotación de soja y trigo" }, { text: "OK" }];
  const maize = await guide("Ahora simulá solo maíz con distintas dosis de N", history);
  assert.match(maize, /UFGA8201.MZX/);
  assert.doesNotMatch(maize, /Session\("Q"\)|CLMO8501|KSAS8101/);
  for (const prompt of ["Soja y luego trigo", "Primero maíz y después trigo"]) {
    assert.match(await guide(prompt), /Session\("Q"\)/);
  }
  const dates = await guide("Compará una fecha de siembra por semana en maíz");
  assert.match(dates, /control.general.sdate = min/);
  assert.doesNotMatch(dates, /day.srad/);
  const flowers = await guide("Tres dosis de N en la semana de la floración del maíz");
  assert.match(flowers, /sum\(original\[:i\+1\]\)\/total/);
  assert.doesNotMatch(flowers, /day.srad/);
  assert.doesNotMatch(await guide("Tres cultivares de arroz, elegí cualquier variedad, con distintas dosis de N"), /UFGA8201/);
  assert.match(await guide("Tres cultivares de soja con distintas dosis de N"), /no fertilizer level/);
});
