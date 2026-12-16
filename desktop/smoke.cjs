// Exercise the actual renderer, preload, IPC and Python worker in an empty test profile.
module.exports = async (contents) => {
  const assert = require("node:assert/strict");
  const evaluate = (fn) => contents.executeJavaScript("(" + fn.toString() + ")()");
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
  await evaluate(() => {
    document.querySelector('#tree [data-path="main.py"]').click();
    const model = monaco.editor.getModels().find(m => m.uri.path === "/main.py");
    model.setValue('import sys\nprint(sys.executable, sys.implementation.name, sys.platform)\n' + model.getValue() + '\nimport sys, matplotlib.pyplot as plt\nfrom pathlib import Path\nassert sys.platform != "emscripten"\nprint("native-ok", sys.version, sys.implementation.name, sys.executable)\nplt.plot([0, 1])\nplt.show()\ndisplay([{"a": 5}])\nPath("proof.txt").write_text("native")\n');
    model.setValue(model.getValue() + [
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
