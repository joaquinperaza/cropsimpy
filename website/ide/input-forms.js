// Shared by the native and web IDEs. The caller owns file operations and the draft.
import {
  button, check, choice, controls, date, el, frac, more, nav, note, num,
  parseNumber, pct, row, section, text,
} from "./form-controls.js";
import { cultivarForm } from "./form-cultivar.js";
import { experimentForm } from "./form-experiment.js";

export function renderForm(host, { kind, data, onChange, files = [], path = "" }) {
  const root = el("div", "if-form");
  host.replaceChildren(root);
  const create = { soil: soilForm, weather: weatherForm, experiment: experimentForm, cultivar: cultivarForm }[kind];
  const ui = controls((record, key) => {
    form.update?.(record, key);
    onChange();
  });
  const form = create(root, data, ui, onChange, files, path);
  form.render();
  let issue;
  return {
    focused: ui.focused,
    validate() {
      issue = form.check();
      return issue?.message || "";
    },
    focusError() {
      if (!issue) return;
      issue.show?.();
      ui.focus(issue.record, issue.key, issue.message);
    },
  };
}

const location = [
  num("lat", "Latitude", "°", -90, 90),
  num("long", "Longitude", "°", -180, 180),
];
const profileFields = [
  text("id", "Profile ID", { required: true }),
  text("description", "Description", { wide: true, empty: "" }),
  text("site", "Site"), text("country", "Country"),
  num("depth", "Profile depth", "cm", 0), ...location, text("texture", "Texture code"),
];
const surface = [
  text("source", "Source"), text("family", "Soil family", { wide: true }),
  text("scom", "Moist color"), frac("salb", "Albedo"),
  num("slu1", "Evaporation limit", "mm", 0),
  frac("sldr", "Drainage rate", "per day"), num("slro", "Runoff curve number", "", 0, 100),
  frac("slnf", "Mineralization factor"), frac("slpf", "Fertility factor"),
  text("smhb", "Buffer pH method"), text("smpx", "Phosphorus method"), text("smke", "Potassium method"),
];

const waterUnit = "cm³/cm³";
const depth = { ...num("slb", "Base", "cm", 0), required: true };
const layers = {
  Water: [
    depth, frac("slll", "Lower limit", waterUnit), frac("sdul", "Drained limit", waterUnit),
    frac("ssat", "Saturation", waterUnit), frac("srgf", "Root factor"),
    num("ssks", "Conductivity", "cm/h", 0), num("sbdm", "Bulk density", "g/cm³", 0),
  ],
  Texture: [
    depth, text("slmh", "Horizon"), pct("slcl", "Clay"), pct("slsi", "Silt"),
    pct("slcf", "Coarse"), pct("sloc", "Organic C"), pct("slni", "Total N"),
    num("slhw", "pH in water", "", 0, 14), num("slhb", "Buffer pH", "", 0, 14),
  ],
  Nutrients: [
    depth, num("slpx", "Extractable P", "mg/kg"), num("slpt", "Total P", "mg/kg"),
    num("slpo", "Organic P", "mg/kg"), num("caco3", "CaCO₃", "g/kg"),
    num("slke", "K", "cmol/kg"), num("slmg", "Mg", "cmol/kg"), num("slca", "Ca", "cmol/kg"),
    num("slna", "Na", "cmol/kg"), num("slal", "Al"), num("slfe", "Fe"), num("slmn", "Mn"), num("slsu", "S"),
  ],
  Chemistry: [
    depth, num("scec", "CEC", "cmol/kg"), num("sadc", "Adsorption", "cm³/g"),
    num("slbs", "Base saturation", "cmol/kg"), num("slpa", "P isotherm A", "mmol/kg"),
    num("slpb", "P isotherm B", "mmol/L"), num("slec", "Conductivity", "S"),
  ],
  Retention: [
    depth, num("alfvg", "Alpha", "1/cm"), num("mvg", "m"), num("nvg", "n"),
    frac("wcres", "Residual water", waterUnit),
  ],
};

const tabs = (groups) => Object.keys(groups).map((name) => [name, name]);

function soilForm(root, data, ui, onChange) {
  const profiles = data.profiles ?? [data];
  let selected = 0;
  let tab = "Water";
  let profilePicker;
  const profileLabel = (p) => [p.id, p.description].filter(Boolean).join(" · ");
  const stats = el("p", "if-stats");
  const editor = el("div", "if-editor");
  const add = button("+ Add layer", () => {
    const { layers, depth } = profiles[selected];
    const bottom = layers.at(-1)?.slb ?? 0;
    const thickness = bottom - (layers.at(-2)?.slb ?? 0);
    const next = { ...layers.at(-1), slb: Number(bottom) + (thickness > 0 ? thickness : 15) };
    layers.push(next);
    if (bottom === depth) setDepth(next.slb);
    drawTable();
    ui.focus(next, "slb");
    onChange();
  }, "if-add");
  add.title = "Extend the profile with a copy of its last layer";

  function setDepth(depth) {
    profiles[selected].depth = depth;
    root.querySelector('[name="depth"]').value = depth;
  }

  function update(record) {
    if (profilePicker && record === profiles[selected]) {
      profilePicker.selectedOptions[0].text = profileLabel(record);
    }
    const records = profiles[selected].layers;
    let top = 0, available = 0;
    for (const { slb, slll, sdul } of records) {
      if (![slb, slll, sdul].every(Number.isFinite) || sdul < slll || slb <= top) {
        available = null;
        break;
      }
      available += (slb - top) * (sdul - slll) * 10;
      top = slb;
    }
    stats.textContent = records.length + (records.length === 1 ? " layer" : " layers") +
      (available == null || !records.length ? "" : "  ·  " + available.toFixed(1) + " mm of plant-available water");
  }

  function drawTable() {
    const profile = profiles[selected];
    const records = profile.layers;
    const selector = nav(tabs(layers), tab, (value) => {
      tab = value;
      drawTable();
    }, "Layer properties");
    const table = ui.table(records, layers[tab], {
      name: "Soil layers", lockLast: records.length === 1,
      remove(index) {
        const last = records.at(-1);
        records.splice(index, 1);
        if (index === records.length && last.slb === profile.depth) setDepth(records.at(-1).slb);
        drawTable();
        onChange();
      },
    });
    editor.replaceChildren(row(selector, add), table);
    update();
  }

  function render() {
    const profile = profiles[selected];
    root.replaceChildren();
    if (profiles.length > 1) {
      const options = profiles.map((p, i) => [i, profileLabel(p)]);
      profilePicker = choice("Soil profile", options, selected, (value) => {
        selected = Number(value);
        render();
      });
      root.append(row(el("label", "if-grow", "Soil profile", profilePicker)));
    }
    root.append(
      section("pin", "Profile", ui.grid(profile, profileFields), more("Surface properties and methods", ui.grid(profile, surface))),
      section("layers", "Soil layers", stats, editor,
        note("Enter the depth to the bottom of each layer. New layers copy the last layer’s values.")),
    );
    drawTable();
  }

  function validate() {
    const ids = new Set();
    for (const [i, profile] of profiles.entries()) {
      const show = (group = "Water") => { selected = i; tab = group; render(); };
      const issue = check(profile, [...profileFields, ...surface]);
      if (issue) return { ...issue, show };
      if (ids.has(profile.id)) return { record: profile, key: "id", message: "Profile IDs must be unique.", show };
      ids.add(profile.id);
      if (!profile.layers.length) return { message: "Add a soil layer.", show };
      let previous = 0;
      for (const [index, layer] of profile.layers.entries()) {
        const error = (key, message, group) => ({
          record: layer, key, message: profile.id + " · Layer " + (index + 1) + " · " + message,
          show: () => show(group),
        });
        for (const [group, fields] of Object.entries(layers)) {
          const issue = check(layer, fields);
          if (issue) return error(issue.key, issue.message, group);
        }
        if (layer.slb <= previous) return error("slb", "Base depths must increase from zero.");
        previous = layer.slb;
        if (layer.slll != null && layer.sdul != null && layer.slll > layer.sdul) {
          return error("slll", "Lower limit exceeds the drained upper limit.");
        }
        if (layer.ssat != null && Math.max(layer.slll ?? 0, layer.sdul ?? 0) > layer.ssat) {
          return error("ssat", "Saturation must be at least as high as both water limits.");
        }
        if ((layer.slcl ?? 0) + (layer.slsi ?? 0) > 100.000001) {
          return error("slcl", "Clay and silt together exceed 100%.", "Texture");
        }
      }
    }
    return null;
  }
  return { render, update, check: validate };
}

const station = [
  text("insi", "Station code", { required: true }),
  text("title", "Station name", { wide: true, empty: "" }),
  ...location.map((field) => ({ ...field, required: true })),
  num("elev", "Elevation", "m"),
];
const climate = [
  num("tav", "Annual mean", "°C"), num("amp", "Annual amplitude", "°C"),
  num("refht", "Temperature height", "m", 0), num("wndht", "Wind height", "m", 0),
  num("cco2", "CO₂", "ppm", 0),
];
const dayDate = { ...date("date", "Date"), required: true };
const daily = {
  Daily: [
    dayDate, num("srad", "Solar radiation", "MJ/m²/day", 0),
    num("tmax", "High", "°C"), num("tmin", "Low", "°C"), num("rain", "Rain", "mm", 0),
  ],
  Additional: [
    dayDate, num("dewp", "Dew point", "°C"), num("wind", "Wind", "km/day", 0),
    num("par", "PAR", "mol/m²/day", 0), num("evap", "Evaporation", "mm", 0),
    pct("rhum", "Humidity"), num("vapr", "Vapor pressure", "kPa", 0),
    num("dco2", "CO₂", "ppm", 0), num("ozon7", "Ozone", "ppb", 0),
  ],
};

function checkDay(day, previous) {
  for (const [group, fields] of Object.entries(daily)) {
    const issue = check(day, fields);
    if (issue) return { ...issue, group };
  }
  if (day.date <= previous) return { key: "date", message: "Dates must increase without duplicates." };
  if (!Object.keys(day).some((key) => key !== "date" && day[key] != null)) {
    return { key: "srad", message: "Enter at least one weather measurement." };
  }
  if (day.tmin != null && day.tmax != null && day.tmin > day.tmax) {
    return { key: "tmin", message: "The daily low exceeds the high." };
  }
  return null;
}

function weatherForm(root, data, ui, onChange) {
  const days = data.days;
  const pageSize = 25;
  const stats = el("p", "if-stats");
  const editor = el("div", "if-editor");
  let tab = "Daily", page = 0;

  function update(record, key) {
    if (key === "date" && record === days[page * pageSize]) {
      const selector = editor.querySelector("select");
      if (selector) selector.selectedOptions[0].text = record.date || "Missing date";
    }
    let rain = 0, count = 0;
    for (const day of days) {
      if (!Number.isFinite(day.rain)) continue;
      rain += day.rain;
      count++;
    }
    const total = count ? "  ·  " + rain.toFixed(1) + " mm recorded rain" : "";
    const range = days.length > 1 && days[0].date && days.at(-1).date
      ? "  ·  " + days[0].date + " to " + days.at(-1).date : "";
    stats.textContent = days.length + (days.length === 1 ? " day" : " days") + range + total;
  }

  function jump(index, key = "date", group = tab) {
    tab = group;
    page = Math.floor(index / pageSize);
    drawTable();
    ui.focus(days[index], key);
  }

  function addDay() {
    const last = days.at(-1)?.date;
    const next = last ? new Date(last + "T00:00:00Z") : new Date();
    if (last) next.setUTCDate(next.getUTCDate() + 1);
    days.push({ date: next.toISOString().slice(0, 10) });
    jump(days.length - 1, "date", "Daily");
    onChange();
  }

  function drawTable() {
    const last = Math.max(0, Math.ceil(days.length / pageSize) - 1);
    page = Math.max(0, Math.min(page, last));
    const offset = page * pageSize;
    const props = nav(tabs(daily), tab, (value) => { tab = value; drawTable(); }, "Weather variables");
    const controls = row(props, button("+ Add day", addDay, "if-add"));
    if (last) {
      const previous = button("Previous", () => { page--; drawTable(); });
      previous.disabled = page === 0;
      const next = button("Next", () => { page++; drawTable(); });
      next.disabled = page === last;
      const dates = Array.from({ length: last + 1 }, (_, i) => [i, days[i * pageSize].date]);
      const pages = choice("First day of page", dates, page, (value) => { page = Number(value); drawTable(); });
      controls.append(row(previous, pages, next));
    }
    const table = ui.table(days.slice(offset, offset + pageSize), daily[tab], {
      name: "Daily weather", offset, lockLast: days.length === 1,
      remove(index) {
        days.splice(index, 1);
        drawTable();
        onChange();
      },
    });
    editor.replaceChildren(controls, table);
    update();
  }

  // Simple, explicit paste format for adding daily spreadsheet rows. Do not replace
  // existing records or mutate the draft if any pasted cell fails validation.
  function pasteDays() {
    const input = el("textarea");
    input.rows = 4;
    input.placeholder = "2026-01-01,18.5,29,16,0";
    input.setAttribute("aria-label", "Paste daily weather");
    const error = el("span", "if-error");
    error.setAttribute("role", "alert");
    const add = button("Add rows", () => {
      if (days.some((day) => !day.date)) {
        error.textContent = "Fill the missing dates in the table before adding rows.";
        return;
      }
      const rows = input.value.trim().split(/\r?\n/);
      const existing = new Set(days.map((day) => day.date));
      const additions = [];
      for (const [i, line] of rows.entries()) {
        const values = line.split(line.includes("\t") ? "\t" : ",");
        const date = values[0].trim();
        const parsed = new Date(date + "T00:00:00Z");
        if (values.length !== 5 || !Number.isFinite(parsed.valueOf()) || parsed.toISOString().slice(0, 10) !== date) {
          error.textContent = "Row " + (i + 1) + " needs an ISO date and four values.";
          return;
        }
        if (existing.has(date)) {
          error.textContent = date + " already exists. Edit that row in the table.";
          return;
        }
        const day = { date };
        daily.Daily.slice(1).forEach(({ key }, column) => { day[key] = parseNumber(values[column + 1]); });
        const issue = checkDay(day);
        if (issue) { error.textContent = date + " · " + issue.message; return; }
        existing.add(date);
        additions.push(day);
      }
      for (const day of additions) days.push(day);
      days.sort((a, b) => a.date.localeCompare(b.date));
      input.value = "";
      error.textContent = "";
      details.open = false;
      jump(days.indexOf(additions[0]), "date", "Daily");
      onChange();
    }, "if-add");
    const details = more("Paste daily records",
      note("Paste one row per day without headers. Use tabs or commas between date (YYYY-MM-DD), solar radiation (MJ/m²/day), high (°C), low (°C) and rain (mm)."),
      input, row(add, error));
    return details;
  }

  function render() {
    root.replaceChildren(
      section("pin", "Station", ui.grid(data, station), more("Climate and sensor heights", ui.grid(data, climate))),
      section("calendar", "Daily observations", stats, pasteDays(), editor),
    );
    drawTable();
  }

  function validate() {
    const issue = check(data, [...station, ...climate]);
    if (issue) return issue;
    if (!days.length) return { message: "Add a day of weather." };
    for (const [i, day] of days.entries()) {
      const error = checkDay(day, days[i - 1]?.date);
      if (error) return {
        record: day, key: error.key, message: (day.date || "Day " + (i + 1)) + " · " + error.message,
        show: () => jump(i, error.key, error.group ?? "Daily"),
      };
    }
    return null;
  }
  return { render, update, check: validate };
}
