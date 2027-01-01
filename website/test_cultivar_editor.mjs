// node --test website/test_cultivar_editor.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { coefficientInfo, fileModel, genotypeModel, withoutEcotype } from "./ide/cultivar-coefficients.js";
import { candidate, genotypeOptions, newInput } from "./ide/inputs.js";

test("all bundled genotype headers have model-specific descriptions and units", () => {
  const g2 = { MZCER: "kernels/plant", PTSUB: "cm²/m²/day" };
  for (const model of ["WHCER", "BACER", "MZCER", "SBGRO", "CNGRO", "PTSUB"]) {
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
        assert.equal(coefficientInfo("G2", codes, ext).unit, g2[model] ?? "mg/kernel");
      }
    }
  }
  assert.equal(coefficientInfo("P1", ["P1", "OTHER"], "CUL").unit, "—");
  assert.equal(candidate("myfile.SPE"), null);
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

// The codes of the first table of a genotype file of tests/data/inputs.
function header(name) {
  const file = readFileSync(new URL("../tests/data/inputs/" + name, import.meta.url), "latin1");
  const codes = file.match(/^@[^!\r\n]+/m)[0].trim().split(/\s+/);
  return codes.slice(name.endsWith("CUL") ? 4 : codes[1].startsWith("ECONAME") ? 2 : 1);
}

test("every model is known by its file name, and by codes that no other model has", () => {
  // The shipped headers of the models that share codes: maize, IXIM, sorghum, rice, NWheat,
  // and the three that run today beside them.
  const models = {
    "MZCER048.CUL": "MZCER", "MZCER048.ECO": "MZCER", "MZIXM048.CUL": "MZIXM", "MZIXM048.ECO": "MZIXM",
    "SGCER048.CUL": "SGCER", "SGCER048.ECO": "SGCER", "RICER048.CUL": "RICER",
    "WHAPS048.CUL": "WHAPS", "WHAPS048.ECO": "WHAPS", "WHCER048.CUL": "CSCER", "WHCER048.ECO": "CSCER",
    "WHCRP048.CUL": "CSCRP", "WHCRP048.ECO": "CSCRP",
    "BACRP048.CUL": "CSCRP", "BACRP048.ECO": "CSCRP",
    "PTSUB048.CUL": "PTSUB", "PTSUB048.ECO": "PTSUB",
    "BACER048.CUL": "CSCER", "SBGRO048.CUL": "CRGRO", "SBGRO048.ECO": "CRGRO", "CNGRO048.ECO": "CRGRO",
  };
  const info = {};
  for (const [name, model] of Object.entries(models)) {
    const ext = name.slice(-3), codes = header(name);
    assert.equal(fileModel(name), model, name);
    assert.equal(fileModel("data/" + name.toLowerCase()), model, name);
    assert.equal(genotypeModel(name, codes, ext), model, name);
    // Renamed: the codes alone tell the model, and give the same definitions.
    assert.equal(genotypeModel("My file." + ext, codes, ext), model, name + " by its codes");
    info[name] = code => coefficientInfo(code, codes, ext, model);
    for (const code of codes) {
      assert.deepEqual(coefficientInfo(code, codes, ext), info[name](code), name + " " + code);
    }
  }
  // The name of the file comes first: a sorghum table in a file named for maize is maize's.
  assert.equal(genotypeModel("MZCER048.CUL", header("SGCER048.CUL"), "CUL"), "MZCER");
  assert.equal(fileModel("WHCRP048.ECO"), "CSCRP");
  assert.equal(fileModel("BRFRM048.CUL"), "PRFRM");
  assert.equal(fileModel("Sorghum.CUL"), "");

  // Codes that two models share select none: P2R (rice and sorghum), PPSEN (CROPGRO and
  // NWheat), GDDE (maize, sorghum and NWheat), DJTI (maize, IXIM and millet), P1 P2 G2.
  for (const [codes, ext] of [[["P1", "P2R", "P5", "P2O", "G1", "G2"], "CUL"], [["PPSEN", "P1", "P5"], "CUL"],
    [["P1", "P2", "G2"], "CUL"], [["TBASE", "TOPT", "ROPT", "GDDE", "RUE", "KCAN"], "ECO"],
    [["TBASE", "TOPT", "ROPT", "DJTI", "GDDE", "RUE", "KCAN"], "ECO"],
    // RUE1 and RUE2 are the whole table of the potato ecotypes, and two cells of NWheat's.
    [["TBASE", "RUE1", "RUE2"], "ECO"], [["RUE1"], "ECO"]]) {
    assert.equal(genotypeModel("mine." + ext, codes, ext), "", codes.join(" "));
    assert.equal(coefficientInfo(codes[0], codes, ext).unit, "—");
  }

  // The same code, another meaning in each model.
  assert.equal(info["MZCER048.CUL"]("G2").unit, "kernels/plant");
  assert.equal(info["MZIXM048.CUL"]("G2").unit, "kernels/plant");
  assert.equal(info["SGCER048.CUL"]("G2").unit, "factor");
  assert.equal(info["RICER048.CUL"]("G2").unit, "g");
  assert.equal(info["MZCER048.CUL"]("P2").unit, "days/h");
  assert.equal(info["SGCER048.CUL"]("P2").unit, "°C·d");
  assert.equal(info["SGCER048.CUL"]("P2R").unit, info["RICER048.CUL"]("P2R").unit);
  assert.match(info["RICER048.CUL"]("G1").description, /spikelets/);
  assert.match(info["SGCER048.CUL"]("G1").description, /leaf size/);
  assert.equal(info["WHAPS048.CUL"]("PPSEN").unit, "factor");
  assert.equal(info["SBGRO048.CUL"]("PPSEN").unit, "1/h");
  assert.match(info["WHAPS048.ECO"]("TTOP").description, /development stops/);
  assert.match(info["MZIXM048.CUL"]("AX").description, /largest leaf/);
  assert.match(info["MZIXM048.ECO"]("PSTM").description, /stem/);
  assert.match(info["PTSUB048.CUL"]("G2").description, /leaf area/i);
  assert.match(info["PTSUB048.CUL"]("P2").description, /photoperiods/);
  assert.match(info["PTSUB048.ECO"]("RUE1").description, /tuber/);
  assert.match(info["WHAPS048.ECO"]("RUE1").description, /anthesis/);
  // Every code of the files of sorghum, rice, NWheat, IXIM and potato has its definition.
  for (const name of ["SGCER048.CUL", "SGCER048.ECO", "RICER048.CUL", "WHAPS048.CUL", "WHAPS048.ECO", "MZIXM048.CUL",
    "PTSUB048.CUL", "PTSUB048.ECO"]) {
    for (const code of header(name)) assert.notEqual(info[name](code).unit, "—", name + " " + code);
  }

  // Never a wrong definition: a code without an entry and a model without a table are generic.
  const generic = { description: "Model-specific coefficient", unit: "—" };
  assert.equal(info["WHAPS048.ECO"]("SLAP2").unit, "cm²/g");
  // IXIM reads no TSEN or CDAY cell: its header lists them, and they are not maize's.
  assert.deepEqual(info["MZIXM048.ECO"]("TSEN"), generic);
  assert.notDeepEqual(info["MZCER048.ECO"]("TSEN"), generic);
  // Sweet corn has the columns of maize and CROPSIM wheat has P1 to P8: their own models.
  assert.deepEqual(coefficientInfo("G2", header("MZCER048.CUL"), "CUL", "SWCER"), generic);
  for (const name of ["WHCRP048.CUL", "WHCRP048.ECO", "BACRP048.CUL", "BACRP048.ECO"]) {
    for (const code of header(name)) assert.notDeepEqual(info[name](code), generic, name + " " + code);
  }
  assert.match(info["WHCRP048.CUL"]("P1").description, /CROPSIM phase 1/);
});

test("a model without an ecotype file offers its cultivars only", async () => {
  assert.ok(withoutEcotype.has("RICER") && !withoutEcotype.has("SGCER"));
  const table = { SG: { name: "Sorghum", model: "SGCER" }, RI: { name: "Rice", model: "RICER" } };
  assert.deepEqual(genotypeOptions(table).map(([, value]) => value), ["SG.CUL", "SG.ECO", "RI.CUL"]);
  assert.deepEqual(genotypeOptions().map(([, value]) => value),
    ["WH", "BA", "MZ", "SB", "CN", "SG", "RI", "PT", "WHAPS", "MZIXM", "WHCRP", "BACRP"]
      .flatMap(crop => crop === "RI" ? ["RI.CUL"] : [crop + ".CUL", crop + ".ECO"]));
  const writes = [];
  const workspace = { freePath: name => name, exists: () => false, write: p => writes.push(p) };
  const python = { input: async () => ({ text: "sample" }) };
  const create = extension => newInput({ kind: "cultivar", crop: "RI", extension, workspace, python,
    table, ask: async (_, suggested) => suggested });
  await assert.rejects(create("ECO"), /Rice has no ecotype file/);
  assert.equal(await create("CUL"), "Rice.CUL");
  assert.deepEqual(writes, ["Rice.CUL"]);
});
