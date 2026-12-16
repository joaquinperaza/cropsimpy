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

const aliases = new Map(Object.entries({
  clima: "weather", suelo: "soil", experimento: "experiment", trigo: "wheat",
  cebada: "barley", maiz: "maize", soja: "soybean", ejemplo: "example", formato: "format",
}));

function rank(entry, terms) {
  const name = entry.name.toLowerCase();
  const kind = entry.kind.toLowerCase();
  const body = entry.text.toLowerCase();
  const signature = entry.signature.toLowerCase();
  let score = 0;
  for (const term of terms) {
    if (term === name || term.endsWith("." + name)) score += 100;
    else if (kind === "class" && term.startsWith(name + ".") &&
             signature.includes(term.slice(name.length + 1) + ":")) score += 90;
    else if (kind === term) score += 15;
    else if (name.endsWith("." + term)) score += 14;
    else if (name.startsWith(term + ".")) score += 10;
    else if (name.split(/[./_]+/).includes(term)) score += 7;
    else if (body.includes(term)) score += 4;
    else if (signature.includes(term)) score += 2;
  }
  return score;
}

const clip = (text, max) => text.length > max ? text.slice(0, max - 1) + "…" : text;

export async function exampleSources(runtime) {
  if (!runtime.reference) return new Map();
  const { entries } = await loadIndex(runtime);
  return new Map(entries.filter(e => e.kind === "example").map(e => [e.name, e.text]));
}

export async function lookupReference({ query, limit = 3 }, runtime) {
  if (typeof query !== "string" || !query.trim() || query.length > 200 ||
      !Number.isInteger(limit) || limit < 1 || limit > 5) throw new Error("Use a short API query and 1–5 results.");
  const terms = new Set((query.toLowerCase().normalize("NFD").replace(/\p{M}/gu, "")
    .match(/\w+(?:\.\w+)*/g) ?? []).filter(t => t.length > 1 && t !== "cropsimpy")
    .map(t => aliases.get(t) ?? t));
  const { entries, origin, version } = await loadIndex(runtime);
  // Keep a full method signature and unit descriptions in reach without sending
  // whole reference pages or the example scripts through the model context.
  const matches = entries.map(entry => ({ entry, score: rank(entry, terms) }))
    .filter(m => m.score > 0).sort((a, b) => b.score - a.score).slice(0, limit);
  if (terms.size === 1 && matches[0]?.score >= 90) {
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
