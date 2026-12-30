// Turn any table of weather observations into DSSAT daily records. No DOM here: the form
// (form-weather-import.js) shows the guesses of this module and lets the user correct them.
import { parseCsv } from "./linked-files.js";

const DAY = 86400000;
const plain = (text) => text.normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase()
  .replace(/[_\s]+/g, " ").trim();

/* ---------- Units ---------- */

// value * factor + offset gives the DSSAT unit, the first of each list. `rate` marks what is
// averaged when a file has several readings a day; amounts of radiation and water are added up.
const unit = (id, factor, match, extra) => ({ id, factor, offset: 0, match, ...extra });
const rate = { rate: true };
const celsius = [
  unit("°C", 1, /°\s*c|\b(deg )?c\b|celsius/, rate),
  unit("°F", 5 / 9, /°\s*f|\b(deg )?f\b|fahrenheit/, { offset: -160 / 9, ...rate }),
  unit("K", 1, /\bk\b|kelvin/, { offset: -273.15, ...rate }),
  unit("0.1 °C", 0.1, /0[.,]1\s*(°|deg|c\b)|tenths/, { tenths: true, ...rate }),
];
const water = [
  unit("mm", 1, /\bmm\b|\b(kg|l)\s*\/?\s*m/),
  unit("cm", 10, /\bcm\b/),
  unit("in", 25.4, /\b(in|inch|inches|pulgadas?)\b/),
  unit("m", 1000, /\bm\b/, { weak: true }),
  unit("0.1 mm", 0.1, /0[.,]1\s*mm|tenths/, { tenths: true }),
];

/** The variables of a DSSAT weather file. `range` is what a daily value can be. */
export const variables = {
  srad: {
    label: "Solar radiation", range: [0, 50], units: [
      unit("MJ/m²", 1, /\bmj/), unit("W/m²", 0.0864, /\bw\s*\/?\s*m|watt(?!-?\s*h)/, rate),
      unit("kW/m²", 86.4, /\bkw\s*\/?\s*m/, rate),
      unit("kWh/m²", 3.6, /kwh|kw-hr/), unit("Wh/m²", 0.0036, /\bwh/), unit("kJ/m²", 0.001, /\bkj/),
      unit("J/m²", 1e-6, /\bj\s*\/?\s*m/), unit("J/cm²", 0.01, /\bj\s*\/?\s*cm/),
      unit("cal/cm² (langley)", 0.04184, /\bcal|\bly\b|langley/),
    ],
  },
  tmax: { label: "High temperature", range: [-90, 65], units: celsius, combine: "max" },
  tmin: { label: "Low temperature", range: [-90, 65], units: celsius, combine: "min" },
  rain: { label: "Rain", range: [0, 2000], units: water },
  dewp: { label: "Dew point", range: [-90, 50], units: celsius },
  wind: {
    label: "Wind", range: [0, 10000], units: [
      unit("km/day", 1, /km\s*\/?\s*d/, rate), unit("m/s", 86.4, /\bm\s*\/?\s*s(\b|-)/, rate),
      unit("km/h", 24, /km\s*\/?\s*h|kph/, rate), unit("mph", 38.624256, /mph|mi\s*\/\s*h/, rate),
      unit("knots", 44.448, /knots?|\bkts?\b|nudos/, rate),
    ],
  },
  par: {
    label: "PAR", range: [0, 100], units: [
      unit("mol/m²", 1, /\bmol/), unit("µmol/m²/s", 0.0864, /(μ|µ|\bu)mol|micromol/, rate),
    ],
  },
  evap: { label: "Pan evaporation", range: [0, 200], units: water },
  rhum: {
    label: "Relative humidity", range: [0, 100],
    units: [unit("%", 1, /%/, rate), unit("fraction (0–1)", 100, /fraction|0-1/, rate)],
  },
  vapr: {
    label: "Vapor pressure", range: [0, 12], decimals: 3, units: [
      unit("kPa", 1, /kpa/, rate), unit("hPa or mbar", 0.1, /hpa|mbar|\bmb\b/, rate),
      unit("mmHg", 0.133322, /mmhg|torr/, rate), unit("Pa", 0.001, /\bpa\b/, rate),
    ],
  },
  dco2: { label: "CO₂", range: [0, 5000], units: [unit("ppm", 1, /ppm/, rate)] },
  ozon7: {
    label: "Ozone", range: [0, 1000],
    units: [unit("ppb", 1, /ppb/, rate), unit("ppm", 1000, /ppm/, rate)],
  },
};

/** What a column can be besides a variable of the file. */
export const roles = {
  date: "Date", year: "Year", month: "Month", day: "Day of month", doy: "Day of year",
  time: "Time of day", tair: "Air temperature (several a day)",
};
const airTemperature = { ...variables.tmax, label: roles.tair };
const definition = (field) => field === "tair" ? airTemperature : variables[field];
export const unitsOf = (field) => definition(field)?.units.map(({ id }) => id) ?? [];

/* ---------- Dates ---------- */

export const EXCEL = "Excel serial number";
export const dateFormats = [
  "YYYY-MM-DD", "DD/MM/YYYY", "MM/DD/YYYY", "DD/MM/YY", "MM/DD/YY", "YYYYMMDD", "DD-MMM-YYYY",
  "DD-MMM-YY", "MMM DD, YYYY", "YYYY-DDD", "YYYYDDD", "YYDDD", EXCEL,
];
// The first three letters of the months in English, Spanish and Portuguese.
const months = [
  "jan ene", "feb fev", "mar", "apr abr", "may mai", "jun", "jul", "aug ago", "sep set", "oct out",
  "nov", "dec dic dez",
];

// DSSAT reads a two-digit year up to 35 as 20YY (CENTURY_CROSSOVER in core/dates.py).
const century = (year) => year + (year <= 35 ? 2000 : 1900);

function calendar(year, month, day) {
  const time = Date.UTC(year, month - 1, day);
  const date = new Date(time);
  return year >= 1000 && date.getUTCFullYear() === year && date.getUTCMonth() === month - 1
    && date.getUTCDate() === day ? time : null;
}

function ordinal(year, doy) {
  const time = Date.UTC(year, 0, doy);
  return year >= 1000 && doy >= 1 && new Date(time).getUTCFullYear() === year ? time : null;
}

/**
 * A function that reads a date in `format` as UTC milliseconds, or null. A format has the parts
 * YYYY YY MMM MM M DDD DD D; any of / - . or a space separates them, and the time of day that
 * follows is not read. Returns null if the format does not make a date.
 */
export function dateReader(format) {
  if (format === EXCEL) {
    return (text) => {
      const serial = /^\d{5}([.,]\d+)?$/.test(text) ? parseInt(text, 10) : 0;
      return serial ? Date.UTC(1899, 11, 30) + serial * DAY : null;
    };
  }
  const parts = [];
  const written = format.toUpperCase().replace(/[T\s,]*HH?\b.*$/, "").trim(); // Without the time.
  const tokens = written.match(/YYYY|YY|MMM|MM|M|DDD|DD|D|[^YMD]+|./g) ?? [];
  const adjacent = !/[^YMD]/.test(written);
  const pattern = tokens.map((token) => {
    if (/^[YMD]+$/.test(token)) {
      if (token === "Y") return "(?!)";
      parts.push(token);
      if (token === "MMM") return "(\\p{L}{3,})\\.?";
      if (token[0] === "Y") return "(\\d{" + token.length + "})";
      if (token === "DDD") return adjacent ? "(\\d{3})" : "(\\d{1,3})";
      return adjacent && token.length === 2 ? "(\\d{2})" : "(\\d{1,2})";
    }
    return /^[-/.,\s]+$/.test(token) ? "[-/.,\\s]+" : token.replace(/[\\^$.*+?()[\]{}|/]/g, "\\$&");
  }).join("");
  const kinds = parts.map((part) => part === "DDD" ? "doy" : part[0]).sort().join("");
  if (kinds !== "DMY" && kinds !== "Ydoy") return null;
  const regex = new RegExp("^" + pattern + "(?=$|[T\\s,])", "iu");
  return (text) => {
    const match = regex.exec(text);
    if (!match) return null;
    let year, month, day, doy;
    parts.forEach((part, i) => {
      const value = match[i + 1];
      if (part === "YYYY") year = Number(value);
      else if (part === "YY") year = century(Number(value));
      else if (part === "MMM") {
        month = months.findIndex((names) => names.split(" ").includes(plain(value).slice(0, 3))) + 1;
      } else if (part[0] === "M") month = Number(value);
      else if (part === "DDD") doy = Number(value);
      else day = Number(value);
    });
    return doy === undefined ? calendar(year, month, day) : ordinal(year, doy);
  };
}

/**
 * Minutes since midnight in the text of a date and time, or null if it has no time. With `alone`
 * the text is only the time, which can also be an hour (0 to 24) or HHMM.
 */
export function readClock(text, alone = false) {
  const match = (alone ? /^()(\d{1,2})[:h](\d{2})(?::(\d{2}))?/i : /(T|\s|,)(\d{1,2}):(\d{2})(?::(\d{2}))?/i).exec(text);
  let hour, minute = 0, second = 0;
  if (match) [hour, minute, second] = match.slice(2).map((part) => Number(part ?? 0));
  else if (alone && /^\d{1,4}([.,]0*)?(\s*(utc|gmt|h|hs))?$/i.test(text)) {
    const digits = text.match(/^\d+/)[0];
    hour = digits.length > 2 ? Math.floor(digits / 100) : Number(digits);
    minute = digits.length > 2 ? digits % 100 : 0;
  } else {
    const serial = !alone && /^\d{5}[.,](\d+)$/.exec(text); // A fraction of a day, from Excel.
    return serial ? Math.round(Number("0." + serial[1]) * 86400) / 60 : null;
  }
  const half = /\d\s*([ap])\.?\s?m\b/i.exec(text)?.[1].toLowerCase();
  if (half) hour = hour % 12 + (half === "p" ? 12 : 0);
  return hour <= 24 && minute < 60 && second < 60 ? hour * 60 + minute + second / 60 : null;
}

const readers = new Map(dateFormats.map((format) => [format, dateReader(format)]));
const isDate = (text) => [...readers].some(([format, read]) => format !== EXCEL && read(text) != null);

/** The format that reads most of the cells, in the order a daily record has. */
export function guessDate(cells) {
  const texts = cells.map((cell) => cell.trim()).filter(Boolean).slice(0, 3000);
  const latest = Date.now() + 366 * DAY;
  const scores = [...readers].map(([format, read]) => {
    let valid = 0, steps = 0, previous = null;
    for (const text of texts) {
      const time = read(text);
      if (time == null) continue;
      if (time <= latest) valid++;
      if (previous != null && Math.abs(time - previous) <= DAY) steps++;
      previous = time;
    }
    return { format, valid, steps };
  }).sort((a, b) => b.valid - a.valid || b.steps - a.steps);
  const [best, second] = scores;
  if (!texts.length || best.valid < texts.length / 2) return { format: "", ambiguous: false };
  const ambiguous = second.valid === best.valid && second.steps === best.steps;
  return { format: best.format, ambiguous, other: ambiguous ? second.format : "" };
}

/* ---------- Reading the table ---------- */

/** Text of a file in UTF-8, UTF-16 or the Windows encoding that Excel uses. */
export function decode(bytes) {
  if (bytes[0] === 0x50 && bytes[1] === 0x4b && bytes[2] === 3) {
    throw new Error("This is an Excel workbook. Save the sheet as CSV and import that file.");
  }
  const encoding = bytes[0] === 0xff && bytes[1] === 0xfe ? "utf-16le"
    : bytes[0] === 0xfe && bytes[1] === 0xff ? "utf-16be" : "";
  if (encoding) return new TextDecoder(encoding).decode(bytes);
  try {
    return new TextDecoder("utf-8", { fatal: true }).decode(bytes);
  } catch {
    return new TextDecoder("windows-1252").decode(bytes);
  }
}

export const separators = [["\t", "Tab"], [";", "Semicolon ;"], ["|", "Bar |"], [",", "Comma ,"], [" ", "Spaces"]];
const filled = (row) => row.some((cell) => cell.trim());

function split(text, separator, limit = Infinity) {
  if (separator !== " ") return parseCsv(text, limit, separator);
  return text.split(/\r\n?|\n/, limit === Infinity ? undefined : limit)
    .map((line) => line.trim().split(/\s+/));
}

function modalWidth(rows) {
  const counts = new Map();
  for (const row of rows) if (filled(row)) counts.set(row.length, (counts.get(row.length) ?? 0) + 1);
  return [...counts].sort((a, b) => b[1] - a[1] || b[0] - a[0])[0] ?? [0, 0];
}

function guessSeparator(text) {
  // A decimal comma splits a file as regularly as a separator does, so commas go after the rest.
  for (const [separator] of separators) {
    const rows = split(text, separator, 200).filter(filled);
    const [width, count] = modalWidth(rows);
    if (width > 1 && count >= rows.length * 0.6) return separator;
  }
  return ",";
}

const numeric = (text) => /^[+-]?(\d+([.,]\d*)?|[.,]\d+)(e[+-]?\d+)?$/i.test(text);

/** Where the names and the records are: files often have notes or units above the records. */
function guessLayout(rows) {
  const [width] = modalWidth(rows);
  const isRecord = (row) => {
    const cells = row.map((cell) => cell.trim()).filter(Boolean);
    return cells.length > 1 && (cells.some(isDate) || cells.filter(numeric).length > 2);
  };
  const head = rows.slice(0, 200);
  let first = head.findIndex((row) => row.length === width && isRecord(row));
  if (first < 0) first = head.findIndex(isRecord);
  if (first < 0) first = Math.min(1, rows.length - 1);
  let header = -1, best = -1;
  for (let i = 0; i < first; i++) {
    if (rows[i].length < 2 || rows[i].length < width - 1 || !filled(rows[i])) continue;
    const known = rows[i].filter((name) => guessField(name)).length;
    if (known > best) { best = known; header = i; }
  }
  return { header, first };
}

// "1,234" can be a decimal or a thousand. "0,125", "12,5" and "1.234,5" can only be decimals.
const UNSURE = /^[+-]?[1-9]\d{0,2}[.,]\d{3}$/;

/** The decimal sign, or "" if the numbers can be read in both ways. */
function guessDecimal(rows, separator) {
  let commas = 0, points = 0, unsure = false;
  for (const row of rows) {
    for (const cell of row) {
      const comma = cell.lastIndexOf(","), point = cell.lastIndexOf(".");
      if (comma < 0 && point < 0) continue;
      const text = cell.trim();
      const both = comma >= 0 && point >= 0;
      if (both ? !/^[+-]?\d{1,3}([.,]\d{3})+[.,]\d+$/.test(text) : !numeric(text)) {
        // Two groups, as in 1,234,567, tell the sign that is not the decimal one.
        if (/^[+-]?\d{1,3}(,\d{3}){2,}$/.test(text)) points++;
        else if (/^[+-]?\d{1,3}(\.\d{3}){2,}$/.test(text)) commas++;
      } else if (UNSURE.test(text) && (separator !== "," || comma >= 0)) unsure = true;
      else if (comma > point) commas++;
      else points++;
    }
  }
  if (unsure && !commas === !points) return "";
  return commas > points ? "," : ".";
}

/** Read a table. What `options` does not set (separator, header, first, decimal) is guessed. */
export function readTable(text, options = {}) {
  const source = text.replace(/^\ufeff/, "");
  const separator = options.separator ?? guessSeparator(source);
  const rows = split(source, separator);
  while (rows.length && !filled(rows.at(-1))) rows.pop();
  if (!rows.length) throw new Error("There are no rows to import.");
  const layout = guessLayout(rows);
  const header = options.header ?? layout.header;
  const first = options.first ?? (options.header == null ? layout.first : Math.max(header + 1, layout.first));
  const records = rows.slice(first);
  const width = records.reduce((most, row) => Math.max(most, row.length), rows[header]?.length ?? 0);
  const columns = Array.from({ length: width }, (_, i) => ({
    name: rows[header]?.[i]?.trim() || "Column " + (i + 1),
    // Units often have a row of their own between the names and the records.
    hint: header < 0 ? "" : rows.slice(header, first).map((row) => row[i] ?? "").join(" "),
    samples: records.slice(0, 200).map((row) => row[i]?.trim()).filter(Boolean).slice(0, 3),
  }));
  return { rows, separator, header, first, columns, decimal: options.decimal || guessDecimal(records, separator) };
}

/* ---------- Numbers ---------- */

const MISSING = /^(-+|\*+|\.|\?|x|m|n\.?\/?[ad]\.?|nan|null|none|nd|s\/?d|missing|#n\/a|-9{3,}([.,]\d*)?)$/i;

/** A number, null for a missing value, or undefined for text that is not a number. */
export function readNumber(text, decimal = ".", tenths = false) {
  let input = text.trim();
  // -99 is the missing value of DSSAT, but -9.9 °C in a file of tenths of a degree.
  if (!input || MISSING.test(input) || (!tenths && /^-99([.,][09]*)?$/.test(input))) return null;
  const [group, point] = decimal === "," ? [".", ","] : [",", "."];
  const grouped = new RegExp("^[+-]?[1-9]\\d{0,2}(\\" + group + "\\d{3})+(\\" + point + "\\d*)?$");
  if (grouped.test(input)) input = input.replaceAll(group, "");
  return numeric(input) ? Number(input.replace(",", ".")) : undefined;
}

/* ---------- Guessing the columns ---------- */

const fieldPatterns = [
  ["", /soil|suelo|solo\b|clrsky|\bnet\b|neta|deficit|vpd|longwave|\blw|direc|\bdir\b|gust|racha|rajada|flag|qc\b|transp/],
  ["doy", /\bdoy\b|\byday\b|julian|day of (the )?year|dia del ano|dia do ano/],
  ["year", /^(year|yr|ano|anio|yyyy)$/], ["month", /^(month|mo|mon|mes)$/],
  ["day", /^(day|dy|dia|dd)$/],
  ["date", /\bdate|fecha|\bdata\b|time ?stamp|^time$|^tmstamp$|^valid$|^day /],
  ["dewp", /dew|rocio|orvalho|\btd\b/],
  ["vapr", /vapo?u?r|vprs/],
  ["rhum", /\brh|\bhum|umid|\bhr\b|\bur\b/],
  ["wind", /wind|viento|vento|\bws\d*m?\b/],
  ["rain", /rain|lluvia|chuva|precip|prcp|prectot|\bppt?\b|\brr\b/],
  ["evap", /evap/], ["dco2", /co2/], ["ozon7", /ozon|\bo3\b/],
  ["par", /\bpar\b|photosynth|fotosint/],
  ["srad", /srad|solar|radia|allsky sfc sw|shortwave|\bghi\b|\brad\b|\brg\b|\brs\b|\bslr|\bgloba?l?\b/],
];
const temperature = /\bt(emp\w*|mp\w*|2m|a|air)?\b|\bt ?(max|min)|\bair ?t|\bt[xn]\b|maxima|minima/;

function guessField(name) {
  const text = plain(name.replace(/([a-z])([A-Z])/g, "$1 $2"));
  const words = text.replace(/[([].*$/, "").trim() || text;
  const found = fieldPatterns.find(([, pattern]) => pattern.test(words));
  // The highest or lowest humidity or wind of the day is not its mean.
  if (found) return /^(rhum|wind)$/.test(found[0]) && /max|min/.test(words) ? "" : found[0];
  if (!temperature.test(words)) return "";
  if (/max|high|\btx\b/.test(words)) return "tmax";
  if (/min(?!ut)|low|\btn\b/.test(words)) return "tmin";
  return "tair";
}

function guessUnit(field, hint, values) {
  const { units } = definition(field);
  const text = plain(hint);
  // The most specific label is the last to match: "0.1 mm" is also "mm". A lone "m" is also in
  // "kg/m^2" or "at 1 m", so it only counts when the text has no other unit.
  const matches = units.filter(({ match }) => match.test(text));
  const named = matches.findLast(({ weak }) => !weak) ?? matches[0];
  if (named) return { unit: named.id };
  const sorted = values.filter(Number.isFinite).sort((a, b) => a - b);
  const middle = sorted[sorted.length >> 1];
  const largest = sorted.at(-1);
  const assume = (id) => ({ unit: id, assumed: true });
  if (units === celsius && middle > 150) return assume("K");
  if (units === celsius && middle > 45) return assume("°F");
  if (field === "wind" && middle < 25) return assume("m/s");
  if (field === "rhum" && largest <= 1) return assume("fraction (0–1)");
  if (field === "srad" && largest > 50) return assume("W/m²");
  return assume(units[0].id);
}

/**
 * The field and the unit (or date format) of each column. A unit that the file does not name is
 * `assumed` from the size of the values.
 */
export function guessColumns(table) {
  const { rows, first, columns, header, decimal } = table;
  const records = rows.slice(first).filter(filled);
  const cells = (i) => records.slice(0, 3000).map((row) => row[i] ?? "");
  const guess = columns.map(({ name }) => ({ field: header < 0 ? "" : guessField(name), unit: "" }));
  const find = (field) => guess.findIndex((column) => column.field === field);
  const parts = find("year") >= 0 && (find("doy") >= 0 || (find("month") >= 0 && find("day") >= 0));
  // "Day" can also be the name of a column of complete dates.
  let date = -1;
  if (!parts) {
    const order = [find("date"), find("day"), find("doy"), ...columns.keys()];
    date = order.find((i) => i >= 0 && guessDate(cells(i)).format) ?? -1;
  }
  guess.forEach((column, i) => {
    if (i === date) Object.assign(column, { field: "date", unit: guessDate(cells(i)).format });
    else if (!parts && ["date", "year", "month", "day", "doy"].includes(column.field)) column.field = "";
    else if (parts && column.field === "date") column.field = "";
  });
  if (header < 0 && date === 0 && columns.length === 5) {
    // The order of DSSAT, which rows pasted without names have.
    ["srad", "tmax", "tmin", "rain"].forEach((field, i) => { guess[i + 1].field = field; });
  }
  if (date < 0 || !cells(date).some((cell) => readClock(cell.trim()) != null)) {
    const clock = columns.findIndex(({ name }, i) => i !== date && /^(time|hour|hora|hr|hh|h)\b/.test(plain(name))
      && cells(i).every((cell) => readClock(cell.trim(), true) != null));
    // "HR" is also the relative humidity in Spanish, which does not stay within 24.
    if (clock >= 0) guess[clock].field = "time";
  }
  const read = date >= 0 ? dateReader(guess[date].unit) : null;
  const days = read && cells(date).map((cell) => read(cell.trim())).filter((time) => time != null);
  const subdaily = parts ? isSubdaily(cells(0).map((_, i) => ["year", "month", "day", "doy"]
    .map((field) => records[i][find(field)]).join())) : days && isSubdaily(days);
  const seen = new Set();
  guess.forEach((column, i) => {
    if (column.field === "tair" && (!subdaily || seen.has("tmax") || find("tmax") >= 0)) column.field = "";
    if (seen.has(column.field)) column.field = "";
    if (column.field) seen.add(column.field);
    if (definition(column.field)) {
      const values = cells(i).map((cell) => readNumber(cell, decimal));
      Object.assign(column, guessUnit(column.field, columns[i].hint, values));
    }
  });
  return guess;
}

const isSubdaily = (days) => days.length > 1.5 * new Set(days).size;

/* ---------- Conversion ---------- */

const plural = (count, one, many = one + "s") => count + " " + (count === 1 ? one : many);
const iso = (time) => new Date(time).toISOString().slice(0, 10);

/** How many readings a full day has, from the most common time between two of them. */
function readingsPerDay(groups) {
  const gaps = new Map();
  for (const group of groups.values()) {
    const clocks = group.map(([, , clock]) => clock).filter((clock) => clock != null).sort((a, b) => a - b);
    for (let i = 1; i < clocks.length; i++) {
      const gap = Math.round(clocks[i] - clocks[i - 1]);
      if (gap) gaps.set(gap, (gaps.get(gap) ?? 0) + 1);
    }
  }
  const [gap] = [...gaps].sort((a, b) => b[1] - a[1] || a[0] - b[0])[0] ?? [1440];
  return Math.round(1440 / gap);
}

/**
 * Daily records in DSSAT units, in date order. Nothing is dropped silently: `warnings` tells
 * what was skipped, left empty or combined, and `error` why the table cannot be imported.
 * `repeated` is set when most dates have several rows without a time: `repeats` then has to say
 * whether to keep the "first" or "combine" them, since they can be copies or readings.
 */
export function convert(table, columns, { repeats = "" } = {}) {
  const warnings = [];
  let repeated = false;
  const fail = (error) => ({ days: [], fields: [], warnings, error, repeated });
  const at = {};
  for (const [i, { field }] of columns.entries()) {
    if (!field) continue;
    if (field in at) return fail("Two columns are set to " + (roles[field] ?? variables[field].label) + ". Keep one.");
    at[field] = i;
  }
  const cell = (row, field) => (row[at[field]] ?? "").trim();
  let dateOf;
  if ("date" in at) {
    const read = dateReader(columns[at.date].unit);
    if (!read) return fail("Choose the format of the dates. It needs a year with a month and day, or a day of year.");
    dateOf = (row) => read(cell(row, "date"));
  } else if ("year" in at && ("doy" in at || ("month" in at && "day" in at))) {
    const whole = (text) => /^\d+([.,]0*)?$/.test(text) ? parseInt(text, 10) : NaN;
    dateOf = (row) => {
      const text = cell(row, "year");
      const year = text.length <= 2 ? century(whole(text)) : whole(text);
      if ("doy" in at) return ordinal(year, whole(cell(row, "doy")));
      const name = months.findIndex((names) => names.split(" ").includes(plain(cell(row, "month")).slice(0, 3)));
      return calendar(year, name < 0 ? whole(cell(row, "month")) : name + 1, whole(cell(row, "day")));
    };
  } else {
    return fail("Set the column of the date, or those of the year with the month and day or the day of year.");
  }
  const readings = Object.keys(at).filter(definition).map((field) => {
    const { units, range, label } = definition(field);
    const unit = units.find(({ id }) => id === columns[at[field]].unit) ?? units[0];
    return { field, unit, range, label, bad: 0, read: 0, short: 0, over: 0 };
  });
  if (!readings.length) return fail("Set at least one weather variable.");

  const clockOf = (row) => "time" in at ? readClock(cell(row, "time"), true)
    : "date" in at ? readClock(cell(row, "date")) : null;
  if (!table.decimal) {
    for (const row of table.rows.slice(table.first)) {
      const { field, label } = readings.find(({ field }) => UNSURE.test(cell(row, field))) ?? {};
      if (field) return fail(label + " has numbers such as " + cell(row, field) + ", with a decimal or a thousands sign. Choose the decimal sign.");
    }
  }
  const groups = new Map();
  let undated = 0, example = "";
  table.rows.slice(table.first).forEach((row, i) => {
    if (!filled(row)) return;
    const time = dateOf(row);
    if (time == null) {
      if (!undated++) example = "row " + (table.first + i + 1) + ": " + row.join(" ").trim().slice(0, 40);
      return;
    }
    if (!groups.has(time)) groups.set(time, []);
    groups.get(time).push([row, table.first + i + 1, clockOf(row)]);
  });
  if (!groups.size) return fail("No row has a date in this format. Check " + example);
  const assumed = readings.filter(({ field }) => columns[at[field]].assumed);
  if (assumed.length) {
    warnings.push("The file does not name these units. Check them: "
      + assumed.map(({ label, unit }) => label + " (" + unit.id + ")").join(", ") + ".");
  }
  if (undated) warnings.push(plural(undated, "row") + " without a valid date will be skipped (" + example + ").");

  const several = () => {
    let rows = 0;
    for (const group of groups.values()) rows += group.length;
    return rows > 1.5 * groups.size;
  };
  const clocks = new Set([...groups.values()].flatMap((group) => group.map(([, , clock]) => clock)));
  clocks.delete(null);
  const timed = clocks.size > 1;
  repeated = !timed && several();
  if (repeated && !repeats) {
    return fail("Most dates have several rows and no time of day. Choose whether to keep the first row of each date "
      + "or combine them as readings of the day, or set the column of the time.");
  }
  // Rows of the same moment are copies. Adding them up would double the rain.
  let copies = 0, copied;
  const keepFirst = (key) => {
    for (const [time, group] of groups) {
      const seen = new Set();
      const kept = group.filter((entry) => !seen.has(key(entry)) && seen.add(key(entry)));
      if (kept.length < group.length) { copies += group.length - kept.length; copied ??= time; }
      groups.set(time, kept);
    }
  };
  if (timed) keepFirst(([, , clock]) => clock);
  const subdaily = several() && (timed || repeats === "combine");
  if (!subdaily) keepFirst(() => 0);
  if (copies) {
    warnings.push(plural(copies, "row") + " repeating a date" + (subdaily ? " and time" : "")
      + " will be skipped, keeping the first (" + iso(copied) + ").");
  }
  if ("tair" in at && !subdaily) {
    return fail("Air temperature gives the high and low only from several readings a day. Set High temperature and Low temperature.");
  }

  const days = [];
  const sizes = [...groups.values()].map((group) => group.length).sort((a, b) => a - b);
  const usual = timed && subdaily ? readingsPerDay(groups) : sizes[sizes.length >> 1];
  let partial = 0;
  for (const [time, group] of [...groups].sort((a, b) => a[0] - b[0])) {
    const day = { date: iso(time) };
    let complete = group.length >= usual;
    for (const reading of readings) {
      const { field, unit, range } = reading;
      const [low, high] = range;
      const radiation = field === "srad" || field === "par";
      const values = [];
      for (const [row, line] of subdaily ? group : group.slice(0, 1)) {
        const text = cell(row, field);
        let value = readNumber(text, table.decimal, unit.tenths);
        if (value === null) continue;
        reading.read++;
        if (value !== undefined) value = value * unit.factor + unit.offset;
        // Sensors read slightly below zero at night, and midday is far above the daily mean.
        if (subdaily && radiation && value < 0) value = 0;
        if (value === undefined || value < low - 1e-9 || value > high * (subdaily && radiation ? 4 : 1) + 1e-9) {
          if (!reading.bad++) reading.example = "row " + line + ": " + text.slice(0, 20);
          continue;
        }
        values.push(value);
      }
      if (values.length < (subdaily ? group.length : 0)) complete = false;
      if (!values.length) continue;
      if (subdaily && radiation && unit.rate && values.length < usual * 0.9) {
        // The mean of some hours says nothing of the 24: at midday it is several times higher.
        if (!reading.short++) reading.shortDate = day.date;
        continue;
      }
      const round = (value) => {
        const scale = 10 ** (variables[field]?.decimals ?? 2);
        return Math.round(value * scale) / scale + 0;
      };
      const highest = () => round(values.reduce((a, b) => Math.max(a, b)));
      const lowest = () => round(values.reduce((a, b) => Math.min(a, b)));
      if (field === "tair") {
        if (!("tmax" in at)) day.tmax = highest();
        if (!("tmin" in at)) day.tmin = lowest();
      } else if (variables[field].combine) {
        day[field] = variables[field].combine === "max" ? highest() : lowest();
      } else {
        const sum = values.reduce((a, b) => a + b, 0);
        const value = round(unit.rate ? sum / values.length : sum);
        if (value > high) {
          if (!reading.over++) reading.overDate = day.date + ": " + value;
          continue;
        }
        day[field] = value;
      }
    }
    if (!complete) partial++;
    if (Object.keys(day).length > 1) days.push(day);
  }
  for (const { field, label, unit, bad, read, example, short, shortDate, over, overDate } of readings) {
    if (bad > read / 2) return fail(label + " has values that are not possible in " + unit.id + " (" + example + "). Check its unit.");
    if (bad) warnings.push(label + ": " + plural(bad, "value") + " out of range or not a number will be left empty (" + example + ").");
    if (short) warnings.push(label + ": " + plural(short, "day") + " without readings for the 24 hours will be left empty (" + shortDate + ").");
    if (over) {
      warnings.push(label + ": " + plural(over, "daily total") + " above " + variables[field].range[1] + " " + unitsOf(field)[0]
        + " will be left empty (" + overDate + "). Check the unit.");
    }
  }
  if (!days.length) return fail(["The selected columns have no values that can be imported.", ...warnings].join(" "));
  if (subdaily) {
    warnings.unshift("The file has about " + usual + " readings a day. They become daily values: highest and lowest temperature, "
      + "total rain, evaporation and energy, and the mean of the rest.");
    if (partial) warnings.push(plural(partial, "day") + " with fewer readings than a full day. Check their totals, highs and lows.");
    if (!timed) warnings.push("Without the time of the readings, they are taken to cover the whole day.");
  }
  const empty = groups.size - days.length;
  if (empty) warnings.push(plural(empty, "day") + " without values will be skipped.");
  const span = (Date.parse(days.at(-1).date) - Date.parse(days[0].date)) / DAY + 1;
  if (span > days.length) warnings.push(plural(span - days.length, "day") + " missing between the first and the last.");
  const fields = Object.keys(variables).filter((field) => days.some((day) => field in day));
  const absent = ["srad", "tmax", "tmin", "rain"].filter((field) => !fields.includes(field));
  if (absent.length) warnings.push("No values for " + absent.map((field) => variables[field].label.toLowerCase()).join(", ") + ". A simulation needs them.");
  const crossed = days.filter((day) => day.tmin > day.tmax);
  if (crossed.length) {
    warnings.push(plural(crossed.length, "day") + " with a low above the high (" + crossed[0].date + "). Check the columns, or fix them before saving.");
  }
  return { days, fields, warnings, error: "", repeated };
}

/** Existing days with the imported values on top. Values that the file does not have stay. */
export function mergeDays(existing, imported) {
  const days = new Map(existing.map((day) => [day.date, day]));
  for (const day of imported) days.set(day.date, { ...days.get(day.date), ...day });
  return [...days.values()].sort((a, b) => a.date < b.date ? -1 : 1);
}
