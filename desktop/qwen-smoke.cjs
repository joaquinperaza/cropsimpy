// Explicit opt-in only. Uses an isolated profile and a real SSH-forwarded Gemma 4 service.
module.exports = async contents => {
  const assert = require("node:assert/strict");
  const evaluate = fn => contents.executeJavaScript("(" + fn.toString() + ")()");
  async function until(fn) {
    for (let i = 0; i < 720; i++) {
      if (await evaluate(fn)) return;
      await new Promise(done => setTimeout(done, 500));
    }
    throw new Error("Timed out waiting for native IDE or Gemma 4.");
  }
  await until(() => document.querySelector("#app:not(.loading) #python-status.python-ready") !== null);
  await evaluate(() => {
    document.querySelector("#assistant-toggle").click();
    document.querySelector("#cropy-agent").click();
    document.querySelector("#assistant textarea").value =
      "Use lookup_reference for Weather.from_wth. Create and run clima.py, read data/KSAS8101.WTH with cropsimpy and print the number of days and the Python implementation using sys.implementation.name.";
    document.querySelector(".chat-compose .input-primary").click();
  });
  await until(() => document.querySelector(".chat-compose .input-primary").textContent === "Send" &&
    !!document.querySelector(".chat-message.assistant, .chat-status:not(:empty)"));
  const result = await evaluate(async () => {
    const ws = await (await import("./workspace.js")).Workspace.open();
    return { source: ws.readText("clima.py"), output: document.querySelector("#console").textContent,
      status: document.querySelector(".chat-status").textContent,
      tools: [...document.querySelectorAll(".chat-tool summary")].map(s => s.innerText) };
  });
  console.log(result);
  assert.equal(result.status, "");
  assert.match(result.source, /Weather\.from_wth/);
  assert.match(result.output, /cpython/);
  assert.match(result.output, /(?:^|\D)92(?!\d)/);
  assert.ok(result.tools.some(name => name.includes("Lookup reference")));
  console.log("Gemma 4 and native Python passed.");
};
