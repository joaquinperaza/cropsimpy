// Edit a single catalog row at a time. Keep comparisons read-only and tied to
// row positions, since some published catalogs reuse an ID for two cultivars.
import { button, check, choice, el, num, row, section, text } from "./form-controls.js";
import { coefficientInfo, genotypeModel } from "./cultivar-coefficients.js";

const label = record => [record.id, record.name].filter(Boolean).join(" · ");
const special = new Set(["999991", "999992", "DFAULT"]);

function newId(records) {
  const used = new Set(records.map(r => r.id.toUpperCase()));
  for (let i = 1; ; i++) {
    const id = "CP" + i.toString(36).toUpperCase().padStart(4, "0");
    if (!used.has(id)) return id;
  }
}

export function cultivarForm(root, data, ui, onChange, files, path) {
  const { extension, codes, named, records } = data;
  const cultivar = extension === "CUL";
  const type = cultivar ? "Cultivar" : "Ecotype";
  const optional = !cultivar && codes[0] === "MG" && codes[1] === "TM";
  // The model that reads the table, as the runtime found it in the name or the title of the
  // file, and its cells that may be left blank because the model has a default for them.
  const model = data.model || genotypeModel(path, codes, extension);
  const blank = new Set(data.optional ?? []);
  const fields = [text("id", type + " ID", { required: true, empty: "" })];
  if (named) fields.push(text("name", "Name", { empty: "" }));
  if (cultivar) fields.push(text("eco", "Ecotype ID", { empty: "" }), text("expno", "Experiment no.", { empty: "" }));
  const coefficients = codes.map(code => {
    const { description, unit } = coefficientInfo(code, codes, extension, model);
    return { ...num(code, code, unit), description, required: !optional && !blank.has(code) };
  });
  let selected = Math.max(0, records.findIndex(r => !special.has(r.id)));
  let compare = null;
  let picker, heading;
  const cells = new Map();

  function select(index) {
    if (index === compare) compare = selected;
    selected = index;
    render();
  }

  function duplicate() {
    const copy = structuredClone(records[selected]);
    copy.id = newId(records);
    copy.copyOf = selected;
    records.push(copy);
    compare = selected;
    select(records.length - 1);
    onChange();
    root.querySelector('[name="id"]').select();
  }

  function update(record, key) {
    if (record === records[selected]) {
      picker.selectedOptions[0].text = label(record);
      heading.textContent = record.id || "Value";
      return;
    }
    if (compare === null) return;
    const cell = cells.get(key);
    const a = record[key], b = records[compare].coefficients[key];
    const differs = a !== b;
    cell.parentElement.classList.toggle("if-different", differs);
    if (!Number.isFinite(a) || !Number.isFinite(b)) {
      cell.textContent = "—";
      return;
    }
    const delta = Number((a - b).toPrecision(8));
    cell.textContent = (delta > 0 ? "+" : "") + delta;
  }

  function table(record) {
    cells.clear();
    heading = el("th", "", record.id);
    const head = el("tr", "", el("th", "", "Coefficient"), heading);
    const other = records[compare];
    if (other) {
      const diff = el("th", "", "Δ");
      diff.title = "Edited value minus comparison value";
      head.append(el("th", "", other.id), diff);
    }
    const body = el("tbody");
    for (const field of coefficients) {
      const { key, description, unit } = field;
      const info = el("th", "", el("strong", "", key), el("small", "", unit), el("span", "", description));
      info.scope = "row";
      const tr = el("tr", "", info, el("td", "", ui.control(record.coefficients, field)));
      if (other) {
        const difference = el("td", "if-delta");
        cells.set(key, difference);
        tr.append(el("td", "", other.coefficients[key] ?? "—"), difference);
        update(record.coefficients, key);
      }
      body.append(tr);
    }
    const grid = el("table", "if-genes", el("thead", "", head), body);
    grid.setAttribute("aria-label", "Genetic coefficients");
    return el("div", "if-scroll", grid);
  }

  function catalogFilter(reference) {
    const search = el("input");
    search.type = "search";
    search.placeholder = "Filter by ID or name";
    search.setAttribute("aria-label", "Filter " + type.toLowerCase() + " lists");
    search.addEventListener("input", () => {
      const query = search.value.trim().toLowerCase();
      for (const list of [picker, reference]) {
        const current = list.value;
        const options = records.map((r, i) => [String(i), label(r)])
          .filter(([i, title]) => (list === picker || i !== String(selected)) &&
            (i === current || title.toLowerCase().includes(query)));
        list.replaceChildren();
        if (list === reference) list.add(new Option("No comparison", ""));
        for (const [i, title] of options) list.add(new Option(title, i));
        list.value = current;
      }
    });
    return el("label", "if-filter", "Filter", search);
  }

  function render() {
    const record = records[selected];
    const options = records.map((r, i) => [i, label(r)]);
    picker = choice(type, options, selected, value => select(Number(value)));
    const reference = choice("Compare with", [["", "No comparison"], ...options.filter(([i]) => i !== selected)],
      compare, value => {
        compare = value === "" ? null : Number(value);
        render();
      });
    reference.disabled = records.length < 2;
    const toolbar = row(el("label", "if-grow", type, picker),
      el("label", "if-grow", "Compare with", reference), button("Duplicate", duplicate, "if-add"));
    if (records.length > 20) toolbar.prepend(catalogFilter(reference));
    const identity = ui.grid(record, fields);
    identity.classList.add("if-identity");
    root.replaceChildren(toolbar, identity, section("sliders", "Genetic coefficients", table(record)));
  }

  function validate() {
    for (const [i, record] of records.entries()) {
      const issue = check(record, fields) || check(record.coefficients, coefficients);
      if (issue) return { ...issue, show: () => select(i) };
      if (!/^[A-Za-z0-9_-]{1,6}$/.test(record.id) || (optional && record.id.length !== 6)) {
        return { record, key: "id", show: () => select(i),
          message: type + " ID needs " + (optional ? "6" : "1–6") + " letters, numbers, hyphens or underscores." };
      }
    }
  }
  return { render, update, check: validate };
}
