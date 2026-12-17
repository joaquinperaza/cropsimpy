import { checkText } from "./assistant-context.js";

// Saved file metadata for an explicit list_files call. Never decode arbitrary
// workspace text, a whole weather series or a linked file's preview.
const decoder = new TextDecoder();
const sample = (bytes, start, end) => {
  const text = decoder.decode(bytes.subarray(start, end));
  if (text.includes("\0")) throw new Error("Binary data");
  return checkText(text);
};
const place = value => value?.trim().replace(/\s+/g, " ").match(/^[\p{L}\d.,;() '°/-]{1,65}$/u)?.[0] ?? "";

function calendarDate(code) {
  if (!code) return;
  let year = Number(code.slice(0, -3));
  if (code.length === 5) year += year <= 35 ? 2000 : 1900; // cropsimpy.core.dates.expand_year
  const date = new Date(Date.UTC(year, 0, Number(code.slice(-3))));
  if (date.getUTCFullYear() === year) return date.toISOString().slice(0, 10);
}

function station(path, bytes, head) {
  const fields = head.match(/^@\s*INSI\s+LAT\s+LONG[^\n]*\n[ \t]*([\w-]{1,12})\s+(-?[\d.]+)\s+(-?[\d.]+)/im);
  if (!fields) return;
  const [, code, latitude, longitude] = fields;
  const lat = Number(latitude), lon = Number(longitude);
  const rows = head.split(/^@\s*DATE\b/im)[1];
  const tail = sample(bytes, -1024);
  const first = calendarDate(rows?.match(/^[ \t]*(\d{5}|\d{7})[ \t]+[-.\d]/m)?.[1]);
  const last = calendarDate([...tail.matchAll(/(?:^|\n)[ \t]*(\d{5}|\d{7})[ \t]+[-.\d]/g)].at(-1)?.[1]);
  if (!first || !last || first > last) return;
  const title = place(head.match(/^\*WEATHER(?: DATA)?[ \t]*:([^\n]+)/im)?.[1]);
  const coordinates = Math.abs(lat) <= 90 && Math.abs(lon) <= 180 && lon !== -99;
  return { path, first, last, code, title, lat, lon, coordinates };
}

// Supply a glob only when it exactly reproduces the visible group, including
// in paginated workspaces with multiple stations or linked inputs.
function matchingGlob(group, allPaths) {
  if (group.length < 2) return "";
  const first = group[0].path;
  const extension = first.slice(first.lastIndexOf("."));
  let prefix = first.slice(0, -extension.length);
  for (const { path } of group) {
    while (!path.slice(0, -extension.length).startsWith(prefix)) prefix = prefix.slice(0, -1);
  }
  if (prefix.endsWith("/") || !/^[a-zA-Z0-9_./-]+$/.test(prefix) ||
      !group.every(item => item.path.endsWith(extension))) return "";
  const matches = allPaths.filter(path => path.startsWith(prefix) && path.endsWith(extension)
    && path.length >= prefix.length + extension.length && !path.slice(prefix.length).includes("/"));
  return matches.length === group.length ? " glob " + prefix + "*" + extension : "";
}

function weatherSummary(group, allPaths) {
  group.sort((a, b) => a.first.localeCompare(b.first));
  const first = group[0], last = group.reduce((a, b) => a.last > b.last ? a : b);
  const title = first.title && first.title !== first.code ? " " + first.title : "";
  const coords = first.coordinates ? " lat/lon " + first.lat + "," + first.lon : "";
  const paths = group.length > 1 ? first.path + " … " + last.path + " (" + group.length + " files)" : first.path;
  return first.code + title + coords + " " + first.first + " to " + last.last + " " + paths + matchingGlob(group, allPaths);
}

function soilSummary(path, head, stations, partial) {
  const profiles = [];
  for (const [, id, row] of head.matchAll(/^\*([\w-]{1,16})[ \t][^\n]*\n@\s*SITE\b[^\n]*\n([^\n]+)/gim)) {
    const site = place(row.slice(0, 12)), country = place(row.slice(12, 24));
    const [lat, lon] = row.slice(24).trim().split(/\s+/, 2).map(Number);
    const coords = Math.abs(lat) <= 90 && Math.abs(lon) <= 180 && lon !== -99;
    // Show representative IDs close to the listed stations, not just the
    // first few records in a national soil catalog. These are not field matches.
    let distance = Infinity;
    for (const station of stations) if (coords && station.coordinates) {
      distance = Math.min(distance, (lat - station.lat) ** 2 + (lon - station.lon) ** 2);
    }
    const label = [site, country].filter(s => s && s !== "-99").join(" ");
    profiles.push({ distance, text: [id, label, coords ? lat + "," + lon : ""].filter(Boolean).join(" ") });
  }
  if (!profiles.length) return path;
  profiles.sort((a, b) => a.distance - b.distance);
  return path + " (" + profiles.length + (partial ? "+" : "") + ") " +
    profiles.slice(0, 3).map(p => p.text).join(", ");
}

// Read only declared columns of FileX tables. In particular, exclude the
// free-text experiment title, treatment names, general notes and contacts.
function experimentSummary(path, head, profiles, catalogs, partial) {
  if (!/^\*EXP\.DETAILS/im.test(head)) return path;
  const site = place(head.match(/^@SITE[ \t]*\r?\n([^\n]+)/im)?.[1]);
  const rows = pattern => {
    const body = head.split(pattern)[1]?.split(/^[*@]/m, 1)[0] ?? "";
    return body.split(/\r?\n/).filter(line => /^\s*\d+\s+/.test(line)).map(line => line.trim().split(/\s+/));
  };
  const ids = rows(/^@N\s+R\s+O\s+C\s+TNAME[^\n]*\n/im).map(row => row[0]);
  const cultivars = rows(/^@C\s+CR\s+INGENO[^\n]*\n/im)
    .filter(([, crop, id]) => /^\w{2}$/.test(crop ?? "") && /^[\w-]{1,12}$/.test(id ?? ""));
  const fields = rows(/^@L\s+ID_FIELD\s+WSTA[^\n]*\n/im);
  const date = calendarDate(head.match(/^@P\s+PDATE[^\n]*\n\s*\d+\s+(\d{5}|\d{7})\b/im)?.[1]);
  const compact = values => [...new Set(values)].slice(0, 10).join(",") + (new Set(values).size > 10 ? ",…" : "");
  const station = compact(fields.map(row => row[2]).filter(v => /^[\w-]{1,12}$/.test(v ?? "")));
  const soils = compact(fields.map(row => row[11]).filter(v => /^[\w-]{1,16}$/.test(v ?? ""))
    .map(id => profiles.has(id) ? id + "@" + profiles.get(id) : id));
  const files = [];
  for (const [, crop, id] of cultivars) {
    for (const [file, codes] of catalogs) {
      // Cultivar codes are not unique across crops. Require both pieces of evidence.
      if (file.split("/").at(-1).toUpperCase().startsWith(crop.toUpperCase()) && codes.has(id)) files.push(file);
    }
  }
  return [path, site, cultivars.length &&
    compact(cultivars.map(([, crop, id]) => "crop=" + crop + " cultivar_id=" + id)), date && "first PDATE " + date,
    ids.length && "treatments=" + compact(ids), station && "WSTA=" + station,
    soils && "ID_SOIL=" + soils, files.length && "CUL=" + compact(files), partial && "(partial)"].filter(Boolean).join(" ");
}

export function workspaceInventory(workspace, { prefix = "", offset = 0 } = {}, permitted) {
  const weather = new Map(), soils = [], experiments = [], genotypes = [], other = [];
  const allPaths = workspace.files();
  const paths = allPaths.filter(path => path.startsWith(prefix) && permitted(path));
  let soilBudget = 512 * 1024;
  for (const path of paths.slice(offset, offset + 80)) {
    if (workspace.isLinked?.(path)) continue;
    if (/\.(cul|eco|spe)$/i.test(path)) { genotypes.push(path); continue; }
    if (!/\.(wt[hg]|sol|[a-z]{2}x)$/i.test(path)) { other.push(path); continue; }
    try {
      const bytes = workspace.read(path);
      if (/\.sol$/i.test(path)) {
        const count = Math.min(soilBudget, 128 * 1024, bytes.length);
        soilBudget -= count;
        soils.push([path, sample(bytes, 0, count), count < bytes.length]);
      } else if (/\.wt[hg]$/i.test(path)) {
        const record = station(path, bytes, sample(bytes, 0, 4096));
        if (!record) { other.push(path); continue; }
        const key = [path.slice(0, path.lastIndexOf("/") + 1), record.code, record.lat, record.lon].join("|");
        if (!weather.has(key)) weather.set(key, []);
        weather.get(key).push(record);
      } else experiments.push([path, sample(bytes, 0, 32768), bytes.length > 32768]);
    } catch {
      // Unreadable or sensitive metadata stays local. The permitted filename
      // is already visible in the ordinary list_files result.
      other.push(path);
    }
  }
  const profiles = new Map(), catalogs = new Map();
  for (const [path, head] of soils) {
    for (const [, id] of head.matchAll(/^\*([\w-]{1,16})[ \t][^\n]*\n@\s*SITE\b/gim)) {
      profiles.set(id, profiles.has(id) ? profiles.get(id) + "|" + path : path);
    }
  }
  let catalogBudget = 512 * 1024;
  if (experiments.some(([, head]) => /^@C\s+CR\s+INGENO/im.test(head))) {
    for (const path of genotypes.filter(p => /\.cul$/i.test(p))) {
      if (!catalogBudget) break;
      try {
        const bytes = workspace.read(path);
        const count = Math.min(catalogBudget, 128 * 1024, bytes.length);
        catalogBudget -= count;
        const codes = sample(bytes, 0, count).matchAll(/^([\w-]{1,12})[ \t]/gm);
        catalogs.set(path, new Set([...codes].map(match => match[1])));
      } catch { /* Only use checked text from a readable cultivar catalog. */ }
    }
  }
  const groups = [...weather.values()].sort((a, b) => b.length - a.length);
  const stations = groups.map(group => group[0]);
  const lines = [];
  for (const [label, values] of [
    ["FileX", experiments.map(([path, head, partial]) => experimentSummary(path, head, profiles, catalogs, partial))],
    ["Weather extents (check gaps)", groups.map(group => weatherSummary(group, allPaths))],
    ["Soils (sample profile IDs)", soils.map(([path, head, partial]) => soilSummary(path, head, stations, partial))],
    ["Genotypes", genotypes], ["Other", other],
  ]) if (values.length) lines.push(label + ": " + values.join("; "));
  const result = lines.join("\n");
  return checkText(result.length <= 2800 ? result : result.slice(0, 2799) + "…");
}
