// The IDE chooses the index. Model queries are local search terms, never fetch URLs.
// A new API (even between package releases) gets a new filename at build time.
let cached;
const base = new URL("../", import.meta.url);

async function readJSON(file) {
  const response = await fetch(new URL("_runtime/" + file, base), { redirect: "error" });
  if (!response.ok) throw new Error("The IDE reference could not be loaded. Reopen the IDE and retry.");
  return response.json();
}

async function loadIndex(runtime) {
  const { reference, wheel } = runtime ?? await readJSON("runtime.json");
  if (!/^cropy-reference-[a-f0-9]{20}\.json$/.test(reference)) {
    throw new Error("This IDE build does not include an API reference.");
  }
  if (cached?.reference !== reference) {
    const index = await readJSON(reference);
    const origin = /^https?:$/.test(base.protocol) ? base : index.site;
    cached = { reference, version: index.version, origin, entries: index.entries };
  }
  if (!wheel?.startsWith("cropsimpy-" + cached.version + "-")) {
    throw new Error("The reference does not match the Python package. Reopen the IDE and retry.");
  }
  return cached;
}

// Normalize both the query and the index. Each row is one concept, so e.g.
// "sowing siembra planting" doesn't triple the score of a single hit.
const concepts = new Map();
for (const row of [
  "rotation rotations sequence sequences rotacion rotaciones secuencia secuencias rotar",
  "previous preceding predecessor predecessors antecesor antecesores anterior anteriores previo previos previa previas precedente precedentes",
  "crop crops cultivo cultivos", "wheat trigo", "soybean soybeans soy soja soya",
  "maize corn maiz miaze", "barley cebada", "canola rapeseed colza", "fallow barbecho",
  "experiment experiments ensayo ensayos experimento experimentos", "treatment treatments tratamiento tratamientos",
  "simulate simulation simulations simular simulacion simulaciones", "season seasons seasonal temporada temporadas campana campanas zafra zafras",
  "planting sowing sow sembrar siembra siembras", "date dates fecha fechas", "harvest cosecha cosechas",
  "nitrogen n nitrogeno nitrogenado nitrogenada", "dose doses dosis rates",
  "fertilizer fertilizers fertilization fertiliser fertilizante fertilizantes fertilizacion fertilizar abono",
  "application applications aplicacion aplicaciones aplicar", "management manejo",
  "grid matrix matrices matriz grilla combinaciones combinations",
  "scenario scenarios escenario escenarios", "heatmap mapa calor", "yield yields rendimiento rendimientos rinde rindes",
  "weather clima meteorologia meteorologico meteorologicos", "temperature temperatures temperatura temperaturas",
  "rain rainfall precipitation lluvia lluvias precipitacion precipitaciones", "radiation radiacion srad shade shading shadow sombreo sombreado sombra",
  "cycle ciclo", "anthesis floracion antesis silking", "week weeks semana semanas",
  "third thirds tercio tercios",
  "daily diario diaria diarios diarias", "hourly horario horaria horarios horarias",
  "irrigation irrigations irrigate irrigated riego riegos regar regado", "rainfed dryland secano",
  "water agua hidrico hidrica", "soil soils suelo suelos", "layer layers capa capas",
  "profile profiles perfil perfiles", "residue residues rastrojo rastrojos residuo residuos",
  "cultivar cultivars variety variedad variedades cultivares", "genotype genotypes genotipo genotipos",
  "change changes modify edit editing editar edicion modificar cambiar ajustar", "read leer importar import cargar",
  "write save export escribir guardar exportar", "file files archivo archivos",
  "example examples ejemplo ejemplos", "format formats formato formatos", "plot plots grafico graficos graficar",
]) {
  const words = row.split(" ");
  for (const word of words) concepts.set(word, words[0]);
}

// Weaker matches bridge field codes, agronomic vocabulary and API terminology.
// Keep them directional: e.g. a crop rotation suggests a session, not vice versa.
const related = new Map(Object.entries({
  rotation: ["session"], previous: ["rotation", "pcr"], planting: ["pdate"],
  dose: ["famn", "fertilizer"], nitrogen: ["famn", "nicm"], fertilizer: ["nitrogen", "famn"],
  grid: ["heatmap", "treatment"], scenario: ["grid", "treatment"], yield: ["hwam"],
  radiation: ["srad", "weatherday"], cycle: ["pdat", "hdat"], anthesis: ["adat", "adap"],
  weather: ["wth"], soil: ["sol"], change: ["scale", "add", "day", "write"],
  read: ["from"], write: ["to"], rain: ["weather"],
}));
// Generic words and units should not outrank the topic in a sentence.
const common = new Set(["simulate", "file", "data", "kg", "ha", "mm"]);
const skip = new Set("cropsimpy de del la las el los un una para por al en con como and the of for in by with".split(" "));
const fold = text => text.toLowerCase().normalize("NFD").replace(/\p{M}/gu, "");
const concept = word => concepts.get(word) ?? word;
const words = text => new Set((fold(text.replace(/([a-z])([A-Z])/g, "$1 $2")).match(/[a-z0-9]+/g) ?? []).map(concept));

function termsFor(query) {
  // Keep qualified names intact. An unknown member must not silently match its class.
  const raw = (fold(query).replace(/\b(?:scripts|data)\//g, "").match(/\w+(?:\.\w+)*/g) ?? [])
    .filter(t => (t.length > 1 || t === "n") && !skip.has(t));
  return { raw, terms: [...new Set(raw.map(concept))] };
}

export function sdkTerms(query) {
  return new Set(termsFor(query).terms);
}

const prepared = new WeakMap();

function searchable(entry) {
  if (!prepared.has(entry)) {
    const name = fold(entry.name);
    const text = entry.text.replace(/^from .+ import .+\n?/, "");
    const leaf = entry.kind === "example" ? entry.name.split("/").at(-1) : entry.name.split(".").at(-1);
    prepared.set(entry, {
      name, signature: fold(entry.signature), text: fold(text),
      title: words(entry.heading ?? leaf), body: words(text), lead: words(text.slice(0, 160)),
      owner: words(entry.name), kind: entry.kind.toLowerCase(),
    });
  }
  return prepared.get(entry);
}

function rank(entry, { raw, terms }) {
  const { name, signature, text, title, body, lead, owner, kind } = searchable(entry);
  if (kind === "fortran" && !terms.some(t => t === "fortran" || /\.(for|f90)$/.test(t))) return 0;
  let score = 0;
  for (const term of raw) {
    if (term === name || (term.includes(".") && entry.path?.toLowerCase().endsWith("#" + term)) ||
        (name.includes(".") && term.endsWith("." + name))) {
      score += raw.length === 1 || /[._]/.test(term) ? 100 : 2;
    } else if (kind === "class" && term.startsWith(name + ".")) {
      const field = term.slice(name.length + 1) + ":";
      if (signature.includes("(" + field) || signature.includes(", " + field)) score += 90;
    } else if (name.endsWith("/" + term)) score += 100;
    else if (term.includes("_") && name.includes(term)) score += 12;
    else if (term.includes(".") && text.includes(term)) score += kind === "example" ? 20 : 15;
  }
  for (const term of terms) {
    // Reward coverage without requiring every word. A useful example can
    // match the technique even when it uses a different crop.
    if (terms.length > 1 && common.has(term) && name !== term) {
      if (title.has(term) || body.has(term)) score += 3;
      continue;
    }
    if (kind === term) score += 18;
    else if (title.has(term)) score += lead.has(term) ? 15 : 12;
    else if (lead.has(term)) score += 8;
    else if (body.has(term)) score += 5;
    else if (owner.has(term)) score += 3;
    else if (signature.includes(term + ":")) score += 2;
    for (const hint of related.get(term) ?? []) {
      if (title.has(hint)) score += 5;
      else if (body.has(hint)) score += 2;
    }
  }
  if (score && (kind === "class" || kind === "function")) {
    if (kind === "class" && terms.includes(concept(name))) score += 5;
    if (kind === "class" && terms.some(t => body.has(t) && related.get(t)?.includes(name))) score += 4;
    // Prefer re-exported data classes over similarly named internal state.
    score += /^from cropsimpy\.\w+ import /.test(entry.text) ? 6 : 2;
  }
  return score;
}

export function exampleMatcher(query) {
  const search = termsFor(query);
  if (search.terms.length > 1) search.terms = search.terms.filter(t => t !== "example");
  return (path, { title, crop, topic, description }, source) => {
    if (!query.trim()) return 1;
    const name = path.toLowerCase();
    if (search.raw.some(t => name.endsWith("/" + t))) return 100;
    if (path.startsWith("data/")) {
      return search.raw.some(t => name.slice(5).includes(t) && t.length > 1) ? 1 : 0;
    }
    return rank({ name: path, kind: "example", heading: [title, crop, topic].join(" "), signature: "",
      text: [title, crop, topic, description, source].join(" ") }, search);
  };
}

const clip = (text, max) => text.length > max ? text.slice(0, max - 1) + "…" : text;

export async function sdkExamples(runtime) {
  if (!runtime?.reference) return [];
  return (await loadIndex(runtime)).entries.filter(e => e.kind === "example");
}

export async function exampleSources(runtime) {
  return new Map((await sdkExamples(runtime)).map(e => [e.name, e.text]));
}

export async function lookupReference({ query, limit = 3 }, runtime) {
  if (typeof query !== "string" || !query.trim() || query.length > 200 ||
      !Number.isInteger(limit) || limit < 1 || limit > 5) throw new Error("Use a short API query and 1–5 results.");
  const search = termsFor(query);
  const { entries, origin, version } = await loadIndex(runtime);
  // Keep a full method signature and unit descriptions in reach without sending
  // whole reference pages or the example scripts through the model context.
  const matches = entries.map(entry => ({ entry, score: rank(entry, search) }))
    .filter(m => m.score > 0).sort((a, b) => b.score - a.score).slice(0, limit);
  if (search.raw.length === 1 && matches[0]?.score >= 90) {
    // One exact API symbol needs no unrelated results.
    while (matches.at(-1).score < 90) matches.pop();
  }
  const results = [];
  let remaining = 4200;
  for (const { entry: { name, kind, signature, text, path } } of matches) {
    const result = { name, kind, signature: clip(signature, 850), text: "", url: new URL(path, origin).href };
    const room = remaining - JSON.stringify(result).length;
    if (room < 100) break;
    result.text = clip(text, Math.min(room, 1050));
    results.push(result);
    remaining -= JSON.stringify(result).length;
  }
  return { version, results };
}
