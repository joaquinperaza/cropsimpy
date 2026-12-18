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

  // Use the gallery, name dialog and real Python readers/writers for all input forms.
  for (const sample of [
    { kind: "cultivar", path: "Native.CUL", template: "WH.CUL", field: "name", value: "Native wheat" },
    { kind: "cultivar", path: "Native.ECO", template: "SB.ECO", field: "name", value: "Native ecotype" },
    { kind: "soil", path: "Native.SOL", field: "description", value: "Native loam" },
    { kind: "weather", path: "Native.WTH", field: "title", value: "Native station" },
    { kind: "experiment", path: "Native.SBX", template: "SB", field: "description", value: "Native soybean" },
  ]) {
    await evaluate(() => document.querySelector(".activity[data-command=showInputs]").click());
    assert.ok(await evaluate(panelHidden), "Inputs must hide output");
    assert.equal(await evaluate(() => document.querySelectorAll(".input-card").length), 4);
    await evaluate(({ kind, path, template }) => {
      const card = document.querySelector(".input-card." + kind);
      if (template) card.querySelector("select").value = template;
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
  console.log("Native cultivar, soil, weather and experiment forms passed.");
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
  // Exercise the renderer, isolated credential bridge, MCP and native Python.
  // Keep the test offline and confine the dummy key to this temporary profile.
  await evaluate(async () => {
    const vault = window.cropsimpyDesktop.credentials;
    if (await vault.load()) throw new Error("Expected an empty Cropy test profile.");
    const original = window.fetch;
    window.fetch = async (url, options) => {
      if (!String(url).startsWith("https://generativelanguage.googleapis.com/")) return original(url, options);
      const body = JSON.parse(options.body);
      if (options.headers["x-goog-api-key"] !== "smoke-test-value" || !body.tools) throw new Error("Invalid request.");
      const images = body.contents.flatMap(turn => turn.parts).filter(part => part.inlineData);
      if (images.length !== 1 || !images[0].inlineData.data.startsWith("iVBORw0KGgo")) {
        throw new Error("Expected one pasted PNG throughout the tool loop.");
      }
      const last = body.contents.at(-1).parts[0].functionResponse;
      const path = "main.py";
      const content = 'import sys\nprint("agent", sys.implementation.name, 13 * 17)\n';
      let part;
      if (!last) {
        part = { functionCall: { name: "read_file", args: { intent: "edit_active", path } } };
      } else if (last.name === "read_file" && last.response.revision) {
        part = { functionCall: { name: "write_file", args: { path, content, revision: last.response.revision } } };
      } else if (last.name === "write_file" && last.response.path === path) {
        part = { functionCall: { name: "run_file", args: { path } } };
      } else {
        part = { text: last.response.ok ? last.response.output : "Python failed" };
      }
      return Response.json({ candidates: [{ content: { role: "model", parts: [part] } }] });
    };
    document.querySelector("#assistant-toggle").click();
    document.querySelector("#cropy-agent").click();
    const prompt = document.querySelector("#assistant textarea");
    const canvas = document.createElement("canvas");
    canvas.getContext("2d").fillText("13 × 17", 5, 20);
    const png = await new Promise(resolve => canvas.toBlob(resolve));
    const data = new DataTransfer();
    data.items.add(new File([png], "example.png", { type: "image/png" }));
    prompt.dispatchEvent(new ClipboardEvent("paste", { clipboardData: data, cancelable: true }));
    prompt.value = "Replace this example with the calculation in the image and run it.";
    document.querySelector(".chat-compose .input-primary").click();
  });
  await waitFor(() => !document.querySelector(".chat-setup").hidden);
  await evaluate(() => {
    document.querySelector(".chat-setup input").value = "smoke-test-value";
    document.querySelector(".chat-setup .input-primary").click();
  });
  await waitFor(() => !!document.querySelector(".chat-message.assistant") ||
    document.querySelector(".chat-compose .input-primary").textContent === "Send" &&
    document.querySelector(".chat-status").textContent !== "");
  assert.match(await evaluate(() => document.querySelector(".chat-log").textContent), /agent cpython 221/);
  assert.ok(await evaluate(() => !!document.querySelector('.chat-saved button[title="Open main.py"]')));
  assert.match(await evaluate(() => monaco.editor.getModels()
    .find(model => model.uri.path === "/main.py").getValue()), /13 \* 17/);
  const remembered = await evaluate(() => window.cropsimpyDesktop.credentials.load());
  if (remembered) {
    assert.equal(remembered, "smoke-test-value");
    const { app } = require("electron");
    const file = require("node:path").join(app.getPath("userData"), "cropy-key.bin");
    assert.equal(require("node:fs").readFileSync(file).includes(remembered), false);
    console.log("Verified encrypted desktop credential storage.");
  } else {
    assert.match(await evaluate(() => document.querySelector(".chat-storage").textContent), /session only/);
    console.log("Verified session fallback without system key storage.");
  }
  await evaluate(() => document.querySelector('#assistant button[title="Forget key"]').click());
  await waitFor(() => document.querySelector('#assistant button[title="Forget key"]').hidden);
  assert.equal(await evaluate(() => window.cropsimpyDesktop.credentials.load()), "");
  console.log("Desktop smoke test passed.");
};
