const { app, BrowserWindow, ipcMain, protocol, session, shell } = require("electron");
const path = require("node:path");
const { readFile } = require("node:fs/promises");
const { startSession } = require("./session.cjs");

const origin = "app://cropsimpy";
const entry = origin + "/ide/index.html";
const smoke = !app.isPackaged && process.argv.includes("--smoke-test");
if (smoke) {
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
const { endpoint } = JSON.parse(require("node:fs").readFileSync(path.join(site, "ide", "assistant-config.json"), "utf8"));
const chatOrigin = endpoint ? new URL(endpoint).origin : "";
const policy = [
  "default-src 'none'", "script-src 'self'", "worker-src 'self' blob:", `connect-src 'self' https://generativelanguage.googleapis.com ${chatOrigin}`,
  "img-src 'self' data: blob:", "style-src 'self' 'unsafe-inline'", "font-src 'self' data:",
  "frame-src 'none'", "object-src 'none'", "base-uri 'none'", "form-action 'none'",
].join("; ");

async function serve(request) {
  try {
    const url = new URL(request.url);
    if (url.host !== "cropsimpy" || request.method !== "GET") return new Response(null, { status: 403 });
    const file = path.resolve(site, "." + decodeURIComponent(url.pathname));
    if (!file.startsWith(site + path.sep)) return new Response(null, { status: 403 });
    return new Response(await readFile(file), { headers: {
      "Content-Type": types[path.extname(file)] || "application/octet-stream",
      "Content-Security-Policy": policy,
    } });
  } catch {
    return new Response(null, { status: 404 });
  }
}

let win;
let worker;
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
    await require("./smoke.cjs")(win.webContents);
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
