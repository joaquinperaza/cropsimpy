// DOM controls shared by all input forms. The draft is the only source of truth.
// In particular, editing one section must leave unexposed columns and other levels intact.
import { icon } from "./icons.js";

export function el(tag, className, ...children) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  element.append(...children.filter((child) => child != null));
  return element;
}

export const row = (...children) => el("div", "if-row", ...children);
export const note = (text) => el("p", "if-note", text);
export const more = (title, ...children) =>
  el("details", "if-more", el("summary", "", title), ...children);

export function section(symbol, title, ...children) {
  return el("section", "if-section", el("h3", "", icon(symbol), title), ...children);
}

export function button(title, action, className = "") {
  const button = el("button", "if-button " + className, title);
  button.type = "button";
  button.addEventListener("click", action);
  return button;
}

export function nav(choices, current, select, name) {
  const bar = el("div", "if-nav");
  bar.setAttribute("role", "group");
  bar.setAttribute("aria-label", name);
  for (const [value, label] of choices) {
    const item = button(label, () => select(value));
    item.setAttribute("aria-pressed", String(current === value));
    bar.append(item);
  }
  return bar;
}

export function choice(label, options, current, select) {
  const control = el("select");
  control.setAttribute("aria-label", label);
  for (const [value, caption] of options) control.add(new Option(caption, value));
  control.value = current ?? "";
  control.addEventListener("change", () => select(control.value));
  return control;
}

export const text = (key, label, extra) => ({ key, label, ...extra });
export const num = (key, label, unit, min, max) => ({ key, label, unit, min, max, number: true });
export const date = (key, label) => ({ key, label, type: "date" });
export const pct = (key, label) => num(key, label, "%", 0, 100);
export const frac = (key, label, unit) => num(key, label, unit, 0, 1);

export function parseNumber(value) {
  const input = value.trim().replace(",", ".");
  if (!input) return null;
  // Keep partially typed input in the draft so it can be corrected after switching views.
  return /^[+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?$/i.test(input) ? Number(input) : value;
}

function errorMessage(value, field) {
  const { label, min, max, number, integer, required } = field;
  if (value == null || String(value).trim() === "") return required ? label + " is required." : "";
  if (number && !Number.isFinite(value)) return "Enter a number for " + label + ".";
  if (integer && !Number.isInteger(value)) return label + " must be a whole number.";
  if (value < min || value > max) {
    const range = max == null ? "at least " + min : "between " + min + " and " + max;
    return label + " must be " + range + ".";
  }
  return "";
}

export function check(record, fields) {
  for (const field of fields) {
    const message = errorMessage(record[field.key], field);
    if (message) return { record, key: field.key, message };
  }
  return null;
}

let listId = 0;
export function controls(onChange) {
  const inputs = new WeakMap();
  let lastField;

  function control(record, field, suffix = "") {
    const { key, label, options, unit, suggestions, type, number } = field;
    const caption = label + (unit ? " (" + unit + ")" : "") + suffix;
    const value = record[key] ?? "";
    const wrapper = el("span", "if-control");
    const input = el(options ? "select" : "input");
    if (options) {
      if (!field.required) input.add(new Option("—", ""));
      for (const [code, title] of options) input.add(new Option(title, code));
      if (value && !options.some(([code]) => String(code) === String(value))) {
        input.add(new Option(value, value)); // Imported DSSAT codes outside the suggested set.
      }
    } else {
      input.type = type ?? "text";
      if (number) input.inputMode = "decimal";
      input.spellcheck = false;
      input.autocomplete = "off";
      if (suggestions?.length) {
        const list = el("datalist");
        list.id = "if-suggest-" + ++listId;
        for (const [code, title] of suggestions) list.append(new Option(title, code));
        input.setAttribute("list", list.id);
        wrapper.append(list);
      }
    }
    input.value = value;
    input.name = key;
    input.addEventListener("focus", () => {
      lastField = { input, record, key };
    });
    input.required = Boolean(field.required);
    input.setAttribute("aria-label", caption);
    const help = key.toUpperCase() + " · " + caption;
    const mark = () => {
      const error = errorMessage(record[key], field);
      input.setCustomValidity(error);
      input.title = error || help;
    };
    mark();
    if (!inputs.has(record)) inputs.set(record, new Map());
    inputs.get(record).set(key, input);
    input.addEventListener(options ? "change" : "input", () => {
      record[key] = number ? parseNumber(input.value) : input.value || (field.empty ?? null);
      mark();
      onChange(record, key);
    });
    wrapper.append(input);
    return wrapper;
  }

  function grid(record, fields) {
    const grid = el("div", "if-grid");
    for (const field of fields) {
      const label = el("span", "if-label", field.label);
      if (field.unit) label.append(el("small", "", field.unit));
      grid.append(el("label", field.wide ? "if-wide" : "", label, control(record, field)));
    }
    return grid;
  }

  function table(records, fields, { offset = 0, name, remove, lockLast = false }) {
    const head = el("tr");
    for (const field of fields) {
      const cell = el("th", "", field.label, field.unit && el("small", "", field.unit));
      cell.scope = "col";
      cell.title = field.key.toUpperCase();
      head.append(cell);
    }
    head.append(el("th", "if-action"));
    const body = el("tbody");
    const table = el("table", "if-table", el("thead", "", head), body);
    table.setAttribute("aria-label", name);
    records.forEach((record, index) => {
      const position = index + offset;
      const tr = el("tr");
      for (const field of fields) {
        const cell = el("td", field.number ? "if-num" : "", control(record, field, " · row " + (position + 1)));
        if (field.width) cell.style.minWidth = field.width;
        tr.append(cell);
      }
      const del = button("×", () => remove(position), "if-delete");
      del.title = "Remove " + name.toLowerCase() + " row " + (position + 1);
      del.setAttribute("aria-label", del.title);
      del.disabled = lockLast;
      tr.append(el("td", "if-action", del));
      body.append(tr);
    });
    return el("div", "if-scroll", table);
  }

  function focus(record, key, error) {
    const input = inputs.get(record)?.get(key);
    if (!input?.isConnected) return;
    for (let parent = input.parentElement; parent; parent = parent.parentElement) {
      if (parent.tagName === "DETAILS") parent.open = true;
    }
    input.focus({ preventScroll: true });
    input.scrollIntoView({ block: "nearest", inline: "nearest" });
    if (error) {
      input.setCustomValidity(error);
      input.reportValidity();
      // Cross-field errors are recomputed on Save, including when other inputs change.
      input.setCustomValidity("");
    }
  }
  return { control, grid, table, focus,
    focused: () => lastField?.input.isConnected ? lastField : undefined,
  };
}
