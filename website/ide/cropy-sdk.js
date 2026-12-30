// Retrieval is local to the IDE build. Never inspect user files here. Agent can
// opt into workspace discovery with list_files, Chat gets only public facts.
import { calculationFor, cropCodes, experimentApi, lookupReference, outputDefinitions, rankedExamples, sdkExamples, sdkTerms } from "./cropy-reference.js";

const compact = text => text.replace(/\s+/g, " ").trim();
const clip = (text, n) => text.length > n ? text.slice(0, n - 1) + "…" : text;

export async function sdkContext({ question, agent, history = [] }, runtime, workspace) {
  if (!runtime.reference) return "";
  const entries = await sdkExamples(runtime);
  const terms = sdkTerms(question);
  const crops = new Set(entries.filter(e => e.setup).map(e => e.crop));
  const requested = [...crops].filter(crop => terms.has(crop) || (crop === "maize" && terms.has("ixim")));
  const lines = [];
  let remaining = 4000;
  function add(text) {
    if (!text || text.length + 1 > remaining) return;
    lines.push(text);
    remaining -= text.length + 1;
  }
  if (terms.has("ixim")) {
    add('IXIM maize: pass model="MZIXM" to simulate with MZIXM048.CUL, MZIXM048.ECO and MZIXM048.SPE. ' +
      'Use the bundled corrected ECO. DSSAT 4.8.6.4 reads PEAR and integer CDAY from the same cell. ' +
      'See scripts/maize_ixim.py. The default maize model is MZCER.');
  }
  const cropsim = /\b(?:CSCRP(?:048)?|CROPSIM|(?:BA|WH)CRP048)\b/i.test(question);
  if (cropsim && entries.some(e => e.symbols?.includes("CSCRP048"))) {
    add('CROPSIM wheat or barley: simulate(..., model="CSCRP048") with WHCRP048 or BACRP048 ' +
      'for all three files (.CUL, .ECO, .SPE). Check SMODEL in the selected FileX treatment first. ' +
      'An explicit valid FileX model takes precedence. The default for both crops is CSCER048.');
  }
  if (agent && runtime.packages?.includes("tqdm")) {
    add("IDE console progress for simulation loops and multi-stage scripts: from tqdm import tqdm " +
      "(bundled, no install). A single tqdm bar updates in place as work completes.");
  }
  if (agent && workspace) add("Unused path for a NEW script only: " + workspace.freePath("analysis.py"));
  // Search exact identifiers separately so an explicit API question doesn't
  // lose its method signature to a high-frequency topic or an unrelated crop.
  const symbols = [...new Set(question.match(/\b[A-Z]\w*\.\w+|\b\w+_\w+\b/g) ?? [])].slice(0, 3);
  const seen = new Set();
  for (const query of symbols) {
    const { results: [hit] } = await lookupReference({ query: query.slice(0, 200), limit: 1, includeExamples: false }, runtime);
    if (hit && !seen.has(hit.name)) {
      add([hit.signature || hit.name, clip(compact(hit.text), 300)].join("\n"));
      seen.add(hit.name);
    }
  }
  const definitions = await outputDefinitions(question, runtime);
  if (definitions.length) add("DSSAT output variables. dm = dry matter. " + definitions.join(". "));
  for (const definition of definitions) seen.add(definition.split(" ")[0]);
  const codes = await cropCodes(terms, runtime);
  if (codes.length) add("Requested DSSAT crop codes: " + codes.join(", "));
  const calculation = await calculationFor(question, runtime);
  if (calculation) add("Related SDK source (internal variables, verify units and map to public fields): " + calculation);
  if (agent && (requested.length || terms.has("experiment") || terms.has("simulate") || terms.has("treatment"))) {
    add(await experimentApi(runtime));
  }
  if (agent && (terms.has("nitrogen") || terms.has("fertilizer"))) {
    add("For a dose sweep, copy the experiment and reuse experiment.fertilizer(t.mf).applications " +
      "when present. Account for all events. Each FertilizerApplication uses fmcd (material code), " +
      "facd (method), fdep (cm), famn (kg N/ha), and fdate (datetime.date) or fday according to management. " +
      "Check the actual total in result.summary['NICM'].");
  }
  // Catalog rows come from this package's CUL/ECO readers at build time.
  // A matching workspace path may have been edited or replaced after import.
  if (agent && terms.has("cultivar") && workspace?.isFile) {
    const catalogs = new Map();
    for (const e of entries) {
      if (!e.cultivars?.length || (requested.length && !requested.includes(e.crop))) continue;
      const cul = e.setup?.match(/from_cul\('([^']+)'/)?.[1];
      const eco = e.setup?.match(/from_eco\('([^']+)'/)?.[1];
      if (["wheat", "barley"].includes(e.crop) && /(?:WH|BA)CRP048\.CUL$/.test(cul ?? "") !== cropsim) continue;
      if (!cul || !eco || catalogs.has(cul) || !workspace.isFile(cul) || !workspace.isFile(eco)) continue;
      catalogs.set(cul, e.crop + " " + cul + " " + e.cultivars.map(c => c.id).join(","));
    }
    if (catalogs.size) {
      add("Sample cultivar IDs from bundled catalogs. Verify against current files. " +
        "For each ID use Cultivar.from_cul(cul_path, id) and Ecotype.from_eco(eco_path, cultivar.eco).");
      for (const row of catalogs.values()) add(row);
    }
  }
  // A nearby example may describe a different location, crop or subset
  // of the available data. Keep it out of the default analysis plan.
  const focus = [...terms].filter(term => !crops.has(term)).join(" ").slice(0, 200);
  if (terms.has("example")) {
    const ranked = await rankedExamples(question, runtime);
    const byTopic = focus ? await rankedExamples(focus, runtime) : [];
    const previous = history.at(-2)?.text;
    const prior = previous && terms.size < 6 ? await rankedExamples(previous, runtime) : [];
    const examples = new Set([ranked[0], byTopic[0], ...ranked.slice(1, 4), prior[0]].filter(Boolean));
    for (const e of [...examples].slice(0, 4)) {
      add(e.name + " — " + clip(compact(e.text.split("\n")[0]), 132));
    }
  }
  const query = focus || question.slice(0, 200);
  if (query.trim()) {
    const { results } = await lookupReference({ query, limit: agent ? 2 : 4, includeExamples: false }, runtime);
    const matches = results.filter(h => !seen.has(h.name));
    for (const [i, hit] of matches.entries()) {
      // Keep a useful name or signature for each hit when a calculation or
      // the treatment map has already consumed most of the context.
      const budget = Math.floor(remaining / (matches.length - i)) - 1;
      if (budget < 32) break;
      const detail = clip(hit.signature || hit.name, 170) + " " + clip(compact(hit.text), agent && !calculation ? 170 : 450);
      add(clip(detail, budget));
    }
  }
  return lines.join("\n");
}

// Attach only facts from the installed SDK, never guessed fixes based on a
// message or a user-provided URL. Calls to third-party packages stay untouched.
export async function errorReference(error, runtime) {
  if (!runtime.reference || !error) return;
  const message = error.trim().split("\n").at(-1);
  const match = message.match(/^TypeError: ([A-Za-z]\w*(?:\.\w+)?)\(\)/) ??
    message.match(/^AttributeError: (?:type object )?'(\w+)' (?:object )?has no attribute /) ??
    message.match(/^(?:NameError: name|ImportError: cannot import name) '(\w+)'/);
  if (!match || match[1].length > 200) return;
  const query = match[1].replace(/\.__init__$/, "");
  const { results } = await lookupReference({ query, limit: 3, includeExamples: false }, runtime);
  const hit = results.find(r => r.name === query);
  if (hit) return { signature: hit.signature, documentation: clip(hit.text, 450) };
}
