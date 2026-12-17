// Opt in with BROWSER_CHANNEL=chrome node website/test_qwen_browser.mjs chat image wheat csv
// Add --large for ~300 MB. Requires Playwright and the running SSH-only preview.
import assert from "node:assert/strict";
import { mkdtemp, open, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";

const origin = "http://127.0.0.1:18765";
const endpoint = "http://127.0.0.1:18766/v1/chat";
const questions = {
  stop: "Explicá en detalle el significado de cada campo de los archivos DSSAT de clima, suelos, genotipos y manejo.",
  chat: "¿Existe Weather.from_json en la versión que tengo? Mostrame la llamada y el import, y cómo guardo un WTH.",
  image: "Leé de la captura el código de parcela y el nombre del archivo de clima. Mirá ese archivo en el workspace y decime la primera fecha y la temperatura máxima para esa fecha. Verificá con lookup_reference cómo se carga un Weather desde JSON.",
  wheat: "Quiero una simulación de trigo con el tratamiento 3 del ejemplo KSAS8101. Guardá un script nuevo en trigo.py, ejecutalo y decime el rendimiento en kg/ha verificado.",
  csv: "Pasame el CSV vinculado a WTH y JSON de cropsimpy en salida/, un archivo por estación y año para cada formato. Son datos horarios, ordenados por estación, fecha y hora local fija. Las unidades están en los encabezados. Escribí convertir.py, ejecutalo y decime cuántos archivos y días quedaron.",
};
const modes = process.argv.slice(2).filter(arg => arg !== "--large");
const stations = process.argv.includes("--large") ? 219 : 7;

// Fixed local time, one reading per hour. Write one station at a time.
async function createFixture(file) {
  const rows = [];
  for (let d = 0; d < 731; d++) {
    const date = new Date(Date.UTC(2023, 0, d + 1)).toISOString().slice(0, 10).split("-").reverse().join("/");
    for (let h = 0; h < 24; h++) {
      const temp = 41 + 1.8 * (d % 6) + 3 * Math.min(h, 24 - h);
      const rain = d % 9 === 1 && h < 2 ? 0.05 : 0;
      const rad = h >= 6 && h < 18 ? 300 + 25 * (d % 5) : 0;
      rows.push(["XXXX", "-34.000", "-57.000", 50, date, String(h).padStart(2, "0") + ":00",
        temp.toFixed(1), rain.toFixed(2), rad.toFixed(1), 55 + h, "1013.1", "14.0", 120, "OK"].join(";"));
    }
  }
  const template = rows.join("\n").replaceAll(".", ",") + "\n";
  const handle = await open(file, "wx");
  try {
    await handle.writeFile("estacion;latitud_deg;longitud_deg;altitud_m;fecha_local_DD_MM_AAAA;hora_inicio;temperatura_F;lluvia_intervalo_in;radiacion_media_W_m2;humedad_pct;presion_hPa;viento_km_h;dir_viento_deg;calidad\n");
    for (let s = 1; s <= stations; s++) {
      await handle.writeFile(template.replaceAll("XXXX", "S" + String(s).padStart(3, "0")));
    }
    console.log("Synthetic CSV bytes", (await handle.stat()).size);
  } finally { await handle.close(); }
}

async function pasteImage() {
  const canvas = document.createElement("canvas");
  canvas.width = 600;
  canvas.height = 140;
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "white";
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.fillStyle = "#173021";
  ctx.font = "bold 32px sans-serif";
  ctx.fillText("Parcela 75381", 25, 55);
  ctx.fillText("data/UYLE6601.WTH", 25, 104);
  const data = new DataTransfer();
  data.items.add(new File([await new Promise(done => canvas.toBlob(done))], "demo.png", { type: "image/png" }));
  document.querySelector("#assistant textarea").dispatchEvent(new ClipboardEvent("paste",
    { clipboardData: data, bubbles: true, cancelable: true }));
}

// Check persisted files in the browser using independent daily values, without
// transferring the entire output to the test process or asking Cropy to grade it.
async function verifyCsv(count) {
  const ws = await (await import("./workspace.js")).Workspace.open();
  if (ws.files().some(p => p.startsWith("linked/"))) throw Error("Source persisted in IndexedDB");
  if (ws.files().filter(p => p.startsWith("salida/")).length !== 4 * count) throw Error("Output count");
  for (let station = 1; station <= count; station++) {
    const code = "S" + String(station).padStart(3, "0");
    for (const year of [2023, 2024]) {
      const stem = "salida/" + code + String(year).slice(-2) + "01";
      const data = JSON.parse(ws.readText(stem + ".json"));
      const lines = ws.readText(stem + ".WTH").trim().split(/\r?\n/);
      const header = lines.findIndex(line => line.startsWith("@DATE"));
      const rows = lines.slice(header + 1);
      const expected = year === 2023 ? 365 : 366;
      if (data.insi !== code || data.lat !== -34 || data.long !== -57 || data.elev !== 50 ||
          !lines[header - 1]?.trim().startsWith(code) || data.days.length !== expected ||
          rows.length !== expected) throw Error("Station or calendar mismatch " + stem);
      for (const [i, day] of data.days.entries()) {
        const d = (year === 2023 ? 0 : 365) + i;
        const date = new Date(Date.UTC(year, 0, i + 1)).toISOString().slice(0, 10);
        const expectedValues = [12.96 + 1.08 * (d % 5), 25 + d % 6, 5 + d % 6, d % 9 === 1 ? 2.54 : 0];
        const [stamp, ...values] = rows[i].trim().split(/\s+/).map(Number);
        const daily = [day.srad, day.tmax, day.tmin, day.rain];
        if (day.date !== date || stamp !== (year % 100) * 1000 + i + 1 ||
            expectedValues.some((v, j) => !Number.isFinite(daily[j]) || !Number.isFinite(values[j]) ||
              Math.abs(daily[j] - v) > 1e-6 || Math.abs(values[j] - v) > 1e-6)) {
          throw Error("Weather mismatch " + stem + " " + date);
        }
      }
    }
  }
  return count * 731;
}

async function check(browser, mode, directory) {
  const page = await browser.newPage({ viewport: { width: 1500, height: 940 }, locale: "es-UY", serviceWorkers: "block" });
  const results = [];
  let bytes = 0, images = 0, calls = 0;
  const start = Date.now();
  try {
    await page.route("**/*", route => {
      const req = route.request();
      const url = new URL(req.url());
      if (url.href === endpoint && req.method() === "POST") {
        const body = req.postDataJSON();
        const size = req.postDataBuffer().length;
        if (size > 100000 && !body.images?.length) return route.abort();
        bytes = Math.max(bytes, size);
        images += body.images?.length ?? 0;
        calls++;
        for (const result of body.results ?? []) {
          results.push(result);
          console.log(mode, result.name, result.response.ok !== false ? "ok" : "failed");
        }
      } else if (url.href !== endpoint && url.origin !== origin && !["blob:", "data:"].includes(url.protocol)) {
        return route.abort();
      }
      return route.continue();
    });
    const $ = selector => page.locator(selector);
    await page.goto(origin + "/ide/");
    await $("#app:not(.loading) #python-status.python-ready").waitFor({ timeout: 70000 });
    if (mode === "csv") {
      const file = join(directory, "observaciones.csv");
      await createFixture(file);
      await $("#upload-input").setInputFiles(file);
      await $('#tree [data-path="linked/observaciones.csv"]').waitFor({ state: "attached" });
    }
    await $("#assistant-toggle").click();
    const panel = await $("#assistant").innerText();
    assert.match(panel, /Cropy/);
    assert.doesNotMatch(panel, /Gemma|Qwen|GPU|26B A4B|Google may review/);
    const info = $("#cropy-info");
    assert.ok(await info.isHidden());
    await $("#cropy-info-toggle").click();
    assert.ok(await info.isVisible());
    await $("#cropy-info-toggle").click();
    assert.ok(await info.isHidden());
    if (!["chat", "stop"].includes(mode)) await $("#cropy-agent").check();
    await $("#assistant textarea").fill(questions[mode]);
    if (mode === "image") await page.evaluate(pasteImage);
    await $(".chat-compose .input-primary").click();
    if (mode === "stop") {
      const state = async () => (await (await fetch(new URL("/health", endpoint))).json()).state;
      for (let i = 0; i < 100 && await state() !== "busy"; i++) await page.waitForTimeout(100);
      await page.waitForTimeout(1100);
      assert.equal(await state(), "busy");
      await $(".chat-compose .input-primary").click();
      await page.waitForFunction(() => document.querySelector(".chat-status").textContent === "Request stopped.");
      const idle = new Set(["ready", "cold"]);
      for (let i = 0; i < 100 && !idle.has(await state()); i++) await page.waitForTimeout(100);
      assert.ok(idle.has(await state()), "Cropy is available after cancellation");
      console.log("Stop cancelled the active Cropy request.");
      return;
    }
    await page.waitForFunction(() => document.querySelector(".chat-compose .input-primary").textContent === "Send" &&
      document.querySelector(".chat-message.assistant, .chat-status:not(:empty)") !== null, null, { timeout: 620000 });
    assert.equal(await $(".chat-status").innerText(), "");
    const answer = (await $(".chat-message.assistant").allInnerTexts()).join("\n");
    assert.ok(calls && answer);
    assert.equal(images, mode === "image" ? 1 : 0);
    if (mode === "chat") {
      assert.match(answer, /Weather\.from_json/);
      assert.match(answer, /\.to_wth/);
      assert.equal(results.length, 0);
    } else if (mode === "image") {
      assert.match(answer, /75381/);
      assert.match(answer, /29[.,]7/);
      assert.ok(results.some(r => r.name === "read_file" && r.response.path === "data/UYLE6601.WTH"));
      assert.ok(results.some(r => r.name === "lookup_reference" && r.response.results?.some(x => x.name === "Weather.from_json")));
    } else {
      const script = mode === "csv" ? "convertir.py" : "trigo.py";
      const code = await page.evaluate(async name =>
        (await (await import("./workspace.js")).Workspace.open()).readText(name), script);
      assert.ok(code?.trim(), "Missing " + script);
      const run = results.findLast(r => r.name === "run_file" && r.response.path === script)?.response;
      assert.ok(run?.ok, run?.error || "Missing successful run");
      if (mode === "csv") {
        assert.ok(results.some(r => r.name === "profile_csv" && r.response.linked));
        assert.equal(await page.evaluate(verifyCsv, stations), stations * 731);
      } else {
        assert.match(code, /\bsimulate\s*\(/);
        assert.match(run.output, /4[., ]?847/);
        assert.match(answer, /4[., ]?847/);
      }
    }
    console.log(mode, "passed", { seconds: (Date.now() - start) / 1000, calls, maxRequestBytes: bytes });
  } finally { await page.close(); }
}

for (const name of modes) assert.ok(Object.hasOwn(questions, name), "Unknown mode " + name);
if (modes.length) {
  const { chromium } = await import("playwright");
  const browser = await chromium.launch({ channel: process.env.BROWSER_CHANNEL });
  const dir = await mkdtemp(join(tmpdir(), "cropy-test-"));
  try {
    for (const mode of new Set(modes)) await check(browser, mode, dir);
  } finally {
    await browser.close();
    await rm(dir, { recursive: true, force: true });
  }
}
