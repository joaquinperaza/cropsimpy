const { app, BrowserWindow, ipcMain, protocol, session, shell, safeStorage } = require("electron");
const path = require("node:path");
const { readFile, writeFile, rename, unlink } = require("node:fs/promises");
const { startSession } = require("./session.cjs");

const origin = "app://cropsimpy";
const entry = origin + "/ide/index.html";
const qwenPreview = !app.isPackaged && process.argv.includes("--qwen-preview");
const smoke = !app.isPackaged && process.argv.includes("--smoke-test");
if (smoke || qwenPreview) {
  const { mkdtempSync } = require("node:fs");
  app.setPath("userData", mkdtempSync(path.join(app.getPath("temp"), "cropsimpy-test-")));
}
protocol.registerSchemesAsPrivileged([{
  scheme: "app", privileges: { standard: true, secure: true, supportFetchAPI: true, corsEnabled: true },
}]);

const types = {
  ".html": "text/html", ".css": "text/css", ".js": "text/javascript", ".json": "application/json",
  ".svg": "image/svg+xml", ".ttf": "font/ttf", ".woff2": "font/woff2", ".txt": "text/plain",
};
const site = path.join(__dirname, "build", "site");
const resources = path.join(app.isPackaged ? process.resourcesPath : path.join(__dirname, "build"), "native");
const policy = [
  "default-src 'none'", "script-src 'self'", "worker-src 'self' blob:", `connect-src 'self' https://generativelanguage.googleapis.com${qwenPreview ? " http://127.0.0.1:18766" : ""}`,
  "img-src 'self' data: blob:", "style-src 'self' 'unsafe-inline'", "font-src 'self' data:",
  "frame-src 'none'", "object-src 'none'", "base-uri 'none'", "form-action 'none'",
].join("; ");

async function serve(request) {
  try {
    const url = new URL(request.url);
    if (url.host !== "cropsimpy" || request.method !== "GET") return new Response(null, { status: 403 });
    const file = path.resolve(site, "." + decodeURIComponent(url.pathname));
    if (!file.startsWith(site + path.sep)) return new Response(null, { status: 403 });
    let data = await readFile(file);
    if (qwenPreview && url.pathname === "/_runtime/runtime.json") {
      data = JSON.stringify({ ...JSON.parse(data), cropyEndpoint: "http://127.0.0.1:18766/v1/chat" });
    }
    return new Response(data, { headers: {
      "Content-Type": types[path.extname(file)] || "application/octet-stream",
      "Content-Security-Policy": policy,
    } });
  } catch {
    return new Response(null, { status: 404 });
  }
}

let win;
let worker;

// Only the top-level IDE can use this one credential. No arbitrary paths or
// general-purpose decryption primitive are exposed over IPC.
ipcMain.handle("cropy:credentials", async (event, action, value) => {
  if (!win || event.sender !== win.webContents || event.senderFrame !== win.webContents.mainFrame ||
      event.senderFrame.url !== entry) throw new Error("Invalid caller.");
  const file = path.join(app.getPath("userData"), "cropy-key.bin");
  if (action === "forget") {
    await unlink(file).catch(error => { if (error.code !== "ENOENT") throw error; });
    return;
  }
  if (action !== "save" && action !== "load") throw new Error("Unknown credential operation.");
  if (action === "save" && (typeof value !== "string" || !value.trim() || value.length > 16384)) {
    throw new Error("Invalid credential.");
  }
  let data;
  if (action === "load") {
    try { data = await readFile(file); }
    catch (error) { if (error.code === "ENOENT") return ""; throw error; }
  }
  if (!await safeStorage.isAsyncEncryptionAvailable() ||
      (process.platform === "linux" && ["basic_text", "unknown"].includes(safeStorage.getSelectedStorageBackend()))) {
    throw new Error("System key storage is unavailable.");
  }
  if (action === "load") return (await safeStorage.decryptStringAsync(data)).result;
  const encrypted = await safeStorage.encryptStringAsync(value);
  const temporary = file + "." + require("node:crypto").randomUUID();
  try {
    await writeFile(temporary, encrypted, { mode: 0o600, flag: "wx" });
    await rename(temporary, file);
  } finally {
    await unlink(temporary).catch(() => {});
  }
});
function closePython() {
  worker?.stop();
  worker = undefined;
}
ipcMain.on("python:message", (event, channel, message) => {
  if (!win || event.sender !== win.webContents || event.senderFrame !== win.webContents.mainFrame ||
      event.senderFrame.url !== entry || typeof channel !== "string") return;
  if (message.type === "start") {
    closePython();
    const post = (reply) => {
      if (win && !win.isDestroyed()) win.webContents.send("python:reply", channel, reply);
    };
    try {
      worker = { channel, ...startSession(resources, post) };
    } catch (error) {
      post({ type: "fatal", text: error.message });
    }
  } else if (worker?.channel === channel) {
    if (message.type === "stop") closePython();
    else worker.send(message);
  }
});

function createWindow() {
  win = new BrowserWindow({
    width: 1360, height: 890, minWidth: 720, minHeight: 480, show: !smoke,
    title: "cropsimpy IDE", autoHideMenuBar: true, backgroundColor: "#1f6f43",
    webPreferences: {
      preload: path.join(__dirname, "preload.cjs"), sandbox: true,
      contextIsolation: true, nodeIntegration: false, webviewTag: false,
    },
  });
  if (smoke) {
    win.webContents.on("console-message", (event) => console.log(event.level, event.message));
    win.webContents.on("preload-error", (_event, _file, error) => console.error(error));
  }
  win.webContents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith("https://")) void shell.openExternal(url);
    return { action: "deny" };
  });
  win.webContents.on("will-navigate", (event, url) => {
    if (url !== entry) event.preventDefault();
  });
  win.webContents.on("render-process-gone", closePython);
  win.on("closed", () => { closePython(); win = undefined; });
  return win.loadURL(entry);
}

app.whenReady().then(async () => {
  protocol.handle("app", serve);
  session.defaultSession.setPermissionRequestHandler((_webContents, _permission, callback) => callback(false));
  session.defaultSession.setPermissionCheckHandler(() => false);
  await createWindow();
  if (smoke) {
    await require(qwenPreview ? "./qwen-smoke.cjs" : "./smoke.cjs")(win.webContents);
    app.quit();
  }
  app.on("activate", () => { if (!win) void createWindow(); });
}).catch((error) => {
  console.error(error);
  closePython();
  app.exit(1);
});
app.on("before-quit", closePython);
app.on("window-all-closed", () => { if (process.platform !== "darwin") app.quit(); });
