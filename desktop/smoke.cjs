// Exercise the actual renderer, preload, IPC and Python worker in an empty test profile.
module.exports = async (contents) => {
  const assert = require("node:assert/strict");
  const evaluate = (fn, arg) =>
    contents.executeJavaScript("(" + fn.toString() + ")(" + JSON.stringify(arg) + ")");
  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  async function waitFor(fn) {
    for (let i = 0; i < 720; ++i) {
      if (await evaluate(fn)) return;
      if (i === 12) console.log(await evaluate(() => [location.href, document.querySelector("#python-status")?.innerText, document.querySelector("#console")?.textContent, !!window.cropsimpyDesktop]));
      await sleep(250);
    }
    throw new Error("Timeout: " + await evaluate(() => document.body.innerText.slice(-1000)));
  }
  await waitFor(() => !!document.querySelector("#app:not(.loading) #python-status.python-ready"));
  assert.equal(await evaluate(() => !!window.cropsimpyDesktop && !document.querySelector('[data-command=shareDrive]')), true);
  const panelHidden = () => !document.querySelector("#panel").getClientRects().length &&
    document.querySelector("#show-panel").hidden && document.querySelector("#show-panel").disabled;
  await evaluate(() => document.querySelector(".activity[data-command=showWelcome]").click());
  assert.ok(await evaluate(panelHidden), "Home must hide output and its controls");

  // Use the gallery, name dialog and real Python readers/writers for all three forms.
  for (const sample of [
    { kind: "soil", path: "Native.SOL", field: "description", value: "Native loam" },
    { kind: "weather", path: "Native.WTH", field: "title", value: "Native station" },
    { kind: "experiment", path: "Native.SBX", field: "description", value: "Native soybean" },
  ]) {
    await evaluate(() => document.querySelector(".activity[data-command=showInputs]").click());
    assert.ok(await evaluate(panelHidden), "Inputs must hide output");
    assert.equal(await evaluate(() => document.querySelectorAll(".input-card").length), 3);
    await evaluate(({ kind, path }) => {
      const card = document.querySelector(".input-card." + kind);
      if (kind === "experiment") card.querySelector("select").value = "SB";
      card.querySelector("button").click();
      document.querySelector("#dialog-input").value = path;
      document.querySelector("#dialog-ok").click();
    }, sample);
    await waitFor(() => !!document.querySelector("#page .input-host .if-form"));
    assert.ok(await evaluate(panelHidden), sample.kind + " form must hide output");
    assert.equal(await evaluate(() => document.querySelector(".input-path").textContent), sample.path);
    await evaluate(({ field, value }) => {
      const input = document.querySelector(".input-host input[name=" + field + "]");
      input.value = value;
      input.dispatchEvent(new Event("input", { bubbles: true }));
      document.querySelector(".input-bar .input-primary").click();
    }, sample);
    await waitFor(() => document.querySelector(".input-status")?.textContent === "Saved");
    await evaluate(() => document.querySelector("#editor-modes .text-mode").click());
    await waitFor(() => !document.querySelector("#editor").hidden &&
      !document.querySelector("#editor-modes").hidden);
    assert.ok(await evaluate(() => !!document.querySelector("#panel").getClientRects().length));
    assert.ok(await evaluate(({ path, value }) => monaco.editor.getModels()
      .find(model => model.uri.path === "/" + path)?.getValue().includes(value), sample));
    await evaluate(() => document.querySelector("#editor-modes .form-mode").click());
    await waitFor(() => !!document.querySelector("#page .input-host .if-form"));
    assert.equal(await evaluate(field =>
      document.querySelector(".input-host input[name=" + field + "]").value, sample.field), sample.value);
  }
  console.log("Native soil, weather and experiment forms passed.");
  await evaluate(() => {
    document.querySelector('#tree [data-path="main.py"]').click();
    document.querySelector("#panel [data-command=togglePanel]").click();
    document.querySelector(".activity[data-command=showWelcome]").click();
  });
  assert.ok(await evaluate(panelHidden));
  await evaluate(() => document.querySelector('#tree [data-path="main.py"]').click());
  assert.ok(await evaluate(() => !document.querySelector("#show-panel").hidden &&
    !document.querySelector("#show-panel").disabled), "Remember the hidden panel in text mode");
  await evaluate(() => document.querySelector("#show-panel").click());
  assert.ok(await evaluate(() => !!document.querySelector("#panel").getClientRects().length));
  await evaluate(() => {
    document.querySelector('#tree [data-path="main.py"]').click();
    const model = monaco.editor.getModels().find(m => m.uri.path === "/main.py");
    model.setValue('import sys\nprint(sys.executable, sys.implementation.name, sys.platform)\n' + model.getValue() + '\nimport sys, matplotlib.pyplot as plt\nfrom pathlib import Path\nassert sys.platform != "emscripten"\nprint("native-ok", sys.version, sys.implementation.name, sys.executable)\nplt.plot([0, 1])\nplt.show()\ndisplay([{"a": 5}])\nPath("proof.txt").write_text("native")\n');
    model.setValue(model.getValue() + [
      'assert "Native loam" in Path("Native.SOL").read_text()',
      'assert "Native station" in Path("Native.WTH").read_text()',
      'assert "Native soybean" in Path("Native.SBX").read_text()',
      'from tqdm import tqdm',
      'print("before progress")',
      'for _ in tqdm(range(5), desc="Progress test", mininterval=0, file=sys.stdout):',
      '    pass',
      'print("after progress")',
    ].join("\n"));
    document.querySelector(".title-actions [data-command=runFile]").click();
  });
  await waitFor(() => document.querySelector('#tree [data-path="proof.txt"]') !== null ||
    document.querySelector("#console").textContent.includes("Traceback"));
  const log = await evaluate(() => document.querySelector("#console").textContent);
  console.log(log);
  assert.match(log, /Grain yield:/);
  assert.match(log, /native-ok 3\.13\./);
  assert.match(log, /1 figure/);
  assert.match(log, /1 table/);
  assert.equal(log.match(/Progress test/g)?.length, 1);
  assert.match(log, /before progress\nProgress test:\s+100%[^\n]*\nafter progress/);
  console.log("Desktop smoke test passed.");
};
