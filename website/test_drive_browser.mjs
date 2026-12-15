/*
 * Offline browser integration test. Requires Playwright and Chromium. Pass the _runtime
 * directory from a built site, with its Monaco and Pyodide assets.
 *
 *   node website/test_drive_browser.mjs path/to/_runtime
 *   BROWSER_CHANNEL=chrome node website/test_drive_browser.mjs path/to/_runtime
 *
 * Every request is intercepted. The application uses a fake OAuth client and key.
 * The only popup is a local response served under a separate origin to exercise COOP.
 */
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { dirname, extname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";
import { unzipFiles } from "./ide/util.js";

const site = dirname(fileURLToPath(import.meta.url));
const runtime = resolve(process.argv[2] ?? join(site, "_runtime"));
const origin = "https://ide.test";
const google = "https://accounts.google.com";
const api = "https://www.googleapis.com";
const scope = api + "/auth/drive.file";
const start = origin + "/ide/";
const headers = { "Access-Control-Allow-Origin": origin };
const types = {
  ".js": "text/javascript", ".mjs": "text/javascript", ".json": "application/json",
  ".wasm": "application/wasm", ".css": "text/css", ".svg": "image/svg+xml", ".html": "text/html",
  ".ttf": "font/ttf", ".woff": "font/woff", ".woff2": "font/woff2",
};
const files = new Map();
const errors = [];
let denyPermission = false;
let expireToken = false;
let counter = 0;

function fakeIdentity(user) {
  return `
    window.oauth = [];
    window.google = { accounts: { oauth2: {
      initTokenClient(options) {
        return { requestAccessToken() {
          oauth.push([options.client_id, options.scope, navigator.userActivation.isActive]);
          const popup = open("${google}/mock-sign-in", "_blank", "popup=true");
          function done(event) {
            if (event.origin !== "${google}" || event.source !== popup || event.data !== "signed-in") return;
            removeEventListener("message", done);
            popup.close();
            options.callback({ access_token: "mock-token-${user}", expires_in: 3600, scope: "${scope}" });
          }
          addEventListener("message", done);
        } };
      }
    } } };
  `;
}

async function drive(route, url, user, methods) {
  const request = route.request();
  const method = request.method();
  const path = url.pathname;
  const json = (status, json) => route.fulfill({ status, json, headers });
  const parts = path.split("/");
  methods.push(method);
  if (method === "GET") {
    assert.match(path, /^\/drive\/v3\/files\/[\w-]+$/);
    assert.equal(request.headers().authorization, undefined);
    assert.equal(url.searchParams.get("key"), "mock-key");
    assert.equal(url.searchParams.get("alt"), "media");
    const file = files.get(parts.at(-1));
    if (!file?.public) return json(404, {});
    return route.fulfill({ body: file.bytes, contentType: "application/zip", headers });
  }
  assert.equal(request.headers().authorization, "Bearer mock-token-" + user);
  if (expireToken) {
    expireToken = false;
    return json(401, {});
  }
  if (path.endsWith("/permissions")) {
    const file = files.get(parts.at(-2));
    assert.equal(file.user, user);
    assert.equal(method, "POST");
    const permission = request.postDataJSON();
    assert.equal(permission.role, "reader");
    assert.equal(permission.type, "anyone");
    assert.notEqual(permission.allowFileDiscovery, true);
    if (denyPermission) {
      denyPermission = false;
      return json(403, {});
    }
    file.public = true;
    return json(200, { id: "anyoneWithLink" });
  }
  const create = method === "POST";
  const id = create ? "file_" + ++counter : parts.at(-1);
  assert.equal(path, "/upload/drive/v3/files" + (create ? "" : "/" + id));
  if (!create) {
    assert.equal(method, "PATCH");
    if (!files.has(id)) return json(404, {});
    assert.equal(files.get(id).user, user);
  }
  assert.equal(url.searchParams.get("uploadType"), "multipart");
  assert.match(request.headers()["content-type"], /^multipart\/related/i);
  const body = request.postDataBuffer();
  const begin = body.indexOf(Buffer.from([80, 75, 3, 4]));
  const end = body.lastIndexOf(Buffer.from([80, 75, 5, 6])) + 22;
  assert.ok(begin > 0 && end > begin);
  const metadata = body.subarray(0, begin).toString();
  assert.match(metadata, /application\/zip/);
  if (create) assert.match(metadata, /"name"\s*:\s*"[^"]+\.zip"/);
  const bytes = body.subarray(begin, end);
  const zip = await unzipFiles(bytes, { shared: true });
  files.set(id, { user, bytes, zip, public: files.get(id)?.public ?? false });
  return json(200, { id });
}

async function serve(route, user, methods, blockIdentity) {
  const url = new URL(route.request().url());
  if (url.origin === api) return drive(route, url, user, methods);
  if (url.origin === google && url.pathname === "/gsi/client") {
    if (blockIdentity) return route.abort("blockedbyclient");
    return route.fulfill({ body: fakeIdentity(user), contentType: "text/javascript" });
  }
  if (url.origin === google && url.pathname === "/mock-sign-in") {
    return route.fulfill({
      contentType: "text/html",
      body: `<script>window.opener?.postMessage("signed-in", "${origin}")</script>`,
    });
  }
  assert.equal(url.origin, origin);
  if (url.pathname === "/ide/drive-config.js") {
    const config = await readFile(join(site, "ide/drive-config.js"), "utf8");
    return route.fulfill({
      contentType: "text/javascript",
      body: config.replace(/export const GOOGLE_CLIENT_ID = .*;/, 'export const GOOGLE_CLIENT_ID = "mock-client";'),
    });
  }
  if (url.pathname === "/ide/drive-key.json") {
    return route.fulfill({ json: { GOOGLE_API_KEY: "mock-key" } });
  }
  const match = url.pathname.match(/^\/(ide|_runtime)\/(.*)$/);
  if (!match) return route.fulfill({ status: 404 });
  const folder = match[1] === "ide" ? join(site, "ide") : runtime;
  const name = resolve(folder, decodeURIComponent(match[2]) || "index.html");
  assert.ok(name.startsWith(folder + "/"));
  return route.fulfill({
    body: await readFile(name),
    contentType: types[extname(name)] ?? "application/octet-stream",
    headers: process.env.COOP ? { "Cross-Origin-Opener-Policy": process.env.COOP } : {},
  });
}

async function visit(user, hash = "", blockIdentity = false) {
  const context = await browser.newContext({ serviceWorkers: "block" });
  const page = await context.newPage();
  const methods = [];
  page.setDefaultTimeout(15000);
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("dialog", async (dialog) => {
    errors.push("Unexpected native dialog");
    await dialog.dismiss();
  });
  await context.addInitScript(() => {
    Object.defineProperty(navigator, "clipboard", {
      value: {
        async writeText(text) {
          if (window.denyClipboard) throw new DOMException("Blocked", "NotAllowedError");
          window.copied = text;
        },
      },
    });
  });
  await context.route("**/*", async (route) => {
    try {
      await serve(route, user, methods, blockIdentity);
    } catch (error) {
      if (!page.isClosed()) errors.push(error.message);
      await route.abort().catch(() => {});
    }
  });
  await page.goto(start + hash, { waitUntil: "domcontentloaded" });
  await page.locator("#app:not(.loading)").waitFor();
  return { page, methods };
}

const run = ".title-actions [data-command=runFile]";
const ready = (page) => page.locator("#python-status.python-ready").waitFor({ timeout: 30000 });
const ok = (page) => page.locator("#dialog-ok").click();
const read = (id, path) => new TextDecoder().decode(files.get(id).zip[path]);
const local = (page, path = "main.py") => page.evaluate(async (path) =>
  (await (await import("./workspace.js")).Workspace.open()).readText(path), path);

async function edit(page, text) {
  await page.locator('#tree [data-path="main.py"]').click();
  await page.evaluate((text) => {
    monaco.editor.getModels().find((model) => model.uri.path === "/main.py").setValue(text);
  }, text);
}

async function dialog(page) {
  await page.locator("#dialog-backdrop:not([hidden])").waitFor();
  return page.locator("#dialog-message").innerText();
}

async function openSharedPrompt(page) {
  await page.evaluate(() => { location.hash = "gdrive=file_1"; });
  const message = await dialog(page);
  assert.doesNotMatch(message, /this removes all current files|download a backup first|review shared code/i);
  assert.equal(await page.locator("#dialog button:visible").count(), 2);
  assert.equal(await page.locator("#dialog-backup:visible").innerText(), "Backup ZIP & Open");
  assert.equal(await page.locator("#dialog-ok:visible").innerText(), "Discard & Open");
  assert.equal(await page.evaluate(() => document.activeElement.id), "dialog-backup");
}

async function checkOpened(page, methods, forkId) {
  // Waiting for the editor to become usable also catches an unexpected second prompt.
  await page.waitForFunction(() => !document.getElementById("app").inert);
  assert.ok(await page.locator("#dialog-backdrop").isHidden());
  assert.equal(page.url(), start + "#gdrive=file_1");
  assert.equal(await local(page), "print(2)");
  assert.equal(await local(page, "local-only.csv"), null);
  assert.equal(await page.evaluate(() =>
    monaco.editor.getModels().find((model) => model.uri.path === "/main.py").getValue()
  ), "print(2)");
  assert.equal(await page.evaluate(() => JSON.stringify(sessionStorage).includes("file_")), false);
  const edited = 'print("' + forkId + '")';
  await edit(page, edited);
  await share(page, forkId);
  assert.deepEqual(methods.slice(-3), ["GET", "POST", "POST"]);
  assert.equal(read(forkId, "main.py"), edited);
  assert.equal(read("file_1", "main.py"), "print(2)");
}

async function share(page, expectedId, copied = true) {
  await page.locator(".title-actions [data-command=shareDrive]").click();
  const message = await dialog(page);
  if (expectedId) {
    const link = start + "#gdrive=" + expectedId;
    assert.equal(page.url(), link, message);
    assert.equal(await page.locator("#dialog-input").inputValue(), link);
    if (copied) assert.equal(await page.evaluate(() => window.copied), link);
    else assert.match(message, /copy|clipboard/i);
  }
  assert.equal(await page.evaluate(() =>
    JSON.stringify([localStorage, sessionStorage]).includes("mock-token-")
  ), false);
  await ok(page);
  return message;
}

const browser = await chromium.launch({
  channel: process.env.BROWSER_CHANNEL || undefined,
  args: ["--host-resolver-rules=MAP * ~NOTFOUND", "--disable-background-networking"],
});
try {
  const { page: a, methods: writes } = await visit("A");
  await ready(a);
  for (const width of [1440, 800, 390, 320]) {
    await a.setViewportSize({ width, height: 800 });
    const layout = await a.evaluate(() => {
      const el = (selector) => document.querySelector(selector);
      const rect = (selector) => el(selector).getBoundingClientRect();
      return {
        height: rect("#titlebar").height,
        width: rect("#sidebar").width,
        fits: rect(".title-actions").right <= innerWidth && rect(".new-badge").top >= 0,
        menu: getComputedStyle(el(".menu-button")).fontSize,
        tree: getComputedStyle(el(".tree-row")).fontSize,
        badge: el(".share-button .new-badge").textContent,
      };
    });
    assert.ok(Math.abs(layout.height - 56 * 0.92) < 0.1);
    if (width >= 800) assert.ok(Math.abs(layout.width - 290 * 0.92) < 0.1);
    assert.ok(layout.fits);
    assert.equal(layout.menu, "15px");
    assert.equal(layout.tree, "14.5px");
    assert.equal(layout.badge, "New!");
  }
  await a.setViewportSize({ width: 1440, height: 900 });
  console.log("PASS compact bars, unchanged fonts and Share badge on desktop and mobile");
  await edit(a, "while True: pass");
  await a.locator(run).click();
  await a.locator("#python-status.python-running").waitFor();
  await a.locator(".title-actions [data-command=stop]").click();
  await ready(a);
  await edit(a, "print(12 * 37)");
  await a.locator(run).click();
  await a.locator("#console").getByText("444", { exact: true }).waitFor();
  console.log("PASS Pyodide Stop and Run, COOP", process.env.COOP || "unset");

  await a.locator("[data-menu=file]").click();
  await a.locator("[data-menu-items=file] [data-command=shareDrive]").waitFor();
  await a.keyboard.press("Escape");
  const csv = "value\r\n1234\r\n";
  await a.locator("#upload-input").setInputFiles({
    name: "values.csv", mimeType: "text/csv", buffer: Buffer.from(csv),
  });
  await a.locator('#tree [data-path="values.csv"]').waitFor();
  await edit(a, "print(1)");
  await share(a, "file_1");
  assert.deepEqual(writes, ["POST", "POST"]);
  assert.equal(read("file_1", "main.py"), "print(1)");
  assert.equal(read("file_1", "values.csv"), csv);
  assert.ok(files.get("file_1").public);
  assert.ok(await a.evaluate(() => JSON.stringify(sessionStorage).includes("file_1")));
  await edit(a, "print(2)");
  await share(a, "file_1");
  assert.deepEqual(writes, ["POST", "POST", "PATCH"]);
  assert.equal(read("file_1", "main.py"), "print(2)");
  assert.deepEqual(await a.evaluate(() => window.oauth), [["mock-client", scope, true]]);
  console.log("PASS cross-origin popup, POST, permission, clipboard, cached token and PATCH");

  await edit(a, "print(22)");
  await a.keyboard.press("Control+s");
  await a.waitForFunction(async () => (await (await import("./workspace.js")).Workspace.open()).readText("main.py") === "print(22)");
  await a.reload({ waitUntil: "domcontentloaded" });
  await ready(a);
  await a.locator("#app:not(.loading)").waitFor();
  assert.equal(await local(a), "print(22)");
  assert.deepEqual(writes, ["POST", "POST", "PATCH"]);
  await edit(a, "print(2)");
  await share(a, "file_1");
  assert.equal(writes.at(-1), "PATCH");
  assert.equal(await a.evaluate(() => window.oauth.length), 1);
  console.log("PASS owner reload keeps edits and ownership but requires a new token");

  const { page: b, methods: reads } = await visit("B", "#gdrive=file_1");
  await b.locator('#tree [data-path="values.csv"]').waitFor();
  assert.equal(await local(b), "print(2)");
  assert.equal(await b.evaluate(() => JSON.stringify(sessionStorage).includes("file_1")), false);
  assert.deepEqual(await b.evaluate(() => window.oauth), []);
  assert.deepEqual(reads, ["GET"]);
  await ready(b);
  assert.equal(await b.locator("#console").getByText("2", { exact: true }).count(), 0);
  await b.locator(run).click();
  await b.locator("#console").getByText("2", { exact: true }).waitFor();
  await edit(b, "print(3)");
  await share(b, "file_2");
  assert.equal(read("file_2", "main.py"), "print(3)");
  assert.equal(read("file_1", "main.py"), "print(2)");
  assert.deepEqual(reads, ["GET", "POST", "POST"]);
  console.log("PASS anonymous import, explicit Run and recipient fork");

  const downloads = [];
  b.on("download", (download) => downloads.push(download));
  const privateCsv = "season,local\n2025,yes\n";
  await b.locator("#upload-input").setInputFiles({
    name: "local-only.csv", mimeType: "text/csv", buffer: Buffer.from(privateCsv),
  });
  await b.locator('#tree [data-path="local-only.csv"]').waitFor();
  await openSharedPrompt(b);
  await b.keyboard.press("Escape");
  await b.waitForURL(start + "#gdrive=file_2");
  assert.ok(await b.locator("#dialog-backdrop").isHidden());
  assert.equal(await local(b), "print(3)");
  assert.equal(await local(b, "local-only.csv"), privateCsv);
  assert.ok(await b.evaluate(() => JSON.stringify(sessionStorage).includes("file_2")));
  await share(b, "file_2");
  assert.equal(reads.at(-1), "PATCH");
  assert.equal(downloads.length, 0);
  console.log("PASS Escape preserves local files and the existing Drive link");

  await openSharedPrompt(b);
  await b.locator("#dialog-backdrop").click({ position: { x: 5, y: 5 } });
  await b.waitForURL(start + "#gdrive=file_2");
  assert.equal(await local(b, "local-only.csv"), privateCsv);
  await openSharedPrompt(b);
  await b.evaluate(() => {
    const original = URL.createObjectURL;
    URL.createObjectURL = (blob) => {
      if (blob.type !== "application/zip") return original(blob);
      URL.createObjectURL = original;
      throw new Error("Simulated backup failure");
    };
  });
  await b.locator("#dialog-backup").click();
  assert.match(await dialog(b), /could not start the ZIP backup/i);
  await ok(b);
  await b.waitForURL(start + "#gdrive=file_2");
  assert.equal(await local(b, "local-only.csv"), privateCsv);
  assert.equal(downloads.length, 0);
  console.log("PASS outside click and failed backup preserve the original workspace");

  await edit(b, "print(33)");
  await openSharedPrompt(b);
  const downloading = b.waitForEvent("download");
  await b.locator("#dialog-backup").click();
  const backup = await unzipFiles(await readFile(await (await downloading).path()));
  assert.equal(new TextDecoder().decode(backup["main.py"]), "print(33)");
  assert.equal(new TextDecoder().decode(backup["local-only.csv"]), privateCsv);
  await checkOpened(b, reads, "file_3");
  assert.equal(downloads.length, 1);
  console.log("PASS Backup ZIP & Open downloads local files with edits, opens directly and forks");

  await edit(b, "print(44)");
  await openSharedPrompt(b);
  await ok(b);
  await checkOpened(b, reads, "file_4");
  assert.equal(downloads.length, 1);
  console.log("PASS Discard & Open opens directly and forks without another download");

  files.set("broken", { public: true, bytes: Buffer.from("invalid archive") });
  await b.evaluate(() => { location.hash = "gdrive=broken"; });
  assert.match(await dialog(b), /ZIP/i);
  await ok(b);
  assert.equal(await local(b), 'print("file_4")');
  console.log("PASS invalid archive cannot overwrite the local workspace");

  files.delete("file_1");
  await share(a, "file_5");
  assert.deepEqual(writes.slice(-3), ["PATCH", "POST", "POST"]);
  await a.evaluate(() => { window.denyClipboard = true; });
  await share(a, "file_5", false);
  expireToken = true;
  assert.match(await share(a), /expired/i);
  await share(a, "file_5", false);
  assert.equal(await a.evaluate(() => window.oauth.length), 2);
  files.delete("file_4"); // Recreate B's file to exercise the permission request again.
  denyPermission = true;
  const message = await share(b);
  assert.match(message, /saved/i);
  assert.match(message, /organization/i);
  assert.match(message, /gmail\.com/i);
  console.log("PASS deleted file, clipboard denial, expired token and institutional sharing ban");

  const { page: c, methods } = await visit("C", "#gdrive=missing_file", true);
  assert.match(await dialog(c), /public|missing|access/i);
  await ok(c);
  assert.match(await share(c), /sign-in|unavailable|connection/i);
  assert.deepEqual(methods, ["GET"]);
  assert.deepEqual(errors, []);
  console.log("PASS missing file and blocked sign-in with no unintended uploads");
} finally {
  await browser.close();
}
