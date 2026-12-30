// Import weather from a CSV file or pasted rows: the user says what each column is and its
// unit or date format, and sees the DSSAT values before they reach the draft.
import { button, choice, el, more, nav, note, row } from "./form-controls.js";
import {
  convert, dateFormats, decode, guessColumns, guessDate, mergeDays, readTable, roles, separators,
  unitsOf, variables,
} from "./weather-csv.js";

const CUSTOM = "custom";

/**
 * `getDays` gives the current days of the draft, `sample` tells whether they are only those of a
 * new file, and `apply(days, first, replaced)` takes the result.
 */
export function weatherImport({ getDays, sample, apply }) {
  const file = el("input");
  file.type = "file";
  file.accept = ".csv,.tsv,.txt,.dat,.prn,text/csv,text/plain";
  file.hidden = true;
  file.setAttribute("aria-label", "Weather file");
  const pasted = el("textarea");
  pasted.rows = 4;
  pasted.placeholder = "Date;Tmax (°F);Tmin (°F);Rain (in)\n01/02/2026;84;61;0,4";
  pasted.setAttribute("aria-label", "Paste weather rows");
  const error = el("p", "if-note if-error");
  error.setAttribute("role", "alert");
  const setup = el("div", "if-import");
  let text = "", source = "", table, columns, mode, custom, repeats, loads = 0;

  function read(options) {
    table = readTable(text, options);
    columns = guessColumns(table);
    custom = new Set();
    repeats = "";
  }

  function start(content, name) {
    error.textContent = "";
    try {
      text = content;
      source = name;
      read();
      mode = sample() ? "replace" : "merge";
      draw();
    } catch (problem) {
      setup.replaceChildren();
      error.textContent = problem.message;
    }
  }

  file.addEventListener("change", async () => {
    const [picked] = file.files;
    file.value = ""; // The same file can be picked again after it is corrected.
    if (!picked) return;
    const load = ++loads;
    try {
      const content = decode(new Uint8Array(await picked.arrayBuffer()));
      if (load === loads) start(content, picked.name);
    } catch (problem) {
      setup.replaceChildren();
      error.textContent = problem.message;
    }
  });

  function reread(change) {
    const { separator, header, first, decimal } = table;
    const kept = columns;
    const width = table.columns.length;
    read({ separator, header, first, decimal, ...change });
    // Another first row or decimal sign does not change what the user said of the columns.
    if (!("separator" in change) && !("header" in change) && table.columns.length === width) columns = kept;
    draw();
  }

  function settings() {
    const { rows, separator, header, first, decimal } = table;
    const last = Math.min(rows.length, Math.max(40, first + 5));
    const lines = rows.slice(0, last).map((cells, i) => [i, "Row " + (i + 1) + " · " + cells.join(" ").trim().slice(0, 40)]);
    const labeled = (label, options, value, select) => el("label", "", label, choice(label, options, value, select));
    return el("div", "if-grid if-import-options",
      labeled("Separator", separators, separator, (value) => reread({ separator: value, header: undefined, first: undefined, decimal: undefined })),
      labeled("Decimal sign", [...(decimal ? [] : [["", "Choose…"]]), [".", "Point 12.5"], [",", "Comma 12,5"]], decimal, (value) => reread({ decimal: value })),
      labeled("Column names", [[-1, "No names"], ...lines], header, (value) => reread({ header: Number(value), first: undefined })),
      labeled("First record", lines, first, (value) => reread({ first: Number(value) })));
  }

  function setField(i, field) {
    const { rows, first, decimal } = table;
    custom.delete(i);
    let unit = "";
    if (field === "date") {
      unit = guessDate(rows.slice(first).map((cells) => cells[i] ?? "")).format || dateFormats[0];
    } else if (unitsOf(field).length) {
      const same = unitsOf(field).includes(columns[i].unit);
      unit = same ? columns[i].unit : unitsOf(field)[0];
    }
    columns[i] = { field, unit };
    draw([i, "field"]);
  }

  function unitControl(i) {
    const column = columns[i];
    const name = table.columns[i].name;
    if (column.field !== "date") {
      const units = unitsOf(column.field);
      if (!units.length) return el("span", "if-note", "");
      return choice("Unit of " + name, units.map((id) => [id, id]), column.unit, (value) => {
        columns[i] = { field: column.field, unit: value };
        draw([i, "unit"]);
      });
    }
    const options = [...dateFormats.map((format) => [format, format]), [CUSTOM, "Other format…"]];
    const picker = choice("Date format of " + name, options, custom.has(i) ? CUSTOM : column.unit, (value) => {
      if (value === CUSTOM) custom.add(i);
      else { custom.delete(i); column.unit = value; }
      draw([i, value === CUSTOM ? "custom" : "unit"]);
    });
    if (!custom.has(i)) return picker;
    const input = el("input");
    input.value = column.unit;
    input.spellcheck = false;
    input.dataset.control = i + "custom";
    input.setAttribute("aria-label", "Custom date format of " + name);
    input.title = "Use YYYY or YY, MM or MMM, DD, and DDD for the day of year";
    input.addEventListener("input", () => { column.unit = input.value; drawResult(); });
    return el("div", "if-import-format", picker, input);
  }

  function mapping() {
    const head = el("tr", "", ...["Column", "First values", "DSSAT variable", "Unit or date format"]
      .map((title) => el("th", "", title)));
    const groups = [["Date", ["date", "year", "month", "day", "doy", "time"]], ["Weather", [...Object.keys(variables), "tair"]]];
    const body = el("tbody");
    table.columns.forEach(({ name, samples }, i) => {
      const { field } = columns[i];
      const picker = el("select");
      picker.setAttribute("aria-label", "Variable of " + name);
      picker.dataset.control = i + "field";
      picker.add(new Option("Do not import", ""));
      for (const [title, keys] of groups) {
        const group = el("optgroup");
        group.label = title;
        for (const key of keys) {
          group.append(new Option(roles[key] ?? key.toUpperCase() + " · " + variables[key].label, key));
        }
        picker.append(group);
      }
      picker.value = field;
      picker.addEventListener("change", () => setField(i, picker.value));
      const unit = unitControl(i);
      const select = unit.matches("select") ? unit : unit.querySelector("select");
      if (select) select.dataset.control = i + "unit";
      body.append(el("tr", field ? "" : "if-unused", el("td", "", name),
        el("td", "if-samples", samples.join("  ·  ")), el("td", "", picker), el("td", "", unit)));
    });
    const view = el("table", "if-table if-mapping", el("thead", "", head), body);
    view.setAttribute("aria-label", "Columns of the file");
    return el("div", "if-scroll", view);
  }

  const result = el("div", "if-import-result");

  function preview(days, fields) {
    const head = el("tr", "", el("th", "", "Date"));
    for (const field of fields) {
      head.append(el("th", "", field.toUpperCase(), el("small", "", daily(field))));
    }
    const body = el("tbody");
    for (const day of days.slice(0, 5)) {
      const cells = fields.map((field) => el("td", "", day[field] == null ? "—" : String(day[field])));
      body.append(el("tr", "", el("td", "", day.date), ...cells));
    }
    const view = el("table", "if-table if-preview", el("thead", "", head), body);
    view.setAttribute("aria-label", "First days in DSSAT units");
    return el("div", "if-scroll", view);
  }

  function drawResult() {
    const { days, fields, warnings, error: problem, repeated } = convert(table, columns, { repeats });
    const messages = el("ul", "if-warnings", ...warnings.map((warning) => el("li", "", warning)));
    const date = columns.findIndex(({ field }) => field === "date");
    if (date >= 0) {
      const guess = guessDate(table.rows.slice(table.first).map((cells) => cells[date] ?? ""));
      if (guess.ambiguous && [guess.format, guess.other].includes(columns[date].unit)) {
        messages.prepend(el("li", "", "The dates can be read as " + guess.format + " or " + guess.other + ". Check the format."));
      }
    }
    const cancel = button("Cancel", close);
    const copies = repeated ? nav([["first", "Keep the first row"], ["combine", "Combine as readings"]], repeats, (value) => {
      repeats = value;
      drawResult();
    }, "What to do with the rows of the same date") : null;
    if (problem) {
      const alert = el("p", "if-note if-error", problem);
      alert.setAttribute("role", "alert");
      result.replaceChildren(alert, messages, row(copies, cancel));
      return;
    }
    const existing = getDays();
    const count = days.length + (days.length === 1 ? " day" : " days");
    const modes = nav([["merge", "Add and update days"], ["replace", "Replace all days"]], mode, (value) => {
      mode = value;
      drawResult();
    }, "What to do with the days in the form");
    const dates = new Set(existing.map((day) => day.date));
    const updated = days.filter((day) => dates.has(day.date)).length;
    const effect = mode === "replace" ? "The " + existing.length + " in the form will be removed."
      : (days.length - updated) + " new, " + updated + " updated. Values that the file does not have stay.";
    const blocked = el("span", "if-error");
    blocked.setAttribute("role", "alert");
    const add = button("Import " + count, () => {
      if (mode === "merge" && getDays().some((day) => !day.date)) {
        blocked.textContent = "Fill the missing dates in the table before adding days.";
        return;
      }
      const next = mode === "replace" ? days : mergeDays(getDays(), days);
      close();
      apply(next, days[0].date, mode === "replace");
    }, "if-add");
    result.replaceChildren(
      el("p", "if-note", count + ", " + days[0].date + " to " + days.at(-1).date + ", in DSSAT units:"),
      preview(days, fields), messages, ...(copies ? [row(copies)] : []), row(modes, el("span", "if-note", effect)), row(add, cancel, blocked));
  }

  function draw(focus) {
    setup.replaceChildren(el("p", "if-stats", source + "  ·  " + table.rows.length + " rows"),
      settings(), mapping(), result);
    drawResult();
    if (focus) setup.querySelector('[data-control="' + focus.join("") + '"]')?.focus();
  }

  function close() {
    loads++;
    text = "";
    table = columns = undefined;
    pasted.value = "";
    error.textContent = "";
    setup.replaceChildren();
    details.open = false;
  }

  const details = more("Import CSV or pasted rows",
    note("Use any table with a date and at least one variable, daily or with several readings a day. "
      + "Set what each column is and its unit: values are converted to DSSAT units."),
    row(button("Choose file…", () => file.click(), "if-add"), file), pasted,
    row(button("Read pasted rows", () => start(pasted.value, "Pasted rows"))), error, setup);
  return details;
}

const daily = (field) => {
  const [unit] = unitsOf(field);
  return ["MJ/m²", "mol/m²"].includes(unit) ? unit + "/day" : unit;
};
