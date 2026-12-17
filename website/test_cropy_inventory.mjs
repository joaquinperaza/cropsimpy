import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import test from "node:test";
import { workspaceInventory } from "./ide/cropy-inventory.js";
import { permitted } from "./ide/cropy-tools.js";
import { Workspace } from "./ide/workspace.js";

function workspace(files) {
  const result = new Workspace(null);
  for (const [path, value] of Object.entries(files)) {
    result.entries.set(path, { data: typeof value === "string" ? new TextEncoder().encode(value) : value });
  }
  return result;
}

test("real workspace weather endpoints, soil IDs and experiment site are independently discoverable", () => {
  const data = new URL("./data/", import.meta.url);
  const files = Object.fromEntries(readdirSync(data).filter(name => /\.(WTH|SOL)$/.test(name))
    .map(name => ["inputs/" + name, readFileSync(new URL(name, data))]));
  const trial = new URL("../tests/data/canola/NOTH1201/NOTH1201.CNX", import.meta.url);
  files["somewhere/test.CNX"] = readFileSync(trial);
  const result = workspaceInventory(workspace(files), {}, permitted);
  assert.match(result, /UYL0 lat\/lon -34,-57 1966-01-01 to 1992-12-31 inputs\/UYLE6601.WTH .*inputs\/UYLE9201.WTH \(27 files\)/);
  assert.ok(result.includes("glob inputs/UYLE*.WTH"));
  assert.match(result, /inputs\/UY.SOL \(69\) WI_PHUY068 Uruguay -33.917,-57.083/);
  assert.match(result, /somewhere\/test.CNX West nissipping, North Bay, ON crop\/cultivar_id=CN\/CA0001 first PDATE 2012-05-05/);
  assert.doesNotMatch(result, /@PEOPLE|@NOTES|Ottawa|Jing|SLB|TMAX/);
});

test("station grouping follows metadata and observation dates rather than path or year guesses", () => {
  const wth = (lat, a, b) => "*WEATHER DATA: Coastal valley\r\n@ INSI LAT LONG\r\n" +
    " WIND " + lat + " 174.5\r\n@DATE SRAD TMAX TMIN RAIN\r\n" +
    a + " 10 30 20 0\r\n" + b + " 11 28 16 2\r\n";
  const files = workspace({
    "site/a.wth": wth(-40, "2024001", "2024060"), "site/b.wth": wth(-40, "23360", "23365"),
    "site/c.wth": wth(-39, "35001", "35010"), "site/bad.WTH": wth(-38, "23366", "23367"),
    "archive/z.wth": wth(-40, "36001", "36010"), "other/test.CUL": "ignored",
  });
  const result = workspaceInventory(files, { prefix: "site/" }, permitted);
  assert.match(result, /WIND Coastal valley lat\/lon -40,174.5 2023-12-26 to 2024-02-29 site\/b.wth … site\/a.wth \(2 files\)/);
  assert.match(result, /-39,174.5 2035-01-01 to 2035-01-10/);
  assert.doesNotMatch(result, /archive|1936|test.CUL|-38,174/);
  const full = workspaceInventory(files, {}, permitted);
  assert.match(full, /1936-01-01 to 1936-01-10/);
  assert.match(full, /Genotypes: other\/test.CUL/);
  assert.doesNotMatch(workspaceInventory(files, { prefix: "site/", offset: 1 }, permitted), /site\/a.wth/);
});

test("no linked contents, private paths, credentials or unrelated code and notes enter inventory", () => {
  const files = workspace({
    ".ssh/a.sol": "no", "credentials/file.WTH": "no", "linked/table.csv": "no",
    "client.py": "no", "station.csv": "no", "data/genotype.CUL": "ignored",
    "data/safe.CNX": "*EXP.DETAILS: hidden\n@PEOPLE\nJane Doe\n@SITE\nA farm\n@NOTES\nprivate memo",
    "data/broken.WHX": "*EXP.DETAILS: hidden\n@SITE\nApi_key=SECRET_PHRASE\n",
    "data/corrupt.SOL": new Uint8Array([0, 1]),
  });
  files.entries.get("linked/table.csv").linked = {};
  const reads = [], read = files.read.bind(files);
  files.read = path => { reads.push(path); return read(path); };
  const result = workspaceInventory(files, {}, permitted);
  assert.deepEqual(reads, ["data/broken.WHX", "data/corrupt.SOL", "data/safe.CNX"]);
  assert.doesNotMatch(result, /Jane Doe|private memo|\.ssh|credentials|linked|SECRET_PHRASE|hidden|ignored/);
  assert.match(result, /A farm/);
  assert.match(result, /client.py/);
});

test("a page has bounded reads and output even for giant inputs", () => {
  const files = workspace(Object.fromEntries(Array.from({ length: 150 }, (_, i) =>
    [String(i).padStart(3, "0") + "x".repeat(100) + ".SOL", null])));
  let reads = 0, decoded = 0;
  files.read = () => {
    reads++;
    return { length: 500000000, subarray(start, end) { decoded += end - start; return new Uint8Array(); } };
  };
  const result = workspaceInventory(files, {}, permitted);
  assert.ok(result.length <= 2800 && result.endsWith("…"));
  assert.ok(reads <= 80 && decoded <= 512 * 1024);
  assert.doesNotMatch(result, /080x/);
});

test("a suggested glob must exactly cover the station, even for overlapping stems", () => {
  const records = "*WEATHER DATA: Farm\n@ INSI LAT LONG\n SITE -40 170\n@DATE SRAD TMAX TMIN RAIN\n24001 1 2 3 4\n";
  const inputs = {"test.WTH": records, "test.W1.WTH": records};
  assert.match(workspaceInventory(workspace(inputs), {}, permitted), /glob test\*\.WTH/);
  inputs["test2.WTH"] = records.replace(" SITE ", " NEXT ");
  assert.doesNotMatch(workspaceInventory(workspace(inputs), {}, permitted), /glob/);
});

test("FileX metadata joins real soil and cultivar IDs on the visible page only", () => {
  const trial = readFileSync(new URL("../tests/data/canola/NOTH1201/NOTH1201.CNX", import.meta.url));
  const files = workspace({
    "field/trial.CNX": trial, "field/CNGRO048.CUL": "CA0001 Invigor5440\n",
    "field/SBGRO048.CUL": "CA0001 Wrong crop\n", "field/CNGRO049.CUL": "CA0002 Wrong cultivar\n",
    "field/soil.SOL": "*NOTH030003  Soil\n@SITE COUNTRY\n Farm\n",
  });
  const result = workspaceInventory(files, {}, permitted);
  assert.ok(result.includes("crop/cultivar_id=CN/CA0001"));
  assert.match(result, /treatments=1,2,3,4 WSTA=NOTH ID_SOIL=NOTH030003@field\/soil.SOL CUL=field\/CNGRO048.CUL\n/);
  assert.doesNotMatch(result, /Wrong|@PEOPLE|Sim-50N/);
  assert.doesNotMatch(workspaceInventory(files, {prefix:"field/trial"}, permitted), /@field\/soil|CUL=/);
});
