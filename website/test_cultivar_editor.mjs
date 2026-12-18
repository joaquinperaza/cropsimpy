// node --test website/test_cultivar_editor.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { coefficientInfo } from "./ide/cultivar-coefficients.js";
import { cultivarForm } from "./ide/form-cultivar.js";
import { candidate, newInput } from "./ide/inputs.js";

test("all bundled genotype headers have model-specific descriptions and units", () => {
  for (const model of ["WHCER", "BACER", "MZCER", "SBGRO", "CNGRO"]) {
    for (const ext of ["CUL", "ECO"]) {
      const name = model + "048." + ext;
      assert.equal(candidate(name.toLowerCase()), "cultivar");
      const file = readFileSync(new URL("../tests/data/inputs/" + name, import.meta.url), "utf8");
      const header = file.match(/^@[^!\r\n]+/m)[0].trim().split(/\s+/);
      const codes = header.slice(ext === "CUL" ? 4 : header[1].startsWith("ECONAME") ? 2 : 1);
      for (const code of codes) {
        const { description, unit } = coefficientInfo(code, codes, ext);
        assert.ok(description && unit && unit !== "—", name + " " + code);
      }
      if (codes.includes("G2")) {
        assert.equal(coefficientInfo("G2", codes, ext).unit, model === "MZCER" ? "kernels/plant" : "mg/kernel");
      }
    }
  }
  assert.equal(coefficientInfo("P1", ["P1", "OTHER"], "CUL").unit, "—");
  assert.equal(candidate("myfile.SPE"), null);
});

test("rice coefficients describe grain weight and temperature thresholds without an ECO", () => {
  const file = readFileSync(new URL("../tests/data/inputs/RICER048.CUL", import.meta.url), "utf8");
  const codes = file.match(/^@[^!\r\n]+/m)[0].trim().split(/\s+/).slice(4);
  for (const code of codes) assert.notEqual(coefficientInfo(code, codes, "CUL").unit, "—", code);
  assert.equal(coefficientInfo("G2", codes, "CUL").unit, "g/grain");
  assert.equal(coefficientInfo("TCLDP", codes, "CUL").unit, "°C");
  assert.equal(coefficientInfo("P2R", codes, "CUL").unit, "°C·d/h");
  assert.equal(coefficientInfo("G2", ["P2R", "G2"], "CUL").unit, "—");
});

test("sorghum uses its own cultivar and ecotype units, including P2 and G2", () => {
  for (const ext of ["CUL", "ECO"]) {
    const url = new URL("../tests/data/inputs/SGCER048." + ext, import.meta.url);
    const header = readFileSync(url, "utf8").match(/^@[^!\r\n]+/m)[0].trim().split(/\s+/);
    const codes = header.slice(ext === "CUL" ? 4 : 2);
    const info = code => coefficientInfo(code, codes, ext);
    for (const code of codes) assert.notEqual(info(code).unit, "—", code);
    if (ext === "CUL") {
      assert.equal(info("P2").unit, "°C·d");
      assert.equal(info("P2R").unit, "°C·d/h");
      assert.equal(info("G2").unit, "factor");
      assert.match(info("G2").description, /panicle/);
    } else {
      assert.equal(info("PLAM").unit, "cm²/plant");
    }
  }
});

test("sorghum accepts blank photoperiod fields and requires a pair for edits", () => {
  const coefficients = { PANTH: 617.5, PBASE: null, PSAT: null };
  const data = { extension: "CUL", codes: Object.keys(coefficients), named: true,
    records: [{ id: "IB0026", coefficients }] };
  const form = cultivarForm(null, data);
  assert.equal(form.check(), undefined);
  coefficients.PBASE = 16;
  assert.equal(form.check().key, "PSAT");
  coefficients.PSAT = 12.5;
  assert.equal(form.check(), undefined);
  coefficients.PANTH = null;
  assert.equal(form.check().key, "PANTH");
});

test("new catalogs keep the selected DSSAT type and never overwrite an existing file", async () => {
  const writes = [];
  const workspace = { freePath: name => name, exists: p => p === "old.CUL", write: p => writes.push(p) };
  const python = { input: async request => {
    assert.equal(request.crop, "SB");
    assert.equal(request.format, "dssat");
    return { text: "sample" };
  } };
  const create = name => newInput({ kind: "cultivar", crop: "SB", extension: "CUL",
    workspace, python, ask: async () => name });
  for (const invalid of ["old.CUL", "test.ECO", "test.json", "test.WHX"]) {
    await assert.rejects(create(invalid));
  }
  await create("custom.cul");
  assert.deepEqual(writes, ["custom.cul"]);
});
