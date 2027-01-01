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
    cached = { reference, version: index.version, origin, cropNames: index.cropNames ?? {}, experimentApi: index.experimentApi ?? "", entries: index.entries, calculations: index.calculations ?? [] };
  }
  if (!wheel?.startsWith("cropsimpy-" + cached.version + "-")) {
    throw new Error("The reference does not match the Python package. Reopen the IDE and retry.");
  }
  return cached;
}

// Normalize both the query and the index. Each row is one concept, so e.g.
// "sowing siembra planting" doesn't triple the score of a single hit.
const cropWords = [
  "crop crops cultivo cultivos", "wheat trigo", "soybean soybeans soy soja soya",
  "maize corn maiz", "ixim mzixm mzixm048", "barley cebada", "canola rapeseed colza",
  "potato potatoes papa papas patata patatas", "fallow barbecho",
];
const cropTerms = new Set(cropWords.map(row => row.split(" ")[0]));
const concepts = new Map();
for (const row of [
  "rotation rotations sequence sequences rotacion rotaciones secuencia secuencias rotar",
  "previous preceding predecessor predecessors antecesor antecesores anterior anteriores previo previos previa previas precedente precedentes",
  ...cropWords,
  "after despues tras luego seguido seguida siguen sigue follows followed following",
  "next siguiente siguientes subsequent",
  "experiment experiments ensayo ensayos experimento experimentos", "treatment treatments tratamiento tratamientos",
  "simulate simulation simulations simular simulacion simulaciones", "season seasons seasonal temporada temporadas campana campanas zafra zafras",
  "planting sowing sow sembrar siembra siembras", "date dates fecha fechas", "harvest cosecha cosechas",
  "initial initialize initialization inicial iniciales iniciar inicializar", "condition conditions condicion condiciones",
  "state states estado estados", "year years ano anos", "yrdoy yyyyddd yyddd doy julian juliano juliana",
  "nitrogen n nitrogeno nitrogenado nitrogenada", "dose doses dosis rates",
  "fertilizer fertilizers fertilization fertiliser fertilizante fertilizantes fertilizacion fertilizar abono",
  "application applications aplicacion aplicaciones aplicar", "management manejo",
  "grid matrix matrices matriz grilla combinaciones combinations",
  "scenario scenarios escenario escenarios", "heatmap mapa calor", "yield yields rendimiento rendimientos rinde rindes",
  "weather clima meteorologia meteorologico meteorologicos", "temperature temperatures temperatura temperaturas",
  "rain rainfall precipitation lluvia lluvias precipitacion precipitaciones", "radiation radiacion srad shade shading shadow sombreo sombreado sombra",
  "cycle ciclo", "anthesis floracion antesis silking", "week weeks semana semanas",
  "third thirds tercio tercios",
  "population populations density densities poblacion poblaciones densidad densidades",
  "plant plants planta plantas", "biomass biomasa", "leaf leaves foliar hoja hojas",
  "organ organs organo organos", "growth crecimiento", "index indice", "stress estres",
  "nitrate nitrates nitrato nitratos", "uptake absorcion", "leaching lixiviacion",
  "warming warmer calentamiento", "humidity humedad", "wind viento", "evapotranspiration evapotranspiracion",
  "observed observations observaciones observado observados observada observadas",
  "calibrate calibration calibrar calibra calibracion", "validation validate validar validacion",
  "result results resultado resultados", "station stations estacion estaciones",
  "daily diario diaria diarios diarias", "hourly horario horaria horarios horarias",
  "irrigation irrigations irrigate irrigated riego riegos regar regado", "rainfed dryland secano",
  "water agua hidrico hidrica", "available disponible disponibles aprovechable", "capacity capacidad", "soil soils suelo suelos", "layer layers capa capas",
  "profile profiles perfil perfiles", "residue residues rastrojo rastrojos residuo residuos",
  "cultivar cultivars variety varieties variedad variedades cultivares", "genotype genotypes genotipo genotipos",
  "change changes modify edit editing editar edicion modificar cambiar ajustar", "read leer importar import cargar",
  "write save export exportar exporta escribir guardar", "file files archivo archivos",
  "example examples ejemplo ejemplos", "format formats formato formatos", "plot plots grafico graficos graficar",
]) {
  const words = row.split(" ");
  for (const word of words) concepts.set(word, words[0]);
}

// Weaker matches bridge field codes, agronomic vocabulary and API terminology.
// Keep them directional: e.g. a crop rotation suggests a session, not vice versa.
const related = new Map(Object.entries({
  date: ["yrdoy"], year: ["yrdoy"], initial: ["ic", "icdat"],
  rotation: ["session"], previous: ["rotation", "pcr"], planting: ["pdate"],
  dose: ["famn", "fertilizer"], nitrogen: ["famn", "nicm"], fertilizer: ["nitrogen", "famn"],
  grid: ["heatmap", "treatment"], scenario: ["grid", "treatment"], yield: ["hwam"],
  radiation: ["srad", "weatherday"], cycle: ["pdat", "hdat"], anthesis: ["adat", "adap"],
  temperature: ["tmax", "tmin", "warming"], warming: ["tmax", "tmin", "temperature"],
  humidity: ["rhum"], population: ["ppop", "ppoe"], leaf: ["laid", "lai"], lai: ["laid"],
  weather: ["wth"], soil: ["sol"], change: ["scale", "add", "day", "write"],
  read: ["from"], write: ["to"], rain: ["weather"],
}));
// Generic words and units should not outrank the topic in a sentence.
const common = new Set(["simulate", "file", "data", "kg", "ha", "mm"]);
const skip = new Set("cropsimpy de del la las el los un una para por al en con como and the of for in by with".split(" "));
const fold = text => text.toLowerCase().normalize("NFD").replace(/\p{M}/gu, "");
const concept = word => concepts.get(word) ?? word;
const words = text => new Set((fold(text.replace(/([a-z])([A-Z])/g, "$1 $2")).match(/[a-z0-9]+/g) ?? []).map(concept));

// Correct an adjacent transposition only when it uniquely identifies a known
// word. Never reinterpret a qualified API name, file path, or numerical code.
function queryConcept(word) {
  if (concepts.has(word) || !/^[a-z]{5,24}$/.test(word)) return concept(word);
  let match;
  for (let i = 1; i < word.length; i++) {
    const corrected = word.slice(0, i - 1) + word[i] + word[i - 1] + word.slice(i + 1);
    const candidate = concepts.get(corrected);
    if (candidate && match && candidate !== match) return word;
    if (candidate) match = candidate;
  }
  return match ?? word;
}

function termsFor(query) {
  // Keep qualified names intact. An unknown member must not silently match its class.
  const raw = (fold(query).replace(/\b(?:scripts|data)\//g, "").match(/\w+(?:[.#]\w+)*/g) ?? [])
    .filter(t => (t.length > 1 || t === "n") && !skip.has(t));
  const tokens = raw.map(queryConcept);
  const terms = new Set(tokens);
  // A connector should refer to a crop, not to a date or operation such
  // as applying fertilizer after planting. Spanish also allows a trailing adjective.
  if (tokens.filter(t => cropTerms.has(t)).length > 1 && tokens.some((term, i) => {
    if (["after", "next", "previous"].includes(term) && cropTerms.has(tokens[i + 1])) return true;
    return raw[i] === "siguiente" && cropTerms.has(tokens[i - 1]) &&
      !["year", "season", "date", "week", "planting", "harvest"].includes(tokens[i + 1]);
  })) terms.add("rotation");
  return { raw, terms: [...terms] };
}

export function sdkTerms(query) {
  return new Set(termsFor(query).terms);
}

// Only surface annotated arithmetic where multiple topic words occur in
// the same SDK comment. A shared unit or module alone is not evidence.
export async function calculationFor(query, runtime) {
  if (!runtime?.reference) return;
  const { calculations } = await loadIndex(runtime);
  const terms = sdkTerms(query);
  let best = 0, match;
  for (const [source, description, expression] of calculations) {
    const labels = [...words(description)].filter(x => !skip.has(x) && !common.has(x) && x.length > 2);
    const overlap = labels.filter(t => terms.has(t)).length;
    if (overlap < 2 || overlap * 2 < labels.length) continue;
    const score = overlap + overlap / labels.length + (terms.has(source.split("/")[0]) ? .5 : 0);
    if (score > best) {
      best = score;
      match = source + " " + description + "\n" + expression;
    }
  }
  return match;
}

const prepared = new WeakMap();

function searchable(entry) {
  if (!prepared.has(entry)) {
    const name = fold(entry.name);
    const text = entry.text.replace(/^from .+ import .+\n?/, "");
    const leaf = entry.kind === "example" ? entry.name.split("/").at(-1) : entry.name.split(".").at(-1);
    prepared.set(entry, {
      name, signature: fold(entry.signature), text: fold(text),
      title: words([entry.heading, leaf].join(" ")), body: words(text), lead: words(text.slice(0, 160)),
      owner: words(entry.name), kind: entry.kind.toLowerCase(),
      symbols: new Set((entry.symbols ?? []).map(fold)), site: words(entry.site ?? ""),
      writes: new Set((entry.writes ?? []).map(fold)),
      fields: new Set(entry.kind === "class" ? [...entry.signature.matchAll(/(?:\(|, )(\w+):/g)]
        .map(match => fold(match[1])) : []),
    });
  }
  return prepared.get(entry);
}

function rank(entry, { raw, terms }, crops) {
  const { name, signature, text, title, body, lead, owner, kind, symbols, site, fields, writes } = searchable(entry);
  if (kind === "output") return raw.includes(name) ? 110 : 0;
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
    else if (symbols.has(term) && /[._]/.test(term)) score += 18;
    else if (term.includes("_") && name.includes(term)) score += 12;
    else if (term.includes(".") && text.includes(term)) score += kind === "example" ? 20 : 15;
  }
  for (const term of terms) {
    // Reward coverage without requiring every word. A useful example can
    // match the technique even when it uses a different crop.
    if (crops?.has(term) && terms.length > 1) {
      if (entry.crop === term) score += 5;
      else if (body.has(term) || title.has(term)) score += 2;
      continue;
    }
    if (terms.length > 1 && common.has(term) && name !== term) {
      if (title.has(term) || body.has(term)) score += 3;
      continue;
    }
    if (site.has(term) && !concepts.has(term) && !/^\d+$/.test(term)) score += 22;
    else if (writes.has(term)) score += 17;
    else if (fields.has(term) && !concepts.has(term)) score += 12;
    else if (kind === term) score += 18;
    else if (title.has(term)) score += lead.has(term) ? 15 : 12;
    else if (lead.has(term)) score += 8;
    else if (body.has(term)) score += 5;
    else if (symbols.has(term) && !concepts.has(term)) score += 7;
    else if (owner.has(term)) score += 3;
    else if (signature.includes(term + ":")) score += 2;
    for (const hint of related.get(term) ?? []) {
      if (writes.has(hint) || fields.has(hint) || title.has(hint)) score += 5;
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

// Rank the actual entries without copying the model inputs or changing catalog
// order. Crop is a preference, not a filter on transferable techniques.
export async function rankedExamples(query, runtime) {
  const examples = await sdkExamples(runtime);
  if (!query.trim()) return examples;
  const search = termsFor(query);
  // An example can use day.tmax when the documentation uses WeatherDay.tmax.
  for (const name of search.raw) {
    const member = name.split(".").at(-1);
    if (name.includes(".") && !search.terms.includes(member) &&
        examples.some(e => searchable(e).symbols.has(member))) search.terms.push(member);
  }
  const crops = new Set(examples.map(e => e.crop).filter(c => c && c !== "all"));
  return examples.map(entry => ({ entry, score: rank(entry, search, crops) }))
    .filter(m => m.score > 0).sort((a, b) => b.score - a.score).map(m => m.entry);
}


export async function outputDefinitions(question, runtime) {
  const codes = new Set(question.toUpperCase().match(/\b[A-Z][A-Z0-9#%]{2,5}\b/g) ?? []);
  return (await loadIndex(runtime)).entries.filter(e => e.kind === "output" && codes.has(e.name))
    .slice(0, 6).map(e => e.name + " = " + e.text);
}

export async function cropCodes(terms, runtime) {
  const { cropNames } = await loadIndex(runtime);
  return Object.entries(cropNames).filter(([, name]) => terms.has(fold(name)))
    .map(([code, name]) => name + "=" + code);
}

export async function experimentApi(runtime) {
  return (await loadIndex(runtime)).experimentApi;
}

// Resolve names only against the static API catalog. A query never becomes
// Python, a URL, or a path. Keep examples and Fortran out of symbol search.
const isSymbol = e => /^(class|function|method|instance method|property)$/.test(e.kind);
const importOf = e => e.text.match(/^from (\S+) import \w+/);
const descriptionOf = e => e.text.replace(/^from .+ import .+\n?/, "").trim();
function namesOf(e) {
  const names = [e.name, importOf(e)?.[1] + "." + e.name];
  const anchor = e.path?.split("#")[1];
  if (anchor?.endsWith("." + e.name)) names.push(anchor);
  return names;
}

export async function searchSdk({ query, limit = 5 }, runtime) {
  if (typeof query !== "string" || !query.trim() || query.length > 200 ||
      !Number.isInteger(limit) || limit < 1 || limit > 8) throw new Error("Use a short SDK query and 1–8 results.");
  const { version, entries } = await loadIndex(runtime);
  const search = termsFor(query);
  const key = query.trim().replace(/\(\)$/, "");
  const api = entries.filter(isSymbol);
  const counts = new Map();
  const hits = api.map(e => {
    counts.set(e.name, (counts.get(e.name) || 0) + 1);
    const names = namesOf(e);
    const score = names.includes(key) ? 1000 : names.map(fold).includes(fold(key)) ? 900 : rank(e, search);
    return { e, score };
  }).filter(m => m.score > 0).sort((a, b) => b.score - a.score);
  const results = hits.slice(0, limit).map(({ e }) => {
    const summary = descriptionOf(e).split("\n")[0];
    const symbol = counts.get(e.name) > 1 ? namesOf(e)[1] : e.name;
    return { symbol, kind: e.kind, import: importOf(e)?.[0], summary: clip(summary || e.signature, 120) };
  });
  return { version, results };
}

export async function inspectSdk({ symbol }, runtime) {
  if (typeof symbol !== "string" || !symbol.trim() || symbol.length > 200) throw new Error("Use one exact SDK symbol.");
  const { version, entries } = await loadIndex(runtime);
  const api = entries.filter(isSymbol);
  const key = symbol.trim().replace(/\(\)$/, "");
  const field = fold(key.split(".").at(-1));
  const parent = key.slice(0, -field.length - 1);
  // Case matters when module.Class and Class.method differ only in case.
  let exact = api.filter(e => namesOf(e).includes(key));
  if (!exact.length) exact = api.filter(e => namesOf(e).map(fold).includes(fold(key)));
  const matches = exact.length ? exact : api.filter(e =>
    Object.hasOwn(e.fields ?? {}, field) && namesOf(e).map(fold).includes(fold(parent)));
  if (matches.length !== 1) {
    const { results } = await searchSdk({ query: matches.length ? symbol : parent || symbol, limit: 3 }, runtime);
    return { version, found: false, symbol, suggestions: results };
  }
  const e = matches[0];
  const doc = descriptionOf(e);
  if (!exact.length) {
    const name = e.name + "." + field;
    return { version, symbol: name, kind: "field", import: importOf(e)?.[0],
      signature: name + ": " + e.fields[field],
      documentation: doc.split("\n").find(line => line.startsWith(field + ":")) ?? "" };
  }
  const result = { version, symbol: e.name, kind: e.kind, import: importOf(e)?.[0], signature: clip(e.signature, 1500) };
  if (e.dataclass) result.dataclass = e.dataclass;
  if (result.signature !== e.signature) result.truncated = true;
  const members = api.filter(m => m.name.startsWith(e.name + ".") && importOf(m)?.[0] === result.import);
  if (members.length) result.members = members.map(m => m.name.split(".").at(-1)).slice(0, 45);
  const types = new Set(e.signature.match(/\b[A-Z]\w+/g));
  const related = api.filter(m => m.kind === "class" && m.name !== e.name && types.has(m.name));
  if (related.length) result.related = related.slice(0, 12).map(m => m.name);
  if (e.fields) {
    result.fields = {};
    for (const [name, type] of Object.entries(e.fields)) {
      if (JSON.stringify(result).length + name.length + type.length > 3000) {
        result.truncated = true;
        break;
      }
      result.fields[name] = type;
    }
  }
  result.documentation = clip(doc, Math.max(180, Math.min(1100, 3300 - JSON.stringify(result).length)));
  return result;
}

// Resolve file readers against public callables in this exact wheel. Return
// only compact signatures, never paths or file contents to the index loader.
export async function dataReaders(files, runtime) {
  if (!runtime?.reference || !files.length) return [];
  const formats = new Set(files.map(path => path.split(".").at(-1).toLowerCase()));
  if ([...formats].some(ext => /^[a-z]{2}x$/.test(ext))) formats.add("filex");
  const { entries } = await loadIndex(runtime);
  const found = [];
  for (const e of entries) {
    if (e.kind !== "function" && e.kind !== "method") continue;
    const match = e.name.match(/^(?:\w+\.from_|read_)([a-z0-9]+)(_ids)?$/);
    if (!match || !formats.has(match[1]) || (e.kind === "function" && !match[2])) continue;
    const signature = e.signature.split(" -> ")[0];
    if (signature.length > 180) continue;
    const statement = e.text.split("\n")[0];
    found.push(statement + "  # " + signature);
  }
  return found.sort((a, b) => Number(b.includes(".from_")) - Number(a.includes(".from_"))).slice(0, 8);
}

export async function exampleSources(runtime) {
  return new Map((await sdkExamples(runtime)).map(e => [e.name, [e.text, e.site, ...(e.symbols ?? [])].join(" ")]));
}

// Internal context assembly ranks examples separately. Keep the default
// mixed catalog for the public lookup_reference MCP tool.
export async function lookupReference({ query, limit = 3, includeExamples = true }, runtime) {
  if (typeof query !== "string" || !query.trim() || query.length > 200 ||
      !Number.isInteger(limit) || limit < 1 || limit > 5) throw new Error("Use a short API query and 1–5 results.");
  const search = termsFor(query);
  const { entries, origin, version } = await loadIndex(runtime);
  // Keep a full method signature and unit descriptions in reach without sending
  // whole reference pages or the example scripts through the model context.
  const matches = entries.filter(entry => includeExamples || entry.kind !== "example")
    .map(entry => ({ entry, score: rank(entry, search) }))
    .filter(m => m.score > 0).sort((a, b) => b.score - a.score).slice(0, limit);
  if (search.raw.length === 1 && matches[0]?.score >= 90) {
    // One exact API symbol needs no unrelated results.
    while (matches.at(-1).score < 90) matches.pop();
  }
  const results = [];
  let remaining = 4200;
  for (const { entry } of matches) {
    const { name, kind, signature, text, path } = entry;
    const result = { name, kind, signature: clip(signature, 850), text: "", url: new URL(path, origin).href };
    const room = remaining - JSON.stringify(result).length;
    if (room < 100) break;
    // A long class description can hide precisely the field the caller asked for.
    // Move matching unit comments above the excerpt while preserving its import.
    let excerpt = text;
    if (kind === "class" && text.length > 480) {
      const [header, ...lines] = text.split("\n");
      const requested = new Set(search.raw.map(s => s.split(".").at(-1)));
      const focused = lines.filter(line => requested.has(fold(line.split(":")[0])) && line.includes(":"));
      if (focused.length) excerpt = [header, ...focused, ...lines.filter(line => !focused.includes(line))].join("\n");
    }
    result.text = clip(excerpt, Math.min(room, 1050));
    results.push(result);
    remaining -= JSON.stringify(result).length;
  }
  return { version, results };
}
