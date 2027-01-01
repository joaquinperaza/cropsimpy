import { element as el } from "./util.js";
import { baseName, cleanPath } from "./workspace.js";
import { renderForm } from "./input-forms.js";
import { withoutEcotype } from "./cultivar-coefficients.js";

const types = {
  soil: {
    title: "Soil", sample: "Soil.SOL", description: "Define soil layers, water limits and organic matter.",
    hint: "Three sample loam layers",
    glyph: "M3 7 12 3l9 4-9 4z M3 12l9 4 9-4 M3 17l9 4 9-4",
  },
  weather: {
    title: "Weather", sample: "UYDE2601.WTH", description: "Set the station and edit or paste daily observations.",
    hint: "Sample days in January 2026",
    glyph: "M12 2v2 M4 10H2 M5 3l2 2 M19 3l-2 2 M6 12a6 6 0 0 1 11-5 M8 18a3 3 0 0 1 0-6 5 5 0 0 1 9.5-1A3.5 3.5 0 0 1 18 18z M10 20l-1 2 M15 20l-1 2",
  },
  experiment: {
    title: "Experiment", description: "Configure treatments, planting and crop management.",
    glyph: "M9 5H5v16h14V5h-4 M9 3h6v4H9z M12 18v-3 M12 15q-5 0-5-5 5 0 5 5 0-5 5-5 0 5-5 5",
  },
  cultivar: {
    title: "Cultivar", description: "Compare, edit and copy cultivars or ecotypes.",
    glyph: "M4 3c0 9 16 9 16 18M20 3c0 9-16 9-16 18M5 6h14M8 9h8M8 15h8M5 18h14",
  },
};

// The crops with sample files, and the model that reads the genotype files of each.
const crops = {
  WH: { name: "Wheat", model: "CSCER" }, BA: { name: "Barley", model: "CSCER" },
  MZ: { name: "Maize", model: "MZCER" }, SB: { name: "Soybean", model: "CRGRO" },
  CN: { name: "Canola", model: "CRGRO" },
  SG: { name: "Sorghum", model: "SGCER" },
  RI: { name: "Rice", model: "RICER" },
  PT: { name: "Potato", model: "PTSUB" },
};

// Multiple models can use the same experiment and different genotype files.
const genotypes = {
  ...crops,
  WHAPS: { name: "Wheat (APSIM-NWheat)", model: "WHAPS" },
  MZIXM: { name: "Maize (IXIM)", model: "MZIXM" },
  WHCRP: { name: "Wheat (CROPSIM)", model: "CSCRP" },
  BACRP: { name: "Barley (CROPSIM)", model: "CSCRP" },
};

/**
 * The genotype files that can be created, as [label, crop.extension]. A model without an
 * ecotype file (CERES-Rice) offers its cultivars only.
 */
export function genotypeOptions(table = genotypes) {
  const options = [];
  for (const [code, { name, model }] of Object.entries(table)) {
    options.push([name + " · Cultivars (.CUL)", code + ".CUL"]);
    if (!withoutEcotype.has(model)) options.push([name + " · Ecotypes (.ECO)", code + ".ECO"]);
  }
  return options;
}

export function candidate(path) {
  if (/\.(cul|eco)$/i.test(path)) return "cultivar";
  if (/\.sol$/i.test(path)) return "soil";
  if (/\.wt[hg]$/i.test(path)) return "weather";
  if (/\.[a-z]{2}x$/i.test(path)) return "experiment";
  return /\.json$/i.test(path) ? "json" : null;
}

function glyph(kind) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS(svg.namespaceURI, "path");
  path.setAttribute("d", types[kind].glyph);
  svg.append(path);
  return svg;
}

const button = (text, onclick, cls = "") => el("button", { type: "button", class: cls, text, onclick });

export function gallery({ workspace, create, open, upload }) {
  const cards = el("div", { class: "input-cards" });
  for (const [kind, type] of Object.entries(types)) {
    const genotype = kind === "cultivar";
    let picker;
    if (!type.hint) {
      picker = el("select", { "aria-label": genotype ? "Crop and file type" : "Experiment crop" });
      const options = genotype ? genotypeOptions()
        : Object.entries(crops).map(([code, { name }]) => [name, code]);
      for (const [label, value] of options) picker.add(new Option(label, value));
    }
    cards.append(el("article", { class: "input-card " + kind },
      glyph(kind), el("h2", { text: type.title + " Editor" }),
      el("p", { text: type.description }),
      picker ?? el("span", { class: "input-hint", text: type.hint }),
      button(genotype ? "New file" : "New " + kind, () => {
        const [code, extension] = picker?.value.split(".") ?? [];
        create(kind, code, extension);
      }, "input-primary")));
  }
  const list = el("div", { class: "input-files" });
  const search = el("input", { type: "search", placeholder: "Filter by name", "aria-label": "Filter workspace inputs" });
  const files = workspace.files().filter(candidate);
  function refresh() {
    list.replaceChildren();
    for (const path of files.filter(p => p.toLowerCase().includes(search.value.toLowerCase()))) {
      const kind = candidate(path);
      const row = button("", () => open(path), "input-row " + kind);
      row.append(types[kind] ? glyph(kind) : el("span", { text: "{}" }),
        el("span", { text: path }), el("small", { text: /\.eco$/i.test(path) ? "Ecotype" : types[kind]?.title ?? "JSON" }));
      list.append(row);
    }
    if (!list.childElementCount) list.append(el("p", { text: "No matching files. Open a DSSAT or cropsimpy JSON file to get started." }));
  }
  search.oninput = refresh;
  refresh();
  return el("div", { class: "page-content inputs-home" },
    el("h1", { text: "Inputs" }),
    el("p", { text: "Start from sample data or edit a file in your workspace." }), cards,
    el("div", { class: "input-list-tools" }, el("h2", { text: "Workspace inputs" }), search,
      button("Open file…", upload)), list);
}

export async function newInput({ kind, crop, extension, workspace, python, ask, table = genotypes }) {
  const genotype = kind === "cultivar";
  if (genotype && extension === "ECO" && withoutEcotype.has(table[crop].model)) {
    throw new Error(`${table[crop].name} has no ecotype file: its model reads cultivars only.`);
  }
  const name = genotype ? `${table[crop].name}.${extension}` : types[kind].sample ?? `Experiment.${crop}X`;
  const suggested = workspace.freePath(name);
  const suffix = name.slice(name.lastIndexOf("."));
  const hint = genotype ? `Use ${suffix}.` : `Use ${suffix} or .json.`;
  const answer = await ask(`Create a file from sample data. ${hint}`, suggested, { ok: "Create" });
  if (!answer) return;
  const path = cleanPath(answer);
  if (workspace.exists(path)) throw new Error(`${path} already exists. Choose a new name.`);
  const valid = genotype || kind === "experiment" ? path.toUpperCase().endsWith(suffix) : candidate(path) === kind;
  if (!valid && (genotype || candidate(path) !== "json")) throw new Error(hint);
  const format = candidate(path) === "json" ? "json" : "dssat";
  if (python.state === "running") throw new Error("Wait for Python to finish before creating inputs.");
  const result = await python.input({ action: "new", path, kind, crop, format });
  if (workspace.exists(path)) throw new Error("The name is already in use.");
  await workspace.write(path, result.text);
  return path;
}

export function formView(tab, parsed, { files, save, discard, changed }) {
  const { kind, format, data } = parsed;
  const host = el("div", { class: "input-host" });
  const status = el("span", { class: "input-status", role: "status" });
  const undo = button("Revert", discard);
  const commit = button("Save", save, "input-primary");
  const title = el("strong", { text: types[kind].title + " Editor" });
  const bar = el("div", { class: "input-bar " + kind }, glyph(kind), title,
    el("span", { class: "input-path", text: baseName(tab.path), title: tab.path }), status, undo, commit);
  const root = el("div", { class: "input-sheet" }, bar, host);
  const draft = {
    kind, format, data, root, dirty: false, version: 0, source: tab.model.getVersionId(),
    update(message, error = false) {
      status.textContent = message;
      status.classList.toggle("invalid", error);
      undo.disabled = !draft.dirty || !!draft.saving;
      commit.disabled = !!draft.saving;
    },
  };
  draft.controls = renderForm(host, { data, kind, files, path: tab.path, onChange() {
    draft.version++;
    draft.dirty = true;
    draft.update("Unsaved");
    changed();
  } });
  draft.update("");
  return draft;
}
