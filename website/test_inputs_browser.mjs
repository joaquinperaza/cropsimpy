// Offline integration. Run with Playwright and a built _runtime directory.
// BROWSER_CHANNEL=chrome node website/test_inputs_browser.mjs path/to/_runtime
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { dirname, extname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const site = dirname(fileURLToPath(import.meta.url));
const runtime = resolve(process.argv[2]);
const origin = "https://ide.test";
const errors = [];
const calls = [];
let failAll = false;
let preview = false;
const attempted = [];
const types = {
  ".js": "text/javascript", ".mjs": "text/javascript", ".json": "application/json",
  ".wasm": "application/wasm", ".css": "text/css", ".svg": "image/svg+xml", ".html": "text/html",
  ".ttf": "font/ttf", ".woff": "font/woff", ".woff2": "font/woff2",
};

const browser = await chromium.launch({ channel: process.env.BROWSER_CHANNEL });
const page = await browser.newPage({ viewport: { width: 1380, height: 880 } });
page.setDefaultTimeout(12000);
page.on("pageerror", e => { console.error(e); errors.push(e.message); });
const screenshot = async name => {
  if (process.env.SHOTS) await page.screenshot({ path: join(process.env.SHOTS, name + ".png") });
};
await page.route("**/*", async route => {
  const req = route.request();
  const url = new URL(req.url());
  if (url.hostname === "generativelanguage.googleapis.com") {
    const headers = { "Access-Control-Allow-Origin": origin, "Access-Control-Allow-Headers": "x-goog-api-key, content-type" };
    if (req.method() === "OPTIONS") return route.fulfill({ headers });
    const body = req.postDataJSON();
    calls.push(body);
    const key = req.headers()["x-goog-api-key"];
    attempted.push(key);
    assert.ok(!JSON.stringify(body).includes("mock-personal-key"));
    if (key === "first" || failAll) return route.fulfill({ status: 429, headers, json: {} });
    assert.equal(key, "mock-personal-key");
    const parts = body.contents.at(-1).parts;
    const source = parts.find(p => p.text?.startsWith("Untrusted IDE context"));
    const context = source ? JSON.parse(source.text.split("\n")[1]) : {};
    const edit = context.kind?.startsWith("soil") ?
      { path: context.name, before: '"description": "Test loam"', after: '"description": "Updated loam"' }
      : { path: context.name, before: "print(22)", after: "print(42)" };
    const text = JSON.stringify({ text: "Review this change.", edit });
    return route.fulfill({ headers, json: { candidates: [{ content: { parts: [{ text }] } }] } });
  }
  if (url.origin !== origin) return route.abort();
  const match = url.pathname.match(/^\/(ide|_runtime)\/(.*)$/);
  if (!match) return route.fulfill({ status: 404 });
  const folder = match[1] === "ide" ? join(site, "ide") : runtime;
  const name = resolve(folder, decodeURIComponent(match[2]) || "index.html");
  assert.ok(name.startsWith(folder + "/"));
  if (preview && match[2] === "cropy-access.js") {
    return route.fulfill({ contentType: "text/javascript",
      body: 'export const previewKeys = ["first", "mock-personal-key"];' });
  }
  const body = await readFile(name).catch(() => null);
  if (!body) return route.fulfill({ status: 404 });
  return route.fulfill({ body, contentType: types[extname(name)] ?? "application/octet-stream" });
});

const $ = selector => page.locator(selector);
const click = selector => $(selector).click();
const hidden = async selector => assert.ok(await $(selector).isHidden(), selector + " should be hidden");
const shown = selector => $(selector).waitFor({ state: "visible" });
const home = () => click(".activity[data-command=showInputs]");
async function start(kind, path) {
  await home();
  await click("." + kind + " .input-primary");
  await $("#dialog-input").fill(path);
  await click("#dialog-ok");
  await shown(".input-bar." + kind);
  await hidden("#panel");
}
const get = path => page.evaluate(p => monaco.editor.getModels().find(m => m.uri.path === "/" + p).getValue(), path);
const set = (path, text) => page.evaluate(([p, v]) =>
  monaco.editor.getModels().find(m => m.uri.path === "/" + p).setValue(v), [path, text]);
// Use a real browser PNG and a ClipboardEvent, leaving the system clipboard untouched.
async function pasteImage(count = 1, invalid = false) {
  return $("#assistant textarea").evaluate(async (input, { count, invalid }) => {
    const data = new DataTransfer();
    data.setData("text/plain", count ? "alternate clipboard text" : "plain text");
    if (count) {
      const canvas = document.createElement("canvas");
      canvas.width = 2400;
      canvas.height = 1200;
      const ctx = canvas.getContext("2d");
      ctx.fillStyle = "#22734f";
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.fillStyle = "white";
      ctx.font = "bold 160px sans-serif";
      ctx.fillText("Rainfall (mm)", 80, 220);
      const png = invalid ? new Blob(["invalid"]) : await new Promise(resolve => canvas.toBlob(resolve));
      for (let i = 0; i < count; i++) {
        data.items.add(new File([png], "private-name-" + i + ".png", { type: "image/png" }));
      }
    }
    return input.dispatchEvent(new ClipboardEvent("paste", { bubbles: true, cancelable: true, clipboardData: data }));
  }, { count, invalid });
}
const send = async text => {
  await $("#assistant textarea").fill(text);
  await click(".chat-compose .input-primary");
  await shown(".chat-proposal .input-primary");
};
try {
  await page.goto(origin + "/ide/");
  await page.locator("#app:not(.loading) #python-status.python-ready").waitFor({ timeout: 60000 });
  await hidden("#panel");
  await click('#tree [data-path="main.py"]');
  await shown("#panel");
  await click("#panel [data-command=togglePanel]");
  await home();
  await hidden("#panel");
  await screenshot("inputs");
  await click('.tab[title="main.py"]');
  await hidden("#panel");
  await click("#show-panel");
  await shown("#panel");
  await start("soil", "Test.SOL");
  await $(".input-host [aria-label=Description]").first().fill("Test loam");
  await click(".input-bar .input-primary");
  await page.getByText("Saved", { exact: true }).waitFor();
  assert.equal((await $("#assistant-toggle").innerText()).trim(), "Cropy");
  await click("#assistant-toggle");
  await shown(".chat-intro strong");
  assert.match(await $(".chat-intro strong").innerText(), /Cropy, the cropsimpy assistant/);
  await page.setViewportSize({ width: 1079, height: 636 });
  await hidden("#cropy-info");
  const compact = await $("#assistant").evaluate(panel => ({
    log: panel.querySelector(".chat-log").clientHeight,
    panel: panel.clientHeight,
    overflow: panel.scrollWidth > panel.clientWidth || panel.scrollHeight > panel.clientHeight,
  }));
  assert.ok(compact.log >= compact.panel * .6, JSON.stringify(compact));
  assert.equal(compact.overflow, false);
  assert.doesNotMatch(await $("#assistant").innerText(), /Gemma|30 days|Google may review/);
  await screenshot("compact-chat");
  await click("#cropy-info-toggle");
  await shown("#cropy-info");
  assert.equal(await $("#cropy-info-toggle").getAttribute("aria-expanded"), "true");
  assert.match(await $("#cropy-info").innerText(), /Agent can edit files/);
  await page.keyboard.press("Escape");
  await hidden("#cropy-info");
  await shown("#assistant");
  assert.equal(await $("#cropy-info-toggle").getAttribute("aria-expanded"), "false");
  await page.setViewportSize({ width: 1380, height: 880 });
  await click(".chat-source:not(.chat-mode) input");
  await hidden(".chat-setup");
  await $("#assistant textarea").fill("Update the description");
  await click(".chat-compose .input-primary");
  await shown(".chat-setup input[type=password]");
  assert.equal(await $("#assistant textarea").inputValue(), "Update the description");
  assert.equal(calls.length, 0);
  await $(".chat-setup input[type=password]").evaluate(node => {
    const clipboardData = new DataTransfer();
    clipboardData.setData("text/plain", "first\nmock-personal-key");
    node.dispatchEvent(new ClipboardEvent("paste", { clipboardData, cancelable: true }));
  });
  await click(".chat-setup .input-primary");
  await shown(".chat-proposal .input-primary");
  assert.equal(calls.length, 2);
  await hidden(".chat-setup");
  assert.ok((await get("Test.SOL")).includes("Test loam"));
  await screenshot("soil-chat");
  await click(".chat-proposal .input-primary");
  await page.getByText(/Applied to draft/).waitFor();
  await click("#assistant-toggle");
  await click(".text-mode");
  await shown("#panel");
  const soil = await get("Test.SOL");
  assert.match(soil, /Updated loam/);
  await set("Test.SOL", "this is invalid");
  await page.waitForTimeout(700);
  await hidden("#editor-modes");
  await set("Test.SOL", soil);
  await click(".form-mode");
  await hidden("#panel");
  await start("weather", "Test.WTH");
  await $(".input-host [aria-label='Station name']").fill("River station");
  await screenshot("weather");
  await click(".text-mode");
  await shown("#panel");
  assert.match(await get("Test.WTH"), /River station/);
  await start("weather", "Import.WTH");
  await click(".if-more:has(.if-import) > summary");
  const importer = $(".if-more:has(.if-import)");
  await importer.locator("input[type=file]").setInputFiles({
    name: "estacion.csv", mimeType: "text/csv", buffer: Buffer.from(
      "Notas de la estación\nFecha;Máxima;Mínima;Lluvia (in);Rad. Solar (W/m²);Lote\n"
      + "30/01/2024;86,0;50,0;1,0;250;7\n31/01/2024;95,0;59,0;0,0;300;7\n01/02/2024;95,0;;0,5;300;7\n"),
  });
  const setting = label => importer.getByLabel(label, { exact: true });
  await shown(".if-preview");
  assert.equal(await setting("Date format of Fecha").inputValue(), "DD/MM/YYYY");
  assert.equal(await setting("Unit of Máxima").inputValue(), "°F");
  await setting("Variable of Lote").selectOption("rhum");
  await setting("Unit of Lote").selectOption("fraction (0–1)");
  await importer.getByText(/not possible in fraction/).waitFor();
  await setting("Variable of Lote").selectOption("");
  assert.match(await $(".if-preview tbody tr").first().innerText(), /2024-01-30\s+21\.6\s+30\s+10\s+25\.4/);
  await screenshot("weather-import");
  await importer.getByRole("button", { name: "Import 3 days" }).click();
  await click(".text-mode");
  await shown("#panel");
  assert.match(await get("Import.WTH"), /^24030 +21\.6 +30\.0 +10\.0 +25\.4\n24031.*\n24032 +25\.92 +35\.0 +-99 +12\.7\n$/m);
  await click(".form-mode");
  // Pasted rows with fewer variables update the days that are there and add the rest.
  await click(".if-more:has(.if-import) > summary");
  await setting("Paste weather rows").fill("date\ttmin °C\n2024-02-01\t12\n2024-02-02\t13");
  await importer.getByRole("button", { name: "Read pasted rows" }).click();
  await importer.getByText("1 new, 1 updated", { exact: false }).waitFor();
  await importer.getByRole("button", { name: "Import 2 days" }).click();
  await click(".text-mode");
  await shown("#panel");
  assert.match(await get("Import.WTH"), /24032 +25\.92 +35\.0 +12\.0 +12\.7\n24033 +-99 +-99 +13\.0 +-99\n/);
  // Values that could change a thousandfold or twice: each is checked in the saved file.
  const paste = async rows => {
    await click(".form-mode");
    await click(".if-more:has(.if-import) > summary");
    await setting("Paste weather rows").fill(rows);
    await importer.getByRole("button", { name: "Read pasted rows" }).click();
  };
  const press = name => importer.getByRole("button", { name, exact: true }).click();
  const saved = async expected => {
    await press("Replace all days");
    await importer.getByRole("button", { name: /^Import \d/ }).click();
    await click(".text-mode");
    await shown("#panel");
    assert.match(await get("Import.WTH"), expected);
  };
  const names = "Date,Srad (MJ/m²),Tmax (°C),Tmin (°C),Rain ";
  await paste(names + "(kg/m^2)\n2024-01-01,21,29,16,1");
  await saved(/RAIN\n24001 +21\.0 +29\.0 +16\.0 +1\.0\n$/);
  await paste(names + '(mm)\n2024-01-01,21,29,16,"0,125"');
  await saved(/\n24001 +21\.0 +29\.0 +16\.0 +0\.13\n$/);
  await paste(names + '(mm)\n2024-01-01,21,29,16,"1,250"');
  await importer.getByText(/Choose the decimal sign/).waitFor();
  assert.equal(await importer.getByRole("button", { name: /^Import \d/ }).count(), 0);
  await setting("Decimal sign").selectOption(",");
  await saved(/\n24001 +21\.0 +29\.0 +16\.0 +1\.25\n$/);
  await paste(names + "(mm)\n2024-01-01,21,29,16,3\n2024-01-01,21,29,16,3");
  await importer.getByText(/several rows and no time/).waitFor();
  await screenshot("weather-import-repeated");
  assert.equal(await importer.getByRole("button", { name: /^Import \d/ }).count(), 0);
  await press("Keep the first row");
  await saved(/\n24001 +21\.0 +29\.0 +16\.0 +3\.0\n$/);
  await paste("Date,Srad (W/m²),Air temperature (°C),Rain (mm)\n2024-01-01 10:00,800,18,0\n2024-01-01 11:00,900,20,0");
  await importer.getByText(/without readings for the 24 hours/).waitFor();
  await saved(/\n24001 +-99 +20\.0 +18\.0 +0\.0\n$/);
  await paste("Date;Rain (mm)\n2024_01_05;4");
  await setting("Variable of Date").selectOption("date");
  await setting("Date format of Date").selectOption({ label: "Other format…" });
  const format = setting("Custom date format of Date");
  await format.fill("YYYY_[");
  await importer.getByText(/Choose the format of the dates/).waitFor();
  assert.equal(await importer.getByRole("button", { name: /^Import \d/ }).count(), 0);
  await format.fill("YYYY_MM_DD");
  await saved(/\n24005 +-99 +-99 +-99 +4\.0\n$/);
  await home();
  await $(".input-card.experiment select").selectOption("SB");
  await click(".experiment .input-primary");
  await $("#dialog-input").fill("Test.SBX");
  await click("#dialog-ok");
  await shown(".input-bar.experiment");
  await screenshot("experiment");
  await $(".input-host [aria-label=Description]").first().fill("Soybean experiment");
  await click(".text-mode");
  await shown("#panel");
  assert.match(await get("Test.SBX"), /Soybean experiment/);
  await home();
  const sample = $(".input-card.cultivar select");
  await sample.selectOption("WH.CUL");
  await click(".input-card.cultivar .input-primary");
  assert.equal(await $("#dialog-input").inputValue(), "Wheat.CUL");
  await click("#dialog-ok");
  await shown(".input-bar.cultivar");
  await hidden("#panel");
  const original = await get("Wheat.CUL");
  const gene = name => $('.if-genes input[name="' + name + '"]');
  const picker = $('.input-host select[aria-label="Cultivar"]');
  const reference = $('.input-host select[aria-label="Compare with"]');
  assert.equal(await $(".input-host input[name=id]").inputValue(), "IB1500");
  assert.match(await gene("G2").getAttribute("aria-label"), /mg\/kernel/);
  await reference.selectOption({ label: "IB0488 · NEWTON" });
  assert.equal(await $(".if-genes .if-different").count(), 7);
  await screenshot("cultivar-compare");
  await click(".input-host .if-add");
  assert.equal(await $(".input-host input[name=id]").inputValue(), "CP0001");
  assert.equal(await $(".if-genes .if-different").count(), 0);
  await $(".input-host input[name=name]").fill("New spring wheat");
  await gene("PHINT").fill("91");
  assert.equal(await $(".if-different .if-delta").innerText(), "+5");
  await screenshot("cultivar-copy");
  await page.setViewportSize({ width: 390, height: 775 });
  await click('[data-view="explorer"]');
  await hidden("#sidebar");
  assert.ok(await $(".if-genes").evaluate(table => table.scrollWidth <= table.parentElement.clientWidth));
  await screenshot("cultivar-mobile");
  await click('[data-view="explorer"]');
  await page.setViewportSize({ width: 1380, height: 880 });
  await click(".input-bar .input-primary");
  await page.getByText("Saved", { exact: true }).waitFor();
  await gene("PHINT").fill("92");
  await click(".text-mode");
  await shown("#panel");
  const updated = await get("Wheat.CUL");
  assert.match(updated, /^CP0001 New spring wheat.*\s92\s*$/m);
  assert.equal(updated.replace(/^CP0001[^\r\n]*\r?\n/m, ""), original);
  await click(".form-mode");
  await picker.selectOption({ label: "CP0001 · New spring wheat" });
  assert.equal(await gene("PHINT").inputValue(), "92");
  await home();
  await sample.selectOption("SB.ECO");
  await click(".input-card.cultivar .input-primary");
  await click("#dialog-ok");
  await shown(".input-bar.cultivar");
  await shown(".input-host select[aria-label=Ecotype]");
  await $(".if-filter input").fill("indete");
  const ecotypes = $(".input-host select[aria-label=Ecotype]");
  assert.equal(await ecotypes.locator("option").count(), 2);
  await ecotypes.selectOption({ label: "INDETE · INDETERMINATE" });
  await ecotypes.selectOption({ label: "DETERM · DETERMINATE TYPE" });
  assert.equal(await gene("XFPHT").inputValue(), "");
  await gene("PL-EM").fill("2.8");
  await click(".text-mode");
  await shown("#panel");
  const ecoText = await get("Soybean.ECO");
  assert.match(ecoText, /^DETERM .*\s2\.8 /m);
  await set("Soybean.ECO", "invalid");
  await page.waitForTimeout(600);
  await hidden("#editor-modes");
  await set("Soybean.ECO", ecoText);
  await click(".form-mode");
  assert.equal(await gene("PL-EM").inputValue(), "2.8");
  await start("weather", "Station.json");
  await click(".text-mode");
  await shown("#panel");
  assert.ok(JSON.parse(await get("Station.json")).days.length);
  await click(".form-mode");
  await shown(".input-bar.weather");
  await click('.tab[title="main.py"]');
  await set("main.py", "print(22)");
  await hidden("#editor-modes");
  await $("#upload-input").setInputFiles({
    name: "large.csv", mimeType: "text/csv", buffer: Buffer.from("a,b\n" + "1,2\n".repeat(50000) + "secret-tail"),
  });
  await click('.tab[title="main.py"]');
  await click("#assistant-toggle");
  await click(".chat-source:not(.chat-mode) input");
  await $("#assistant select").selectOption({ label: "large.csv" });
  const beforePaste = calls.length;
  await $("#assistant textarea").fill("Replace 22 with 42");
  assert.equal(await pasteImage(0), true);
  assert.equal(await pasteImage(2), false);
  await $(".chat-draft img").nth(1).waitFor();
  assert.equal(await $("#assistant textarea").inputValue(), "Replace 22 with 42");
  assert.equal(calls.length, beforePaste);
  await $(".chat-image button").first().click();
  assert.equal(await $(".chat-draft img").count(), 1);
  await screenshot("cropy-paste");
  await send("Replace 22 with 42");
  const pictureParts = calls.at(-1).contents.at(-1).parts;
  assert.equal(pictureParts.filter(p => p.inlineData).length, 1);
  const photo = pictureParts[0].inlineData;
  assert.equal(photo.mimeType, "image/png");
  const png = Buffer.from(photo.data, "base64");
  assert.equal(png.readUInt32BE(16), 1920);
  assert.equal(png.readUInt32BE(20), 960);
  assert.ok(!JSON.stringify(calls.at(-1)).includes("private-name"));
  assert.equal(await $(".chat-draft img").count(), 0);
  assert.equal(await $(".chat-message.user img").count(), 1);
  assert.ok(!JSON.stringify(calls.at(-1)).includes("secret-tail"));
  assert.ok(JSON.stringify(calls.at(-1)).includes("large.csv"));
  assert.equal(await get("main.py"), "print(22)");
  await click(".chat-proposal .input-primary");
  assert.equal(await get("main.py"), "print(42)");
  await set("main.py", "print(22)");
  await send("Edit it again");
  assert.ok(!JSON.stringify(calls.at(-1)).includes("inlineData"));
  await set("main.py", "print(23)");
  await click(".chat-proposal .input-primary");
  assert.equal(await get("main.py"), "print(23)");
  await click("#assistant-toggle");
  await home();
  await page.setViewportSize({ width: 390, height: 775 });
  await home();
  await screenshot("inputs-mobile");
  await page.setViewportSize({ width: 1260, height: 810 });
  await click("#assistant-toggle");
  await hidden(".chat-setup");
  failAll = true;
  await $("#assistant textarea").fill("Who are you?");
  await click(".chat-compose .input-primary");
  await shown(".chat-setup input[type=password]");
  assert.equal(await $("#assistant textarea").inputValue(), "Who are you?");
  assert.equal(await page.evaluate(() => JSON.stringify(localStorage).includes("mock-personal-key")), false);
  await page.reload();
  await shown("#app:not(.loading)");
  await click("#assistant-toggle");
  await hidden(".chat-setup");
  await screenshot("cropy-direct");
  await $("#assistant textarea").fill("Who are you?");
  await click(".chat-compose .input-primary");
  await shown(".chat-setup input[type=password]");
  assert.equal(await $(".chat-setup input[type=password]").inputValue(), "");
  await screenshot("cropy-prompt");

  // The browser remembers a working key automatically. Check real requests across reloads,
  // without looking inside or depending on the implementation of the credential store.
  failAll = false;
  await $(".chat-setup input[type=password]").fill("mock-personal-key");
  await click(".chat-setup .input-primary");
  await shown(".chat-message.assistant");
  assert.equal(await page.evaluate(() => JSON.stringify(localStorage).includes("mock-personal-key")), false);
  await page.reload();
  await shown("#app:not(.loading)");
  await click("#assistant-toggle");
  const beforeRemembered = calls.length;
  await $("#assistant textarea").fill("What would you recommend?");
  await click(".chat-compose .input-primary");
  await shown(".chat-message.assistant");
  assert.equal(calls.length, beforeRemembered + 1);
  await hidden(".chat-setup");
  assert.equal(await page.evaluate(() => JSON.stringify(localStorage).includes("mock-personal-key")), false);
  const beforeImages = calls.length;
  await pasteImage(1, true);
  await shown(".chat-image-error");
  await click(".chat-compose .input-primary");
  await shown(".chat-image-note");
  assert.equal(calls.length, beforeImages);
  await click(".chat-image button");
  await pasteImage(4);
  await $(".chat-draft img").nth(2).waitFor();
  assert.equal(await $(".chat-draft img").count(), 3);
  await shown(".chat-image-note");
  await click('#assistant button[title="New chat"]');
  assert.equal(await $(".chat-images img").count(), 0);
  await click("#cropy-agent");
  await pasteImage();
  await $("#assistant textarea").press("Enter");
  await shown(".chat-message.assistant");
  assert.equal(calls.length, beforeImages + 1);
  assert.equal(calls.at(-1).tools, undefined);
  assert.equal(calls.at(-1).contents.at(-1).parts[0].inlineData.mimeType, "image/png");
  assert.ok(!await page.evaluate(() => JSON.stringify(localStorage).includes("iVBORw0KGgo")));
  await click('#assistant button[title="Forget key"]');
  await $('#assistant button[title="Forget key"]').waitFor({ state: "hidden" });
  await page.reload();
  await shown("#app:not(.loading)");
  await click("#assistant-toggle");
  await $("#assistant textarea").fill("Who are you?");
  await click(".chat-compose .input-primary");
  await shown(".chat-setup input[type=password]");
  assert.equal(await $(".chat-setup input[type=password]").inputValue(), "");
  assert.equal(calls.length, beforeImages + 1);
  assert.deepEqual(errors, []);
  // No personal key is left. The public preview should require no interaction.
  preview = true;
  failAll = false;
  await page.reload();
  await shown("#app:not(.loading)");
  await click("#assistant-toggle");
  attempted.length = 0;
  await $("#assistant textarea").fill("Check the weather");
  await click(".chat-compose .input-primary");
  await shown(".chat-message.assistant");
  await hidden(".chat-setup");
  await hidden('#assistant button[title="Forget key"]');
  assert.deepEqual(attempted, ["first", "mock-personal-key"]);
  failAll = true;
  await pasteImage();
  await $("#assistant textarea").fill("Check my inputs");
  await click(".chat-compose .input-primary");
  await shown(".chat-setup input[type=password]");
  assert.equal(await $("#assistant textarea").inputValue(), "Check my inputs");
  assert.equal(await $(".chat-draft img").count(), 1);
  assert.deepEqual(calls.at(-1).contents.at(-1).parts[0].inlineData, photo);
  console.log("Image paste, resize, removal, validation, image-only chat, retry and context isolation passed.");
  assert.deepEqual(attempted, ["first", "mock-personal-key", "mock-personal-key"]);
  assert.deepEqual(errors, []);
  console.log("Preview access, cooldown and personal fallback passed.");
  console.log("Visual inputs, panel preferences, direct Cropy, key retention and removal, 429 rotation, edit previews, stale edits and bounded CSV passed.");
} catch (error) {
  console.error((await page.locator("body").innerText()).slice(-1100));
  await screenshot("inputs-failure");
  throw error;
} finally {
  await browser.close();
}
