import assert from "node:assert/strict";
import test from "node:test";
import { appendOutput } from "./ide/console.js";

function render(...chunks) {
  const span = { textContent: "" };
  for (const text of chunks) appendOutput(span, text);
  return span.textContent;
}

test("a tqdm bar redraws in place and preserves complete log lines", () => {
  const steps = ["Start\n", "\rAjuste   0% | |", "\rAjuste  50% |▌|", "\rAjuste 100% |█|", "\nEnd\n"];
  const expected = "Start\nAjuste 100% |█|\nEnd\n";
  assert.equal(render(...steps), expected);
  assert.equal(render(steps.join("")), expected);
  assert.equal(render(...steps.join("")), expected);
  assert.equal(render("long text\rshort"), "short");
});

test("Windows newlines survive every chunk boundary", () => {
  const text = "start\r\nprogress 1\rprogress 2\r\ndone\r\n";
  for (let i = 0; i <= text.length; i++) {
    assert.equal(render(text.slice(0, i), "", text.slice(i)), "start\nprogress 2\ndone\n");
  }
});

test("a pending return stays on the same span and leaves the last frame visible", () => {
  const span = { textContent: "" };
  appendOutput(span, "log\nbar\r");
  assert.equal(span.textContent, "log\nbar");
  assert.equal(render("other stream\n"), "other stream\n");
  appendOutput(span, "done\n");
  assert.equal(span.textContent, "log\ndone\n");
});

test("many updates keep just the latest bar for each stage", () => {
  const span = { textContent: "Nuola\n" };
  for (const stage of ["Ajuste", "Sensibilidad"]) {
    for (let n = 0; n <= 1000; n++) appendOutput(span, `\r${stage} ${n}/1000`);
    appendOutput(span, "\n");
  }
  assert.equal(span.textContent, "Nuola\nAjuste 1000/1000\nSensibilidad 1000/1000\n");
});
