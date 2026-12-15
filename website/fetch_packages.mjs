/*
 * Puts the Python packages the browser may need next to Pyodide, so the site serves them itself.
 *
 * Reads Pyodide's lock file, adds the dependencies of the packages asked for, downloads each
 * wheel from Pyodide's distribution once, at build time, and checks it against the lock file's
 * SHA-256. In the browser the packages are then loaded from this site, and only when the code
 * imports them. The lock file is rewritten so that Pyodide's other packages point to its
 * server, for `%pip install`.
 *
 * Usage: node fetch_packages.mjs <pyodide folder> <pyodide version> <package> [<package> ...]
 */

import { createHash } from "node:crypto";
import { readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";

const [folder, version, ...wanted] = process.argv.slice(2);
const lock = JSON.parse(readFileSync(join(folder, "pyodide-lock.json"), "utf8"));
const base = `https://cdn.jsdelivr.net/pyodide/v${version}/full/`;

const chosen = new Map();
function add(name) {
  const key = name.toLowerCase();
  if (chosen.has(key)) {
    return;
  }
  const entry = lock.packages[key];
  if (!entry) {
    throw new Error(`${name} is not a package of Pyodide ${version}`);
  }
  chosen.set(key, entry);
  for (const dependency of entry.depends ?? []) {
    add(dependency);
  }
}
wanted.forEach(add);

let total = 0;
for (const [name, entry] of [...chosen].sort()) {
  const response = await fetch(base + entry.file_name);
  if (!response.ok) {
    throw new Error(`${entry.file_name}: HTTP ${response.status}`);
  }
  const data = Buffer.from(await response.arrayBuffer());
  const digest = createHash("sha256").update(data).digest("hex");
  if (digest !== entry.sha256) {
    throw new Error(`${entry.file_name}: SHA-256 does not match the lock file`);
  }
  writeFileSync(join(folder, entry.file_name), data);
  total += data.length;
  console.log(`${name.padEnd(18)} ${entry.version.padEnd(14)} ${(data.length / 1e6).toFixed(1)} MB`);
}
console.log(`${chosen.size} packages, ${(total / 1e6).toFixed(1)} MB`);

// The other packages of Pyodide stay on its server: their file names become full addresses, so
// `%pip install` can load them from there (with the lock file's SHA-256 as the integrity check).
// The code's imports load only the packages served here (session.mjs).
for (const [key, entry] of Object.entries(lock.packages)) {
  if (!chosen.has(key)) {
    entry.file_name = base + entry.file_name;
  }
}
writeFileSync(join(folder, "pyodide-lock.json"), JSON.stringify(lock));
