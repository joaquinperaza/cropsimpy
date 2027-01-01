// FileX treatments link to shared levels. Editing a level changes every treatment
// using it. "Make a copy" assigns a new level only to the selected treatment.
import { button, check, choice, date, el, frac, more, nav, note, num, pct, row, section, text } from "./form-controls.js";

const cropCodes = [["WH", "Wheat"], ["BA", "Barley"], ["MZ", "Maize"], ["SB", "Soybean"], ["CN", "Canola"], ["RI", "Rice"], ["SG", "Sorghum"], ["PT", "Potato"]];
const operations = [
  ["IR001", "Irrigation"], ["IR002", "Irrigation"], ["IR003", "Irrigation"], ["IR004", "Irrigation"],
  ["IR005", "Drip"], ["IR006", "Flood depth"], ["IR007", "Water table depth"], ["IR009", "Bund height"],
];
const materials = [
  ["FE001", "Ammonium nitrate"], ["FE002", "Ammonium sulfate"], ["FE004", "Anhydrous ammonia"],
  ["FE005", "Urea"], ["FE006", "Diammonium phosphate"], ["FE007", "Monoammonium phosphate"],
  ["FE008", "Calcium nitrate"], ["FE010", "Urea ammonium nitrate"], ["FE011", "Calcium ammonium nitrate"],
  ["FE013", "Single superphosphate"], ["FE014", "Triple superphosphate"], ["FE016", "Potassium chloride"],
];
const methods = [["AP001", "Surface"], ["AP002", "Incorporated"], ["AP003", "Banded on surface"]];
const reported = [["N", "None"], ["R", "Calendar dates"], ["D", "Days after planting"]];
const boolean = [["Y", "Yes"], ["N", "No"]];
const amount = (key, label) => num(key, label, "kg/ha", 0);
const cm = (key, label) => num(key, label, "cm", 0);
const integer = (key, label, min = 0, max) => ({ ...num(key, label, "", min, max), integer: true });
const metadata = [
  text("name", "Experiment code", { required: true }),
  text("description", "Description", { wide: true, empty: "" }),
];
const treatmentFields = [
  text("tname", "Treatment name", { wide: true, empty: "" }),
  { ...integer("n", "Treatment number", 1, 999), required: true },
  ...[integer("r", "Rotation", 0, 99), integer("o", "Rotation option", 0, 9), integer("c", "Crop component", 0, 9)]
    .map((field) => ({ ...field, required: true })),
];

const simulation = [
  ["general", "Simulation period", [
    date("sdate", "Start date"), integer("nyers", "Years", 1), integer("nreps", "Replicates"),
    text("smodel", "Model code"), text("sname", "Simulation name", { wide: true }),
  ]],
  ["management", "Management rules", [
    text("plant", "Planting", { options: [["R", "Reported date"], ["A", "Automatic"], ["F", "Forced by last date"]] }),
    text("irrig", "Irrigation", { options: [...reported, ["A", "Auto refill"], ["F", "Auto fixed amount"],
      ["E", "Auto by water loss"], ["T", "Fixed by water loss"], ["P", "Reported then refill"], ["W", "Reported then fixed"]] }),
    text("ferti", "Fertilizer", { options: reported }),
    text("resid", "Residues", { options: [...reported, ["A", "Automatic"]] }),
    text("harvs", "Harvest", { options: [...reported, ["M", "At maturity"], ["A", "Automatic"]] }),
  ]],
  ["options", "Processes", [
    text("water", "Water balance", { options: boolean }), text("nitro", "Nitrogen balance", { options: boolean }),
    text("symbi", "Nitrogen fixation", { options: boolean }), text("till", "Tillage", { options: boolean }),
  ]],
  ["planting", "Automatic planting", [
    date("pfrst", "Earliest date"), date("plast", "Latest date"), cm("ph2od", "Soil depth"),
    pct("ph2ol", "Minimum water"), pct("ph2ou", "Maximum water"),
    num("pstmn", "Minimum soil temp.", "°C"), num("pstmx", "Maximum soil temp.", "°C"),
  ]],
  ["irrigation", "Automatic irrigation", [
    cm("imdep", "Management depth"), pct("ithrl", "Trigger"), pct("ithru", "Target"),
    text("imeth", "Method", { suggestions: operations }), num("iramt", "Fixed amount", "mm", 0), frac("ireff", "Efficiency"),
    num("avwat", "Available water", "mm", 0), num("ifreq", "Minimum interval", "days", 0),
  ]],
  ["methods", "Model methods", [
    text("photo", "Photosynthesis code"), text("evapo", "Evapotranspiration code"),
    text("mesom", "Organic matter", { options: [["G", "CERES"], ["P", "CENTURY"]] }),
  ]],
];

function levelDefinitions(files) {
  const weatherFiles = files.filter((name) => /\.wth$/i.test(name));
  const stations = [...new Set(weatherFiles.flatMap((name) => {
    const stem = name.split("/").at(-1).slice(0, -4).toUpperCase();
    return [stem.slice(0, 4), stem.slice(0, 8)];
  }))].map((stem) => [stem, "Workspace weather station"]);
  return {
    cu: {
      key: "cultivars", title: "Cultivar", symbol: "sprout", label: (v) => v.cname || v.ingeno,
      fields: [text("cr", "Crop code", { suggestions: cropCodes }), text("ingeno", "Cultivar ID"), text("cname", "Cultivar name")],
    },
    fl: {
      key: "fields", title: "Field", symbol: "pin", label: (v) => v.flname || v.id_field,
      fields: [
        text("id_field", "Field ID"), text("wsta", "Weather station", { suggestions: stations }), text("id_soil", "Soil ID"),
        text("flname", "Field name"), cm("sldp", "Soil depth"), text("sltx", "Texture code"),
      ],
      extra: [num("ycrd", "Latitude", "°", -90, 90), num("xcrd", "Longitude", "°", -180, 180),
        num("elev", "Elevation", "m"), num("area", "Area", "m²", 0), num("flsa", "Slope", "°"), text("fldt", "Drainage code")],
    },
    mp: {
      key: "plantings", title: "Planting", symbol: "rows", label: (v) => v.plname || v.pdate,
      rule: "plant",
      fields: [
        date("pdate", "Planting date"), date("edate", "Emergence date"), cm("pldp", "Planting depth"),
        num("ppop", "At seeding", "plants/m²", 0), num("ppoe", "At emergence", "plants/m²", 0), cm("plrs", "Row spacing"),
        text("plme", "Method", { options: [["S", "Seed"], ["T", "Transplant"]] }),
        text("plds", "Distribution", { options: [["R", "Rows"], ["B", "Broadcast"], ["H", "Hills"]] }),
        num("plrd", "Row direction", "°", 0, 360), text("plname", "Planting name"),
      ],
      // Potato needs both: the dry weight of the seed pieces and the length of their sprouts.
      extra: [amount("plwt", "Planting material"), cm("sprl", "Sprout length")],
    },
    mi: {
      key: "irrigations", title: "Irrigation", symbol: "drop", label: (v) => v.irname,
      fields: [text("irname", "Schedule name", { wide: true }), frac("efir", "Efficiency", "0–1")],
      extra: [cm("idep", "Management depth"), pct("ithr", "Trigger"), pct("iept", "Target"),
        text("iame", "Method", { suggestions: operations }), num("iamt", "Fixed amount", "mm", 0), text("ioff", "End stage")],
      list: "events", item: "irrigation", rule: "irrig", prefix: "i", defaults: { irop: "IR001", irval: 0 },
      columns: [text("irop", "Operation", { suggestions: operations }), num("irval", "Water", "mm", 0)],
    },
    mf: {
      key: "fertilizers", title: "Fertilizer", symbol: "flask", label: (v) => v.applications[0]?.fername,
      list: "applications", item: "application", rule: "ferti", prefix: "f",
      defaults: { fmcd: "FE005", facd: "AP001", famn: 0 },
      columns: [
        text("fmcd", "Material", { suggestions: materials }), text("facd", "Method", { suggestions: methods }),
        amount("famn", "N"), amount("famp", "P"), amount("famk", "K"), cm("fdep", "Depth"),
        text("fername", "Name", { width: "135px" }),
      ],
    },
    ic: {
      key: "initial_conditions", title: "Initial conditions", symbol: "layers", label: (v) => v.icname || v.icdat,
      fields: [date("icdat", "Measurement date"), text("pcr", "Previous crop", { suggestions: cropCodes }),
        amount("icres", "Residue"), amount("icrt", "Roots"), pct("icren", "Residue N"), cm("icwd", "Water table")],
      list: "layers", item: "layer",
      columns: [cm("icbl", "Base"), frac("sh2o", "Water", "cm³/cm³"), num("snh4", "NH₄", "g N/Mg", 0), num("sno3", "NO₃", "g N/Mg", 0)],
    },
    sa: {
      key: "soil_analyses", title: "Soil analysis", symbol: "flask", label: (v) => v.saname || v.sadat,
      fields: [date("sadat", "Analysis date"), text("saname", "Analysis name", { wide: true })],
      list: "layers", item: "layer",
      columns: [cm("sabl", "Base"), num("sadm", "Bulk density", "g/cm³", 0), pct("saoc", "Organic C"),
        pct("sani", "Total N"), num("saphw", "pH in water", "", 0, 14), num("sapx", "Extractable P", "mg/kg")],
    },
    mh: {
      key: "harvests", title: "Harvest", symbol: "wheat", label: (v) => v.events[0]?.hname,
      list: "events", item: "harvest", rule: "harvs", prefix: "h",
      columns: [text("hstg", "Stage"), text("hcom", "Component"), pct("hpc", "Product"), pct("hbpc", "By-product"), text("hname", "Name")],
    },
    sm: {
      key: "simulation_controls", title: "Simulation", symbol: "sliders", label: (v) => v.general?.sname,
    },
  };
}

const pages = [
  ["overview", "Treatment", []], ["field", "Field & crop", ["cu", "fl"]], ["soil", "Initial soil", ["ic", "sa"]],
  ["plant", "Planting", ["mp"]], ["water", "Irrigation", ["mi"]], ["fert", "Fertilizer", ["mf"]],
  ["harvest", "Harvest", ["mh"]], ["simulation", "Simulation", ["sm"]],
];
const additional = [
  ["mr", "residues", "Residues"], ["mt", "tillages", "Tillage"],
  ["mc", "chemicals", "Chemicals"], ["me", "environments", "Environment"],
];
const pageFor = (code) => pages.find(([, , codes]) => codes.includes(code))[0];
const nextLevel = (items, key) => items.reduce((highest, item) => Math.max(highest, Number(item[key]) || 0), 0) + 1;
const clone = (value) => JSON.parse(JSON.stringify(value));

export function experimentForm(root, data, ui, onChange, files) {
  const defs = levelDefinitions(files);
  const treatments = data.treatments;
  let current = treatments[0], page = "overview", unlinked;
  const content = el("div", "if-content");
  let chooser;
  const get = (code, treatment = current) => data[defs[code].key].find((item) => item.level === treatment[code]);
  const description = (t) => [t.n, t.tname || "Unnamed treatment"].join(" · ");
  const levelOptions = (def) => [[0, "None"], ...data[def.key].map((record) => {
    const title = def.label(record);
    return [record.level, "Level " + record.level + (title ? " · " + title : "")];
  })];

  function selectTreatment(next) {
    current = next;
    unlinked = null;
    render();
  }

  function addTreatment() {
    const n = nextLevel(treatments, "n");
    const next = { r: 1, o: 0, c: 0, ...current, n, tname: "Treatment " + n };
    if (!current) {
      for (const [code, def] of Object.entries(defs)) next[code] = data[def.key][0]?.level ?? 0;
    }
    treatments.push(next);
    selectTreatment(next);
    onChange();
  }

  function removeTreatment() {
    const i = treatments.indexOf(current);
    treatments.splice(i, 1);
    selectTreatment(treatments[Math.min(i, treatments.length - 1)]);
    onChange();
  }

  function overview() {
    const links = Object.entries(defs).map(([code, def]) => ({
      key: code, label: def.title, number: true, required: true, options: levelOptions(def),
    }));
    for (const [code, key, title] of additional) {
      if (data[key]?.length) links.push({
        key: code, label: title, number: true, required: true,
        options: [[0, "None"], ...data[key].map((v) => [v.level, "Level " + v.level])],
      });
    }
    return [
      section("table", "Experiment", ui.grid(data, metadata)),
      section("sliders", "Treatment settings", ui.grid(current, treatmentFields.slice(0, 2)),
        more("Rotation and crop components", ui.grid(current, treatmentFields.slice(2))),
        note("Choose the levels used by this treatment. Open a section above to edit its values."),
        ui.grid(current, links)),
    ];
  }

  function newItem(def, records) {
    if (def.list === "layers") {
      const base = def.columns[0].key;
      return { [base]: (Number(records.at(-1)?.[base]) || 0) + 15 };
    }
    const relative = get("sm")?.management?.[def.rule] === "D";
    const key = def.prefix + (relative ? "day" : "date");
    const start = get("mp")?.pdate ?? get("sm")?.general?.sdate;
    return { ...def.defaults, [key]: records.at(-1)?.[key] ?? (relative ? 0 : start) };
  }

  function createLevel(code, base) {
    const def = defs[code];
    const list = data[def.key];
    const value = base ? clone(base) : {};
    value.level = nextLevel(list, "level");
    if (!base && def.list) value[def.list] = [newItem(def, [])];
    if (!base && code === "sm") {
      value.general = { nyers: 1, nreps: 1, start: "S", sdate: get("mp")?.pdate };
      value.management = { plant: "R", irrig: "R", ferti: "R", harvs: "M" };
    }
    list.push(value);
    current[code] = value.level;
    draw();
    onChange();
  }

  function eventFields(def, record) {
    if (!def.prefix) return def.columns;
    const dayKey = def.prefix + "day", dateKey = def.prefix + "date";
    const entries = record[def.list];
    const hasDays = entries.some((item) => item[dayKey] != null);
    const hasDates = entries.some((item) => item[dateKey] != null);
    const relative = get("sm")?.management?.[def.rule] === "D";
    const timing = [];
    if (hasDates || !relative) timing.push(date(dateKey, "Date"));
    if (hasDays || relative) timing.push(integer(dayKey, "Days after planting", 0, 999));
    return [...timing, ...def.columns];
  }

  function events(def, level) {
    const records = level[def.list];
    const fields = eventFields(def, level);
    const add = button("+ Add " + def.item, () => {
      const next = newItem(def, records);
      records.push(next);
      draw();
      ui.focus(next, eventFields(def, level)[0].key);
      onChange();
    }, "if-add");
    const table = ui.table(records, fields, {
      name: def.title, lockLast: records.length === 1 && ["f", "h"].includes(def.prefix),
      remove(index) { records.splice(index, 1); draw(); onChange(); },
    });
    return el("div", "if-editor", table, row(add));
  }

  function simulationGroups(level) {
    return simulation.map(([key, title, fields], index) => {
      if (!level[key]) {
        return row(button("+ " + title, () => { level[key] = {}; draw(); onChange(); }));
      }
      if (key === "general" && ["WH", "BA"].includes(get("cu")?.cr)) {
        const suggestions = [["CSCER048", "CERES (default)"], ["CSCRP048", "CROPSIM"]];
        fields = fields.map(f => f.key === "smodel" ? { ...f, suggestions } : f);
      }
      const grid = ui.grid(level[key], fields);
      return index < 2 ? el("div", "if-group", el("h4", "", title), grid) : more(title, grid);
    });
  }

  function levelSection(code) {
    const def = defs[code];
    const orphan = unlinked?.code === code;
    const level = orphan ? unlinked.level : get(code);
    const panel = section(def.symbol, def.title);
    if (orphan) {
      panel.append(row(note("Editing unlinked level " + level.level),
        button("Return to treatment", () => { unlinked = null; draw(); })));
    } else {
      const select = choice(def.title + " level", levelOptions(def), current[code] ?? 0, (value) => {
        current[code] = Number(value);
        draw();
        onChange();
      });
      const tools = row(el("div", "if-grow", select), button("+ New level", () => createLevel(code)));
      if (level) tools.append(button("Make a copy", () => createLevel(code, level)));
      panel.append(tools);
      if (!level) {
        panel.append(note("This treatment has no " + def.title.toLowerCase() + " level. Choose an existing one or create a new level."));
        return panel;
      }
      const count = treatments.filter((t) => t[code] === level.level).length;
      if (count > 1) {
        panel.append(note("Edits affect " + count + " treatments. Make a copy to change only this one."));
      }
    }
    if (def.rule) {
      const method = get("sm")?.management?.[def.rule];
      const rules = simulation[1][2].find((field) => field.key === def.rule);
      if (method) {
        const label = rules.options.find(([code]) => code === method)?.[1] ?? method;
        panel.append(row(note("Management · " + label), button("Edit in Simulation", () => {
          page = "simulation";
          unlinked = null;
          draw();
          ui.focus(get("sm").management, def.rule);
        }, "if-link")));
      }
    }
    if (def.fields) panel.append(ui.grid(level, def.fields));
    if (def.extra) panel.append(more("Additional settings", ui.grid(level, def.extra)));
    if (def.list) panel.append(events(def, level));
    if (code === "sm") panel.append(...simulationGroups(level));
    return panel;
  }

  function draw() {
    const selector = nav(pages, page, (value) => { page = value; unlinked = null; draw(); }, "Experiment sections");
    const codes = pages.find(([key]) => key === page)[2];
    content.replaceChildren(selector, ...(codes.length ? codes.map(levelSection) : overview()));
  }

  function render() {
    if (!current) {
      root.replaceChildren(section("table", "Experiment", ui.grid(data, metadata), row(button("+ Add treatment", addTreatment))));
      return;
    }
    const options = treatments.map((t, i) => [i, description(t)]);
    chooser = choice("Treatment", options, treatments.indexOf(current), (value) => selectTreatment(treatments[value]));
    const remove = button("Remove", removeTreatment, "if-danger");
    remove.disabled = treatments.length === 1;
    remove.title = "Remove the selected treatment, keeping its shared levels";
    const duplicate = button("+ Add treatment", addTreatment, "if-add");
    duplicate.title = "Start a new treatment using the same levels";
    root.replaceChildren(row(el("label", "if-grow", "Treatment", chooser), duplicate, remove), content);
    draw();
  }

  function update(record, key) {
    if (record === current && (key === "n" || key === "tname")) {
      chooser.selectedOptions[0].text = description(current);
    }
    // DSSAT stores both calendar dates and relative days in the same FileX column.
    const timing = /^([ifh])(date|day)$/.exec(key);
    if (timing && record[key] != null) {
      const other = timing[1] + (timing[2] === "day" ? "date" : "day");
      if (record[other] != null) {
        record[other] = null;
        const input = root.querySelector('[name="' + key + '"]:focus');
        const previous = input?.closest("tr")?.querySelector('[name="' + other + '"]');
        if (previous) previous.value = "";
      }
    }
  }

  function validate() {
    const issue = check(data, metadata);
    if (issue) return { ...issue, show: () => { page = "overview"; selectTreatment(current); } };
    if (!treatments.length) return { message: "Add a treatment." };
    const identifiers = new Set();
    for (const t of treatments) {
      const show = () => { page = "overview"; selectTreatment(t); };
      const problem = check(t, treatmentFields);
      if (problem) return { ...problem, show };
      const id = [t.n, t.r, t.o, t.c].join("/");
      if (identifiers.has(id)) {
        return { record: t, key: "n", message: "Another treatment has this number and the same rotation and crop components.", show };
      }
      identifiers.add(id);
      for (const [code, def] of Object.entries(defs)) {
        const level = get(code, t);
        if (t[code] && !level) {
          return { record: t, key: code, message: "Treatment " + t.n + " refers to a missing " + def.title.toLowerCase() + " level.", show };
        }
        if (!level || !def.prefix) continue;
        const method = get("sm", t)?.management?.[def.rule];
        if (method !== "D" && method !== "R") continue;
        const key = def.prefix + (method === "D" ? "day" : "date");
        const record = level[def.list].find((item) => item[key] == null);
        if (record) {
          const timing = method === "D" ? "days after planting" : "a calendar date";
          return {
            record, key, message: "Treatment " + t.n + " · " + def.title + " needs " + timing + " for each event.",
            show: () => { page = pageFor(code); selectTreatment(t); },
          };
        }
      }
    }
    for (const [code, def] of Object.entries(defs)) {
      for (const level of data[def.key]) {
        const owner = treatments.find((t) => t[code] === level.level);
        function show() {
          current = owner ?? current;
          unlinked = owner ? null : { code, level };
          page = pageFor(code);
          render();
        }
        let problem = check(level, [...(def.fields ?? []), ...(def.extra ?? [])]);
        if (code === "mp" && level.pdate && level.edate && level.edate < level.pdate) {
          problem ??= { record: level, key: "edate", message: "Emergence cannot be before planting." };
        }
        if (def.list) {
          const fields = eventFields(def, level);
          for (const entry of level[def.list]) {
            problem ??= check(entry, fields);
          }
        }
        if (code === "sm") {
          for (const [key, , fields] of simulation) {
            if (level[key]) problem ??= check(level[key], fields);
          }
          const auto = level.planting;
          if (auto?.pfrst && auto?.plast && auto.pfrst > auto.plast) {
            problem ??= { record: auto, key: "plast", message: "The planting window ends before it starts." };
          }
        }
        if (problem) return { ...problem, show, message: def.title + " level " + level.level + " · " + problem.message };
      }
    }
    return null;
  }
  return { render, update, check: validate };
}
