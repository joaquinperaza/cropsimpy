/*
 * The Web and Desktop IDE share Monaco and the workspace. The desktop build uses
 * the native CPython adapter in python.js. Only the web app handles incoming links.
 */

import { inputTabs } from "./input-tabs.js";
import { createAssistant } from "./assistant.js";
import { publicChat } from "./cropy-session.js";
import { reviewPython, runGuard } from "./cropy-run.js";
import { Python } from "./python.js";
import { shouldLink } from "./linked-files.js";
import { appendOutput } from "./console.js";
import { icon } from "./icons.js";
import { download, element, parseCsv, renderTable, tableToCsv, unzipFiles, validateSharedWorkspace, zipFiles } from "./util.js";
import { Workspace, baseName, cleanPath, folderOf } from "./workspace.js";

const DESKTOP = Boolean(window.cropsimpyDesktop);
const drive = DESKTOP ? null : await import("./drive.js");
const IDE_NAME = DESKTOP ? "cropsimpy Desktop IDE" : "cropsimpy Web IDE";
const DOCS = DESKTOP ? "https://cropsimpy.agronomia.uy/" : "../";
const TRUST_NOTICE = "Run trusted code only.";
const FILE_ACCESS = "Native Python can access files on this computer.";
const RUNTIME = new URL("../_runtime/", import.meta.url);
const EXAMPLES = new URL("./examples/", import.meta.url);
const SETTINGS_KEY = "cropsimpy-ide-settings";

const TOPICS = {
  basics: "Getting started",
  management: "Management",
  weather: "Weather and climate",
  calibration: "Calibration",
  validation: "Validation",
  plots: "Plots over the season",
  data: "Your own data",
};
const CROPS = { all: "All crops", wheat: "Wheat", barley: "Barley", maize: "Maize", soybean: "Soybean", canola: "Canola", rice: "Rice", sorghum: "Sorghum" };
const IMAGE_TYPES = { png: "image/png", jpg: "image/jpeg", jpeg: "image/jpeg", gif: "image/gif", webp: "image/webp", svg: "image/svg+xml" };
const BINARY_EXTENSIONS = new Set(["zip", "xlsx", "xls", "pdf", "whl", "gz", "parquet", "pkl", "npy", "npz"]);

const STARTER = `"""Your workspace. Press Ctrl+Enter, or Run at the top, to run this file.

The example input files of DSSAT are in the data/ folder. The home page (the house on the
left) has examples for wheat, barley, maize, soybean and canola. Explore management, weather,
calibration, validation and plots. Upload your own files (.WTH, .SOL, .CUL, .CSV...) with File > Upload.
"""

from cropsimpy.core.simulation import simulate
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

TREATMENT = 1

cultivar = Cultivar.from_cul("data/WHCER048.CUL", "IB0488")
result = simulate(
    Experiment.from_filex("data/KSAS8101.WHX"),
    TREATMENT,
    weather=Weather.from_wth("data/KSAS8101.WTH", "data/KSAS8201.WTH"),
    soil=Soil.from_sol("data/SOIL.SOL", "IBWH980018"),
    cultivar=cultivar,
    ecotype=Ecotype.from_eco("data/WHCER048.ECO", cultivar.eco),
    species=Species.from_spe("data/WHCER048.SPE"),
)
print(f"Grain yield: {result.summary['HWAM']:.0f} kg/ha")
`;

/* State ------------------------------------------------------------------------------------ */

const app = document.getElementById("app");
const settings = loadSettings();
let workspace;
let inputs;
let assistant;
let monaco;
let editor;
let runtime = { files: [], packages: [] };
let examples = [];
const python = new Python();
const tabs = []; // {id, kind: "welcome" | "help" | "about" | "file" | "preview", path, model, dirty, view}
let activeTab = null;
let selected = ""; // Selected path in the explorer.
const expanded = new Set(settings.expanded ?? ["examples", "output"]);
const saveTimers = new Map();
let lastRunFile = null;
let runStarted = 0;
let runTimer = null;
let figureCount = 0;
let cropFilter = "all";
let driveBusy = false;
let pendingDownload = null;

function setupDesktop() {
  document.title = IDE_NAME;
  document.querySelector('meta[name="description"]').content = "Run DSSAT crop models locally with native Python.";
  const brand = document.querySelector(".brand");
  brand.title = IDE_NAME;
  brand.href = "./index.html";
  brand.querySelector(".brand-sub").textContent = "Desktop IDE";
  document.getElementById("docs-link").href = DOCS;
  document.getElementById("workspace-note").replaceChildren(
    element("strong", { text: TRUST_NOTICE }), FILE_ACCESS,
  );
  for (const node of document.querySelectorAll(
    '[data-command="shareDrive"], #drive-status, #dialog-file-label, #dialog-destination',
  )) node.remove();
}

function loadSettings() {
  try {
    return JSON.parse(localStorage.getItem(SETTINGS_KEY)) ?? {};
  } catch {
    return {};
  }
}

function storeSettings() {
  settings.tabs = tabs.filter((tab) => tab.kind !== "preview").map((tab) => tab.path ?? tab.kind);
  settings.active = activeTab?.path ?? activeTab?.kind ?? null;
  settings.expanded = [...expanded];
  localStorage.setItem(SETTINGS_KEY, JSON.stringify(settings));
}

/* Theme and layout ------------------------------------------------------------------------- */

function applyTheme() {
  const theme =
    settings.theme ?? (matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark");
  document.documentElement.dataset.theme = theme;
  monaco?.editor.setTheme(theme === "light" ? "vs" : "vs-dark");
}

function panelAvailable() {
  return !!activeTab?.model && !activeTab.form;
}

function applyLayout() {
  app.classList.toggle("no-sidebar", settings.sidebar === false);
  const available = panelAvailable();
  app.classList.toggle("no-panel", !available || settings.panel === false);
  document.getElementById("show-panel").hidden = !available || settings.panel !== false;
  document.querySelectorAll('[data-command="togglePanel"]').forEach(button => button.disabled = !available);
  document.querySelectorAll('[data-command="runFile"],[data-command="runSelection"]').forEach(button => {
    button.disabled = !available || python.state === "running" || activeTab.model.getLanguageId() !== "python";
  });
  const inInputs = activeTab?.kind === "inputs" || !!activeTab?.form;
  document.querySelector('.activity[data-command="showInputs"]').classList.toggle("active", inInputs);
  if (settings.sidebarWidth) {
    app.style.setProperty("--sidebar-width", `${settings.sidebarWidth}px`);
  }
  if (settings.panelHeight) {
    app.style.setProperty("--panel-height", `${settings.panelHeight}px`);
  }
  document.querySelector('[data-view="explorer"]').classList.toggle("active", !inInputs && settings.sidebar !== false);
  editor?.layout();
}

function setupSashes() {
  const drag = (sash, onMove) => {
    sash.addEventListener("pointerdown", (event) => {
      event.preventDefault();
      sash.classList.add("dragging");
      sash.setPointerCapture(event.pointerId);
      const move = (moveEvent) => {
        onMove(moveEvent);
        editor?.layout();
      };
      const up = () => {
        sash.classList.remove("dragging");
        sash.removeEventListener("pointermove", move);
        storeSettings();
      };
      sash.addEventListener("pointermove", move);
      sash.addEventListener("pointerup", up, { once: true });
    });
  };
  drag(document.getElementById("sash-sidebar"), (event) => {
    const left = document.getElementById("sidebar").getBoundingClientRect().left;
    settings.sidebarWidth = Math.max(160, Math.min(event.clientX - left, innerWidth * 0.6));
    app.style.setProperty("--sidebar-width", `${settings.sidebarWidth}px`);
  });
  drag(document.getElementById("sash-panel"), (event) => {
    const bottom = document.getElementById("statusbar").getBoundingClientRect().top;
    settings.panelHeight = Math.max(90, Math.min(bottom - event.clientY, innerHeight - 160));
    app.style.setProperty("--panel-height", `${settings.panelHeight}px`);
  });
  new ResizeObserver(() => editor?.layout()).observe(document.getElementById("editor-area"));
}

/* Dialogs ---------------------------------------------------------------------------------- */

function ask(message, value = null, { ok = "OK", backup = false, link = false, signal, folderName } = {}) {
  const backdrop = document.getElementById("dialog-backdrop");
  const form = document.getElementById("dialog");
  const input = document.getElementById("dialog-input");
  const folder = document.getElementById("dialog-folder-input");
  const saving = !DESKTOP && folderName !== undefined;
  if (folder) {
    document.getElementById("dialog-file-label").hidden = !saving;
    document.getElementById("dialog-destination").hidden = !saving;
    folder.value = folderName ?? "";
    folder.disabled = !saving;
  }
  input.setAttribute("aria-labelledby", saving ? "dialog-file-label" : "dialog-message");
  for (const field of folder ? [input, folder] : [input]) {
    field.required = saving;
    field.setCustomValidity("");
    field.oninput = () => field.setCustomValidity("");
  }
  const cancel = document.getElementById("dialog-cancel");
  const downloadButton = document.getElementById("dialog-backup");
  const okButton = document.getElementById("dialog-ok");
  okButton.textContent = ok;
  cancel.hidden = link || backup;
  downloadButton.hidden = !backup;
  input.readOnly = link;
  document.getElementById("dialog-message").textContent = message;
  input.hidden = value === null;
  input.value = value ?? "";
  backdrop.hidden = false;
  const wasInert = app.inert;
  app.inert = true;
  if (link) {
    input.focus();
    input.select();
  } else if (value !== null) {
    input.focus();
    const dot = input.value.lastIndexOf(".");
    input.setSelectionRange(input.value.lastIndexOf("/") + 1, dot > 0 ? dot : input.value.length);
  } else {
    // Only an explicit choice of Discard should skip the backup.
    (backup ? downloadButton : okButton).focus();
  }
  return new Promise((resolve) => {
    const finish = (answer) => {
      backdrop.hidden = true;
      app.inert = wasInert;
      form.removeEventListener("submit", submit);
      cancel.removeEventListener("click", dismiss);
      signal?.removeEventListener("abort", dismiss);
      backdrop.removeEventListener("keydown", escape);
      backdrop.removeEventListener("click", outside);
      editor?.focus();
      resolve(answer);
    };
    const submit = (event) => {
      event.preventDefault();
      if (backup) {
        finish(event.submitter === okButton ? "discard" : "backup");
        return;
      }
      if (saving) {
        const stem = input.value.trim().replace(/(?:\.zip)+$/i, "").trim();
        const directory = folder.value.trim();
        for (const [field, name] of [[input, stem], [folder, directory]]) {
          if (!name || name === "." || name === ".." || /[\\/]/.test(name)) {
            field.setCustomValidity("Enter a single name without slashes.");
            field.reportValidity();
            return;
          }
        }
        finish({ name: stem + ".zip", folderName: directory });
        return;
      }
      finish(value === null ? true : input.value);
    };
    const dismiss = () => finish(null);
    const outside = (event) => {
      if (event.target === backdrop) dismiss();
    };
    const escape = (event) => {
      if (event.key === "Escape") {
        dismiss();
      }
    };
    form.addEventListener("submit", submit);
    cancel.addEventListener("click", dismiss);
    signal?.addEventListener("abort", dismiss, { once: true });
    backdrop.addEventListener("keydown", escape);
    if (backup) backdrop.addEventListener("click", outside);
  });
}

async function attempt(action) {
  try {
    return await action();
  } catch (error) {
    await ask(String(error.message ?? error));
    return null;
  }
}

/* Files ------------------------------------------------------------------------------------ */

function extension(path) {
  const name = baseName(path);
  const dot = name.lastIndexOf(".");
  return dot > 0 ? name.slice(dot + 1).toLowerCase() : "";
}

function isDssatFile(path) {
  const ext = extension(path);
  return (
    ["wth", "sol", "cul", "eco", "spe", "out", "cde", "wda", "sda", "cli"].includes(ext) ||
    /^[a-z]{2}[xat]$/.test(ext)
  );
}

function languageOf(path) {
  const ext = extension(path);
  if (ext === "py" || ext === "pyi") {
    return "python";
  }
  if (ext === "md") {
    return "markdown";
  }
  return isDssatFile(path) ? "dssat" : "plaintext";
}

function isText(path, data) {
  const ext = extension(path);
  if (IMAGE_TYPES[ext] && ext !== "svg") {
    return false;
  }
  if (BINARY_EXTENSIONS.has(ext)) {
    return false;
  }
  return !data.subarray(0, 8192).includes(0);
}

function iconOf(path) {
  const ext = extension(path);
  if (ext === "py") {
    return ["Py", "icon-py"];
  }
  if (ext === "csv" || ext === "json" || ext === "xlsx") {
    return [ext === "json" ? "{}" : "▦", "icon-table"];
  }
  if (IMAGE_TYPES[ext]) {
    return ["▣", "icon-image"];
  }
  if (isDssatFile(path)) {
    return ["◆", "icon-data"];
  }
  return ["≡", ""];
}

async function fetchRuntime(path) {
  // Revalidate the manifest and inputs when a new image is deployed at the same URL.
  const response = await fetch(new URL(path, RUNTIME), { cache: "no-cache" });
  if (!response.ok) {
    throw new Error(`Could not load ${path} (${response.status})`);
  }
  return response;
}

async function seedData() {
  const files = {};
  await Promise.all(
    runtime.files.map(async (name) => {
      const file = await fetchRuntime(`files/${name}`);
      files[`data/${name}`] = new Uint8Array(await file.arrayBuffer());
    }),
  );
  if (Object.keys(files).length) {
    await workspace.writeMany(files);
  }
}

async function readUpload(file) {
  return new Uint8Array(await file.arrayBuffer());
}

async function uploadFiles(fileList, folder = targetFolder()) {
  const files = Object.create(null);
  const names = [];
  if (workspace.isLinkFolder(folder)) folder = "";
  const incoming = [...fileList];
  if (incoming.some(shouldLink) && python.state === "running") {
    return ask("Wait for Python to finish before linking a large input.");
  }
  for (const file of incoming) {
    if (shouldLink(file)) {
      const path = await workspace.link(file);
      names.push(path);
      expanded.add("linked");
      logInfo(`${path} is local to this session. ZIP and Drive exclude linked inputs.`);
      continue;
    }
    const path = workspace.freePath(cleanPath(`${folder ? `${folder}/` : ""}${file.name}`));
    files[path] = await readUpload(file);
    names.push(path);
  }
  if (!names.length) {
    return;
  }
  if (Object.keys(files).length) await workspace.writeMany(files);
  if (folder) {
    expanded.add(folder);
  }
  selected = names[0];
  renderTree();
  if (Object.keys(files).length) logInfo(`Uploaded ${Object.keys(files).join(", ")}`);
  if (names.length === 1 && (workspace.isLinked(names[0]) || isText(names[0], files[names[0]]))) {
    openFile(names[0]);
  }
}

function targetFolder() {
  if (!selected) {
    return "";
  }
  if (workspace.isLinked(selected) || workspace.isLinkFolder(selected)) return "";
  return workspace.isFolder(selected) ? selected : folderOf(selected);
}

/* Explorer --------------------------------------------------------------------------------- */

function renderTree() {
  const tree = document.getElementById("tree");
  tree.replaceChildren();
  const folders = workspace.folders();
  const files = workspace.files();
  const childrenOf = (parent) => {
    const prefix = parent ? `${parent}/` : "";
    const isChild = (path) =>
      path.startsWith(prefix) && !path.slice(prefix.length).includes("/") && path !== parent;
    return [
      ...folders.filter(isChild).map((path) => ({ path, folder: true })),
      ...files.filter(isChild).map((path) => ({ path, folder: false })),
    ];
  };
  const add = (parent, depth) => {
    for (const { path, folder } of childrenOf(parent)) {
      const open = expanded.has(path);
      const [icon, iconClass] = folder ? [open ? "▾" : "▸", "icon-folder"] : iconOf(path);
      const row = element(
        "div",
        {
          class: `tree-row${path === selected ? " selected" : ""}`,
          role: "treeitem",
          "data-path": path,
          "data-folder": folder ? "true" : "false",
          title: workspace.isLinked(path) ? `${path} · local, this session only` : path,
          style: `padding-left: ${8 + depth * 14}px`,
          "aria-expanded": folder ? String(open) : null,
          draggable: String(!workspace.isLinked(path) && !workspace.isLinkFolder(path)),
        },
        element("span", { class: "tree-twisty", text: folder ? (open ? "▾" : "▸") : "" }),
        element("span", { class: `tree-icon ${iconClass}`, text: folder ? "" : icon }),
        element("span", { class: "tree-name", text: baseName(path) }),
      );
      if (folder) {
        row.querySelector(".tree-icon").textContent = open ? "📂" : "📁";
      }
      tree.append(row);
      if (folder && open) {
        add(path, depth + 1);
      }
    }
  };
  add("", 0);
  if (!files.length && !folders.length) {
    tree.append(element("div", { class: "sidebar-note", text: "The workspace is empty." }));
  }
}

function setupExplorer() {
  const tree = document.getElementById("tree");
  tree.addEventListener("click", (event) => {
    const row = event.target.closest(".tree-row");
    if (!row) {
      selected = "";
      renderTree();
      return;
    }
    const path = row.dataset.path;
    selected = path;
    if (row.dataset.folder === "true") {
      if (expanded.has(path)) {
        expanded.delete(path);
      } else {
        expanded.add(path);
      }
      storeSettings();
      renderTree();
    } else {
      renderTree();
      openFile(path);
    }
  });
  tree.addEventListener("contextmenu", (event) => {
    event.preventDefault();
    const row = event.target.closest(".tree-row");
    selected = row?.dataset.path ?? "";
    renderTree();
    showTreeMenu(event.clientX, event.clientY, row?.dataset.path ?? "", row?.dataset.folder === "true");
  });
  tree.addEventListener("keydown", (event) => {
    if (!selected) {
      return;
    }
    if (event.key === "Delete") {
      deletePath(selected);
    } else if (event.key === "F2") {
      renamePath(selected);
    } else if (event.key === "Enter" && workspace.isFile(selected)) {
      openFile(selected);
    }
  });

  // Moving files by dragging them onto a folder.
  tree.addEventListener("dragstart", (event) => {
    const row = event.target.closest(".tree-row");
    if (row) {
      event.dataTransfer.setData("text/x-cropsimpy-path", row.dataset.path);
      event.dataTransfer.effectAllowed = "move";
    }
  });
  tree.addEventListener("dragover", (event) => {
    const row = event.target.closest(".tree-row");
    tree.querySelectorAll(".drop-target").forEach((node) => node.classList.remove("drop-target"));
    if (row?.dataset.folder === "true") {
      row.classList.add("drop-target");
    }
    event.preventDefault();
  });
  tree.addEventListener("drop", async (event) => {
    event.preventDefault();
    event.stopPropagation();
    hideDropHint();
    const row = event.target.closest(".tree-row");
    const folder = row ? (row.dataset.folder === "true" ? row.dataset.path : folderOf(row.dataset.path)) : "";
    const moving = event.dataTransfer.getData("text/x-cropsimpy-path");
    if (moving) {
      const target = `${folder ? `${folder}/` : ""}${baseName(moving)}`;
      if (target !== moving) {
        await attempt(() => movePath(moving, target));
      }
    } else if (event.dataTransfer.files.length) {
      await attempt(() => uploadFiles(event.dataTransfer.files, folder));
    }
  });
}

function showMenu(x, y, items) {
  const menu = document.getElementById("contextmenu");
  menu.replaceChildren(
    ...items.map((item) =>
      item === "-"
        ? element("hr")
        : element("button", {
            type: "button",
            text: item.label,
            disabled: item.disabled ?? false,
            onclick: () => {
              menu.hidden = true;
              item.action();
            },
          }),
    ),
  );
  menu.hidden = false;
  const { width, height } = menu.getBoundingClientRect();
  menu.style.left = `${Math.min(x, innerWidth - width - 4)}px`;
  menu.style.top = `${Math.min(y, innerHeight - height - 4)}px`;
  menu.querySelector("button")?.focus();
}

function showTreeMenu(x, y, path, folder) {
  if (!path) {
    showMenu(x, y, [
      { label: "New file", action: () => commands.newFile() },
      { label: "New folder", action: () => commands.newFolder() },
      { label: "Upload files…", action: () => commands.upload() },
      "-",
      { label: "Download the workspace (.zip)", action: () => commands.downloadWorkspace() },
      { label: "Import a workspace (.zip)…", action: () => commands.importWorkspace() },
    ]);
    return;
  }
  if (workspace.isLinked(path) || workspace.isLinkFolder(path)) {
    const actions = folder ? [] : [{ label: "Preview local file", action: () => openFile(path) }];
    actions.push({ label: folder ? "Unlink all local files" : "Unlink", action: () => deletePath(path) });
    showMenu(x, y, actions);
    return;
  }
  if (folder) {
    showMenu(x, y, [
      { label: "New file here", action: () => commands.newFile() },
      { label: "New folder here", action: () => commands.newFolder() },
      { label: "Upload files here…", action: () => commands.upload() },
      "-",
      { label: "Download as .zip", action: () => downloadFolder(path) },
      { label: "Rename…", action: () => renamePath(path) },
      { label: "Delete", action: () => deletePath(path) },
    ]);
    return;
  }
  const ext = extension(path);
  showMenu(x, y, [
    { label: "Open", action: () => openFile(path) },
    { label: "Run", disabled: ext !== "py", action: () => runPath(path) },
    { label: "Preview as a table", disabled: !["csv", "tsv", "txt"].includes(ext), action: () => previewTable(path) },
    "-",
    { label: "Download", action: () => downloadPath(path) },
    { label: "Duplicate", action: () => duplicatePath(path) },
    { label: "Rename…", action: () => renamePath(path) },
    { label: "Delete", action: () => deletePath(path) },
  ]);
}

async function renamePath(path) {
  const answer = await ask(`New name for ${path}`, path);
  if (answer === null || answer === path) {
    return;
  }
  await attempt(() => movePath(path, answer));
}

async function movePath(from, to) {
  await saveAll();
  const target = await workspace.rename(from, to);
  for (const tab of tabs) {
    if (tab.path && (tab.path === from || tab.path.startsWith(`${from}/`))) {
      const renamed = target + tab.path.slice(from.length);
      if (tab.model) {
        tab.form = null;
        const value = tab.model.getValue();
        const view = tab === activeTab ? editor.saveViewState() : tab.view;
        tab.model.dispose();
        tab.model = createModel(renamed, value);
        tab.view = view;
      }
      tab.path = renamed;
    }
  }
  selected = target;
  expanded.add(folderOf(target));
  renderTree();
  renderTabs();
  if (activeTab) {
    activate(activeTab);
  }
  storeSettings();
}

async function deletePath(path) {
  const what = workspace.isFolder(path) ? "the folder" : "";
  const confirmed = await ask(workspace.isLinked(path) || workspace.isLinkFolder(path)
    ? `Unlink ${path} from this session? The original files will stay on your computer.`
    : `Delete ${what} ${path}? This cannot be undone.`.replace("  ", " "));
  if (!confirmed) {
    return;
  }
  for (const tab of [...tabs]) {
    if (tab.path && (tab.path === path || tab.path.startsWith(`${path}/`))) {
      closeTab(tab, false);
    }
  }
  await workspace.remove(path);
  selected = "";
  renderTree();
}

async function duplicatePath(path) {
  const copy = workspace.freePath(path);
  await workspace.write(copy, workspace.read(path));
  selected = copy;
  renderTree();
}

function downloadPath(path) {
  download(baseName(path), workspace.linkedFile(path) ?? workspace.read(path));
}

/** Open a complete snapshot. Upload remains the way to add files to an existing workspace. */
async function importWorkspace(file, { shared = false, firstVisit = false, signal } = {}) {
  let files;
  try {
    files = await unzipFiles(await readUpload(file), { shared });
  } catch (error) {
    if (shared) throw new Error("Could not open this shared ZIP. " + error.message);
    throw new Error(`${file.name} could not be imported: ${error.message}.`);
  }
  const paths = Object.keys(files);
  if (!paths.length) {
    throw new Error(shared ? "The shared workspace contains no files." : `${file.name} has no files.`);
  }
  if (signal?.aborted) return false;
  // Save pending changes before the prompt so the backup includes the latest editor text.
  await saveAll();
  if (signal?.aborted) return false;
  if (!workspace.isEmpty) {
    const source = shared ? "this link" : file.name;
    const choice = await ask(
      `Opening ${source} will replace your current workspace. Download a ZIP backup first?`,
      null, { ok: "Discard & Open", backup: true, signal },
    );
    if (!choice || signal?.aborted) return false;
    if (choice === "backup") {
      try {
        downloadFolder("");
      } catch {
        throw new Error("Could not start the ZIP backup. Your current workspace is unchanged.");
      }
    }
  }

  await workspace.replace(files);
  assistant.reset();
  // A received snapshot is independent of any file this tab previously published.
  if (shared) drive.detachDrive();
  else disconnectWorkspace();
  editor.setModel(null);
  for (const tab of tabs) {
    clearTimeout(saveTimers.get(tab));
    tab.model?.dispose();
  }
  saveTimers.clear();
  tabs.length = 0;
  activeTab = null;
  lastRunFile = null;
  selected = "";
  expanded.clear();
  settings.recent = [];
  if (!firstVisit) python.restart();
  const entry = paths.includes("main.py") ? "main.py" : paths.find((p) => p.endsWith(".py"));
  if (entry) openFile(entry);
  else openPage("welcome");
  renderTree();
  logInfo(shared
    ? "Opened " + paths.length + " shared files. Share creates your own copy."
    : `Imported ${paths.length} file${paths.length === 1 ? "" : "s"} from ${file.name}.`);
  return true;
}

function downloadFolder(folder) {
  download(`${folder ? baseName(folder) : "cropsimpy-workspace"}.zip`, workspaceArchive(folder));
}

function workspaceArchive(folder = "", shared = false) {
  const prefix = folder ? `${folder}/` : "";
  const files = Object.fromEntries(
    Object.entries(workspace.snapshot())
      .filter(([path]) => path.startsWith(prefix))
      .map(([path, data]) => [path.slice(prefix.length), data]),
  );
  if (shared) validateSharedWorkspace(files);
  return zipFiles(files);
}

function disconnectWorkspace() {
  if (!drive) return;
  drive.detachDrive();
  if (new URLSearchParams(location.hash.slice(1)).has("gdrive")) {
    history.replaceState(null, "", location.pathname + location.search);
  }
}

function driveStatus(message) {
  driveBusy = !!message;
  document.getElementById("drive-status").textContent = message;
  for (const button of document.querySelectorAll('[data-command="shareDrive"]')) {
    button.disabled = driveBusy;
  }
}

async function shareDrive() {
  if (!drive || driveBusy || !workspace) return;
  try {
    const defaults = drive.driveDestination();
    const updating = drive.ownedId();
    const destination = await ask(
      updating ? "Update the shared ZIP in Google Drive" : "Save a workspace ZIP to Google Drive",
      defaults.name, { ok: updating ? "Update link" : "Save & share", folderName: defaults.folderName },
    );
    if (!destination) return;
    driveStatus("Connecting to Drive…");
    // Keep sign-in within the submit gesture, before any network or IndexedDB work.
    const id = await drive.shareWorkspace(destination, async () => {
      driveStatus("Saving to Drive…");
      await saveAll();
      return workspaceArchive("", true);
    });
    history.replaceState(null, "", "#gdrive=" + id);
    const link = location.origin + location.pathname + location.hash;
    let copied = false;
    try {
      await navigator.clipboard.writeText(link);
      copied = true;
    } catch {
      // Clipboard access can require a second gesture. Select the link for manual copying.
    }
    await ask(
      (copied ? "Link copied. " : "Copy the selected link. ") +
        "Saved to My Drive / " + destination.folderName + " / " + destination.name + ".",
      link, { ok: "Done", link: true },
    );
  } catch (error) {
    await ask(error instanceof TypeError ? "Could not reach Google Drive. Check your connection and try Share again." : error.message);
  } finally {
    driveStatus("");
  }
}

async function openLink(firstVisit = false) {
  if (!drive) return;
  pendingDownload?.abort();
  const id = new URLSearchParams(location.hash.slice(1)).get("gdrive");
  if (id === null) return openFromDocumentation();
  // Reloading a link just created here must keep any edits since the last upload.
  if (id === drive.ownedId() && !firstVisit) return;
  if (driveBusy && !pendingDownload) return;
  if (python.state === "running") {
    await ask("Stop the current Python run before opening a shared workspace.");
    return;
  }
  const controller = new AbortController();
  pendingDownload = controller;
  driveStatus("Opening shared files…");
  app.inert = true;
  let loaded = false;
  try {
    const timeout = AbortSignal.timeout(60000);
    const bytes = await drive.readSharedWorkspace(id, AbortSignal.any([controller.signal, timeout]));
    if (controller.signal.aborted) return;
    loaded = await importWorkspace(new Blob([bytes]), { shared: true, firstVisit, signal: controller.signal });
  } catch (error) {
    if (!controller.signal.aborted) {
      const message = error instanceof TypeError || error.name === "TimeoutError"
        ? "Could not reach Google Drive. Check your connection and reopen the link." : error.message;
      await ask(message, null, { signal: controller.signal });
    }
  } finally {
    if (pendingDownload === controller) {
      pendingDownload = null;
      if (!loaded && !controller.signal.aborted) {
        const previous = drive.ownedId();
        history.replaceState(null, "", previous ? "#gdrive=" + previous : location.pathname + location.search);
      }
      app.inert = false;
      driveStatus("");
      if (activeTab?.model) editor.focus();
    }
  }
}

/* Tabs and editor -------------------------------------------------------------------------- */

function createModel(path, value) {
  const uri = monaco.Uri.from({ scheme: "workspace", path: `/${path}` });
  monaco.editor.getModel(uri)?.dispose();
  const model = monaco.editor.createModel(value, languageOf(path), uri);
  model.onDidChangeContent(() => {
    const tab = tabs.find((candidate) => candidate.model === model);
    if (!tab) {
      return;
    }
    tab.parsing = null;
    inputs?.refresh(tab, 450);
    if (!tab.dirty) {
      tab.dirty = true;
      renderTabs();
    }
    clearTimeout(saveTimers.get(tab));
    saveTimers.set(tab, setTimeout(() => saveTab(tab), 700));
  });
  return model;
}

async function saveTab(tab) {
  clearTimeout(saveTimers.get(tab));
  saveTimers.delete(tab);
  if (!tab?.model || !tab.dirty) {
    return;
  }
  const version = tab.model.getVersionId();
  await workspace.write(tab.path, tab.model.getValue());
  if (!tab.model.isDisposed() && tab.model.getVersionId() === version) tab.dirty = false;
  renderTabs();
}

async function saveAll() {
  for (const tab of tabs) {
    if (tab.form?.dirty) await inputs.save(tab);
  }
  await Promise.all(tabs.filter((tab) => tab.dirty).map(saveTab));
}

function openFile(path, { activateTab = true } = {}) {
  if (workspace.isLinked(path)) return previewTable(path);
  const existing = tabs.find((tab) => tab.path === path && tab.kind !== "preview");
  if (existing) {
    if (activateTab) {
      activate(existing);
    }
    return existing;
  }
  const data = workspace.read(path);
  if (data === null) {
    return null;
  }
  let tab;
  if (isText(path, data)) {
    tab = { id: crypto.randomUUID(), kind: "file", path, model: createModel(path, new TextDecoder().decode(data)), dirty: false };
  } else {
    tab = { id: crypto.randomUUID(), kind: "binary", path };
  }
  tabs.push(tab);
  settings.recent = [path, ...(settings.recent ?? []).filter((item) => item !== path)].slice(0, 10);
  if (activateTab) {
    activate(tab);
  }
  renderTabs();
  storeSettings();
  return tab;
}

function openPage(kind) {
  let tab = tabs.find((candidate) => candidate.kind === kind);
  if (!tab) {
    tab = { id: kind, kind };
    tabs.unshift(tab);
  }
  activate(tab);
}

function activate(tab) {
  if (activeTab?.model && !activeTab.form && activeTab !== tab) {
    activeTab.view = editor.saveViewState();
  }
  const page = document.getElementById("page");
  if (activeTab?.form && !page.hidden) activeTab.form.scroll = page.scrollTop;
  activeTab = tab;
  applyLayout();
  inputs.refresh(tab);
  assistant.refresh();
  const editorNode = document.getElementById("editor");
  if (tab.model && !tab.form) {
    page.hidden = true;
    page.replaceChildren();
    editorNode.hidden = false;
    editor.setModel(tab.model);
    if (tab.view) {
      editor.restoreViewState(tab.view);
    }
    editor.focus();
    document.getElementById("language-status").textContent =
      { python: "Python", dssat: "DSSAT", markdown: "Markdown" }[tab.model.getLanguageId()] ?? "Plain text";
  } else {
    editorNode.hidden = true;
    page.hidden = false;
    editor.setModel(null);
    page.replaceChildren(tab.form?.root ?? renderPage(tab));
    page.scrollTop = tab.form?.scroll ?? 0;
    document.getElementById("language-status").textContent = "";
    document.getElementById("cursor-status").textContent = "";
  }
  if (tab.path) {
    selected = tab.path;
    let folder = folderOf(tab.path);
    while (folder) {
      expanded.add(folder);
      folder = folderOf(folder);
    }
    renderTree();
  }
  renderTabs();
  storeSettings();
}

async function closeTab(tab, focusNext = true) {
  if (focusNext && tab.form?.dirty) {
    if (!await ask(`Discard unsaved form edits to ${tab.path}?`, null, { ok: "Discard" })) return;
  }
  const index = tabs.indexOf(tab);
  if (index < 0) {
    return;
  }
  if (tab.dirty) {
    saveTab(tab);
  }
  tabs.splice(index, 1);
  if (tab.model) {
    setTimeout(() => tab.model.dispose(), 0);
  }
  if (activeTab === tab) {
    activeTab = null;
    const next = tabs[Math.min(index, tabs.length - 1)];
    if (next && focusNext) {
      activate(next);
    } else if (!next) {
      openPage("welcome");
    }
  }
  renderTabs();
  storeSettings();
}

function renderTabs() {
  const strip = document.getElementById("tabs");
  strip.replaceChildren(
    ...tabs.map((tab) => {
      const title =
        tab.kind === "welcome" ? "Home" : tab.kind === "inputs" ? "Inputs" : tab.kind === "help" ? "Help" : tab.kind === "about" ? "About" : tab.kind === "preview" ? `▦ ${baseName(tab.path)}` : baseName(tab.path);
      const node = element(
        "div",
        {
          class: `tab${tab === activeTab ? " active" : ""}${tab.dirty || tab.form?.dirty ? " dirty" : ""}`,
          role: "tab",
          title: tab.path ?? title,
          "aria-selected": String(tab === activeTab),
          onclick: () => activate(tab),
          onauxclick: (event) => {
            if (event.button === 1) {
              closeTab(tab);
            }
          },
        },
        element("span", { class: "tab-name", text: title }),
        element(
          "button",
          {
            type: "button",
            class: "tab-close",
            title: "Close",
            onclick: (event) => {
              event.stopPropagation();
              closeTab(tab);
            },
          },
          element("span", { text: "✕" }),
        ),
      );
      return node;
    }),
  );
  strip.querySelector(".tab.active")?.scrollIntoView({ block: "nearest", inline: "nearest" });
}

async function reloadChangedFiles(paths) {
  for (const tab of tabs) {
    if (!tab.model || !paths.includes(tab.path) || tab.dirty || tab.form?.dirty) {
      continue;
    }
    const text = workspace.readText(tab.path);
    if (text !== null && text !== tab.model.getValue()) {
      const wasForm = !!tab.form;
      tab.form = null;
      tab.model.pushEditOperations([], [{ range: tab.model.getFullModelRange(), text }], () => null);
      if (wasForm && activeTab === tab) activate(tab);
      tab.dirty = false;
    }
  }
  renderTabs();
}

/* Pages: home (examples), help, previews --------------------------------------------------- */

function renderPage(tab) {
  if (tab.kind === "inputs") return inputs.home();
  if (tab.kind === "welcome") {
    return renderWelcome();
  }
  if (tab.kind === "help") {
    return renderHelp();
  }
  if (tab.kind === "about") {
    return renderAbout();
  }
  if (tab.kind === "preview") {
    return renderTablePreview(tab.path);
  }
  return renderBinary(tab.path);
}

function renderWelcome() {
  const page = element("div", { class: "page-content" });
  page.append(
    element("h1", { text: IDE_NAME }),
    element("p", {
      class: "lead",
      text: DESKTOP
        ? `Run DSSAT crop models locally with CPython ${runtime.python}. Open an example or import a workspace ZIP, then review the code before choosing Run.`
        : "Run DSSAT crop models in your browser with Python. Files stay in your browser by default. " +
          "Share saves the whole workspace to your Google Drive for anyone with the link.",
    }),
    element(
      "div",
      { class: "quick-actions" },
      element("button", { type: "button", class: "primary", text: "New Python file", onclick: () => commands.newFile() }),
      element("button", { type: "button", text: "Open a file from your computer…", onclick: () => commands.openFromComputer() }),
      element("button", { type: "button", text: "Upload data (.WTH, .SOL, .CUL, .CSV…)", onclick: () => commands.upload() }),
      element("button", { type: "button", text: "Help", onclick: () => commands.showHelp() }),
      element("button", { type: "button", text: "Documentation ↗", onclick: () => window.open(DOCS, "_blank", "noopener") }),
    ),
  );

  const recent = (settings.recent ?? []).filter((path) => workspace.isFile(path)).slice(0, 8);
  if (recent.length) {
    page.append(
      element("h2", { text: "Recent files" }),
      element(
        "div",
        { class: "recent-list" },
        ...recent.map((path) => element("button", { type: "button", text: path, onclick: () => openFile(path) })),
      ),
    );
  }

  page.append(
    element("h2", { text: "Examples" }),
    element("p", {
      text:
        "Each example opens in examples/. If you need the sample inputs in data/, " +
        "choose File › Restore the example data.",
    }),
  );
  const filters = element("div", { class: "filters", role: "toolbar" });
  for (const [crop, label] of Object.entries(CROPS)) {
    filters.append(
      element("button", {
        type: "button",
        class: crop === cropFilter ? "active" : "",
        text: label,
        onclick: () => {
          cropFilter = crop;
          activate(activeTab);
        },
      }),
    );
  }
  page.append(filters);
  if (!examples.length) {
    page.append(element("p", { class: "panel-empty", text: "The examples could not be loaded." }));
  }
  for (const [topic, title] of Object.entries(TOPICS)) {
    const shown = examples.filter(
      (example) =>
        example.topic === topic &&
        (cropFilter === "all" || example.crop === cropFilter ||
          (example.crop === "all" && (!example.crops || example.crops.includes(cropFilter)))),
    );
    if (!shown.length) {
      continue;
    }
    page.append(
      element("h3", { text: title }),
      element(
        "div",
        { class: "example-grid" },
        ...shown.map((example) =>
          element(
            "button",
            { type: "button", class: "example-card", onclick: () => openExample(example) },
            element("span", { class: `example-icon crop-${example.crop}` }, icon(example.icon)),
            element("span", {
              class: `crop-tag crop-${example.crop}`,
              text: example.crops?.map((crop) => CROPS[crop]).join(", ") ?? CROPS[example.crop] ?? example.crop,
            }),
            element("span", { class: "example-title", text: example.title }),
            element("span", { class: "example-description", text: example.description }),
          ),
        ),
      ),
    );
  }
  return page;
}

function appendDesktopHelp(page) {
  page.append(
    element("h2", { text: "Running code" }),
    element("p", {
      text: `This app runs CPython ${runtime.python} locally. ${TRUST_NOTICE} ${FILE_ACCESS} ` +
        "Opening a file or importing a ZIP leaves the code idle until you choose Run.",
    }),
    element("h2", { text: "Files and workspaces" }),
    element("p", { text: "CSV and TSV files of 8 MiB or more are linked for this session. " +
      "Read them with open('linked/filename.csv') in Python and process rows in batches. " +
      "Save results outside linked/. ZIP and Drive exclude linked inputs. Reconnect them after a reload." }),
    element("p", {
      text: "Use File › Upload files to add inputs to the current workspace. Use paths like data/KSAS8101.WTH " +
        "in your scripts. To save a copy of all files, choose File › Download the workspace (.zip).",
    }),
    element("p", {
      text: "Importing a workspace ZIP replaces the current files. Choose Backup ZIP & Open to save your " +
        "existing files first, Discard & Open to replace them directly, or Escape to cancel.",
    }),
    element("h2", { text: "Plots and tables" }),
    element("p", { text: "Use plt.show() to view Matplotlib figures in Plots and display(table) to view data in Tables." }),
    element("h2", { text: "Included packages" }),
    element("p", { text: ["cropsimpy", ...(runtime.packages ?? [])].join(", ") }),
    element("p", {
      text: "To add a package, put a line like %pip install humanize before its first import. " +
        "You can also install a .whl file from your workspace. Extra packages last until Python restarts.",
    }),
    element("a", { href: DOCS, target: "_blank", rel: "noopener", text: "Read the cropsimpy documentation ↗" }),
  );
}

function appendWebHelp(page) {
  page.append(
    element("h2", { text: "How it works" }),
    element("p", {
      text:
        "Python runs in this browser with Pyodide (CPython compiled to WebAssembly) and the real " +
        "cropsimpy package. Files are kept in this browser. Use File to download a ZIP or import one.",
    }),
    element("h2", { text: "Sharing a workspace" }),
    element("p", {
      text:
        "Check all files for private data before choosing Share. Name the ZIP and choose a folder in My Drive. " +
        "The IDE creates the folder if needed, saves the ZIP " +
        "and copies a link anyone can open without signing in. Share again in this tab to update the same link. " +
        "You can rename the ZIP or change its folder without changing the link. " +
        "Local edits stay private until you share again. Change access or delete the ZIP in Drive to stop sharing.",
    }),
    element("p", {
      text:
        "Importing a ZIP or opening a Drive link replaces the workspace with just the archived files. " +
        "Backup ZIP & Open downloads your current files first. " +
        "Discard & Open replaces them without a backup. Press Escape to keep your current files. " +
        "Sharing your edits creates a new link to your own copy.",
    }),
    element("p", {
      text:
        "A file runs with the workspace as its working folder, so it opens data/KSAS8101.WTH by that " +
        "path. Files the code writes (to output/, for example) appear in the explorer.",
    }),
    element("h2", { text: "Plots and tables" }),
    element("p", {
      text:
        "Figures made with matplotlib (or with pandas' .plot()) appear in the Plots panel when the " +
        "code calls plt.show() and when it ends. display(table) shows a pandas DataFrame, a list of " +
        "dictionaries (like result.daily) or a dictionary in the Tables panel, where it can be " +
        "downloaded as CSV. display() exists only here: in plain Python, use print().",
    }),
    element("h2", { text: "Packages" }),
    element("p", {
      text:
        `Besides the standard library and cropsimpy: ${(runtime.packages ?? []).join(", ")}. A package ` +
        "is downloaded the first time a file imports it, which takes a few seconds.",
    }),
    element("p", {
      text:
        "Install other packages with a line like %pip install humanize in your code: pure-Python " +
        "packages from PyPI, and the packages Pyodide compiles for the browser (scikit-learn, " +
        "statsmodels, xarray…). They are installed only for this session, until Python restarts " +
        "or the page is reloaded; leave the line in the file and it installs them again.",
    }),
    element("h2", { text: "Your own data" }),
    element("p", {
      text:
        "Upload DSSAT files (.WTH, .SOL, .CUL, .ECO, .SPE, experiment files) or CSV files with " +
        "File > Upload, or by dropping them on the explorer, and open them from your code by their " +
        "path in the workspace. The examples in the Your own data section show how to build a " +
        "Weather from a CSV file.",
    }),
    element("h2", { text: "Downloading a file from the internet" }),
    element("p", {
      text:
        "Your code can download a file from a web address with pyfetch and save it in the " +
        "workspace. Use pyfetch: requests and urllib do not work in the browser.",
    }),
    element(
      "pre",
      { class: "help-code" },
      element("code", {
        text:
          "from pyodide.http import pyfetch\n\n" +
          'url = "https://raw.githubusercontent.com/DSSAT/dssat-csm-data/v4.8.6.0/Weather/UYLE7001.WTH"\n' +
          "response = await pyfetch(url)\n" +
          'with open("data/UYLE7001.WTH", "wb") as file:\n' +
          "    file.write(await response.bytes())",
      }),
    ),
    element("p", {
      text:
        "The browser downloads only from sites that allow other sites to read their files (CORS), " +
        "such as GitHub's raw files. From other sites, download the file to your computer " +
        "and upload it.",
    }),
    element("p", {}, "More in the ", element("a", { href: "../web-ide/", target: "_blank", rel: "noopener", text: "guide to the Web IDE" }), "."),
  );
}

function renderHelp() {
  const page = element("div", { class: "page-content" });
  const shortcuts = [
    ["Ctrl+Enter (Cmd+Enter on a Mac) or F5", "Run the file"],
    ["Shift+Enter", "Run the selection, or the line, in the namespace of the last run"],
    ["Ctrl+S", "Save (files are also saved as you type)"],
    ["Ctrl+O", "Open a file from your computer"],
    ["Ctrl+Shift+S", "Download the file"],
    ["Alt+N", "New file"],
    ["Ctrl+B / Ctrl+J", "Show or hide the side bar / the panel"],
    ["Ctrl+Space", "Suggestions, and show or hide their documentation; hover a name to read its own"],
    ["F1", "The editor's command palette"],
  ];
  page.append(element("h1", { text: "Help" }));
  if (DESKTOP) appendDesktopHelp(page);
  else appendWebHelp(page);
  page.append(element("h2", { text: "Keyboard" }));
  const table = element("table", { class: "shortcuts" });
  for (const [keys, action] of shortcuts) {
    const row = table.insertRow();
    row.insertCell().append(element("code", { text: keys }));
    row.insertCell().textContent = action;
  }
  page.append(table);
  page.append(
    element("h2", { text: "Stopping a run" }),
    element("p", {
      text: DESKTOP
        ? "Choose Stop to end a run. Use Run › Restart Python to start a new Python session."
        : "Stop interrupts the code. In browsers without cross-origin isolation it restarts Python. " +
          "The next run reloads any packages it needs.",
    }),
  );
  return page;
}

function renderAbout() {
  const version = /cropsimpy-([^-]+)-/.exec(runtime.wheel ?? "")?.[1] ?? "unknown";
  const link = (text, href) => element("a", { href, target: "_blank", rel: "noopener", text });
  const page = element("div", { class: "page-content" });
  page.append(
    element("h1", { text: "About cropsimpy" }),
    element("p", {
      class: "lead",
      text: "A Python implementation of the DSSAT Cropping System Model (DSSAT-CSM) with optional WebAssembly acceleration.",
    }),
  );
  const facts = element("table", { class: "shortcuts" });
  for (const [name, value] of [
    ["cropsimpy package", version],
    ...(runtime.ideVersion ? [[DESKTOP ? "Desktop IDE" : "Web IDE", runtime.ideVersion]] : []),
    ["Authors", "Joaquín Peraza and Gonzalo Rizzo"],
    ["License", "BSD 3-Clause"],
    DESKTOP
      ? ["Native Python", `CPython ${runtime.python}`]
      : ["Python in this page", `Pyodide ${runtime.pyodide ?? ""}: CPython compiled to WebAssembly`],
    ["Packages", ["cropsimpy", ...(runtime.packages ?? [])].join(", ")],
  ]) {
    const row = facts.insertRow();
    row.insertCell().append(element("strong", { text: name }));
    row.insertCell().textContent = value;
  }
  page.append(
    facts,
    element("h2", { text: "What it is" }),
    element("p", {
      text:
        "cropsimpy is a port, not a wrapper: it translates DSSAT-CSM, the Fortran crop simulation " +
        "model, into Python, and never calls the DSSAT executable. Its results are checked against " +
        "those of DSSAT-CSM v4.8.6.4, day by day and variable by variable, on the experiments " +
        "distributed with DSSAT. The IDE includes wheat, barley, maize, soybean and canola, with " +
        "their soil water and nitrogen balances.",
    }),
    element("p", {}, "Read the ", link("documentation", DOCS),
      DESKTOP ? " for the API and examples." : " for the API, with examples that run in the browser."),
    element("h2", { text: DESKTOP ? "This Desktop IDE" : "This Web IDE" }),
    element("p", {
      text: DESKTOP
        ? `The app keeps your workspace on this computer and runs scripts with native CPython. ${TRUST_NOTICE} ${FILE_ACCESS}`
        : "Python, cropsimpy and your code run in your browser. Files are saved locally by default. " +
          "The IDE loads Google Identity Services for optional Drive sharing. Only Share uploads your " +
          "workspace to Google Drive. Use File to download a private ZIP instead.",
    }),
    element("h2", { text: "Credits" }),
    element(
      "ul",
      {},
      element("li", {}, link("DSSAT-CSM", "https://github.com/DSSAT/dssat-csm-os"), ", by the DSSAT Foundation, BSD 3-Clause License: the model cropsimpy translates."),
      element("li", {}, link("DSSAT data", "https://github.com/DSSAT/dssat-csm-data"), ": the experiments, weather, soils and observations of the examples."),
      DESKTOP
        ? element("li", {}, link("CPython", "https://www.python.org/"), ", by the Python Software Foundation and contributors.")
        : element("li", {}, link("Pyodide", "https://pyodide.org"), " (Mozilla Public License 2.0), with numpy, pandas, matplotlib, scipy and jedi, each under its own license."),
      element("li", {}, link("Monaco Editor", "https://github.com/microsoft/monaco-editor"), " (MIT License), the editor of Visual Studio Code."),
      element("li", {}, "The full list: ", link("third-party notices", "../_runtime/THIRD-PARTY.txt"), "."),
    ),
    element("p", {
      text:
        "cropsimpy is an independent project. It is not affiliated with, sponsored by or endorsed " +
        "by the DSSAT Foundation.",
    }),
  );
  return page;
}

function renderBinary(path) {
  const page = element("div", { class: "file-preview" });
  const data = workspace.read(path) ?? new Uint8Array();
  const type = IMAGE_TYPES[extension(path)];
  page.append(element("h2", { text: path }));
  if (type) {
    page.append(element("img", { alt: path, src: URL.createObjectURL(new Blob([data], { type })) }));
  } else {
    page.append(element("p", { text: `A binary file of ${data.length.toLocaleString()} bytes.` }));
  }
  page.append(
    element("p", {}, element("button", { type: "button", class: "icon-button", text: "Download", onclick: () => downloadPath(path) })),
  );
  return page;
}

function renderTablePreview(path) {
  const page = element("div", { class: "file-preview" });
  let text = workspace.readText(path) ?? "";
  page.append(element("h2", { text: path }));
  if (workspace.isLinked(path)) {
    const size = (workspace.linkedFile(path).size / 1024 ** 2).toFixed(1);
    page.append(element("p", { text: `${size} MiB · Local preview. Python can read the full file at ${path}. ` +
      "Link it again after reopening the IDE. ZIP and Drive exclude this input." }));
    const lastBreak = Math.max(text.lastIndexOf("\n"), text.lastIndexOf("\r"));
    if (lastBreak > 0) text = text.slice(0, lastBreak);
  }
  const rows = parseCsv(text, 1000);
  if (!rows.length) {
    page.append(element("p", { text: "The file is empty." }));
    return page;
  }
  page.append(
    element("p", { class: "lead", text: `${rows.length - 1} rows shown${rows.length > 1000 ? " (the first 1000)" : ""}` }),
    renderTable(rows[0], rows.slice(1)),
  );
  return page;
}

function previewTable(path) {
  let tab = tabs.find((candidate) => candidate.kind === "preview" && candidate.path === path);
  if (!tab) {
    tab = { id: crypto.randomUUID(), kind: "preview", path };
    tabs.push(tab);
  }
  activate(tab);
  return tab;
}

async function openExample(example) {
  const path = `examples/${example.file}`;
  if (!workspace.exists(path)) {
    const response = await fetch(new URL(example.file, EXAMPLES));
    await workspace.write(path, await response.text());
  }
  expanded.add("examples");
  openFile(path);
}

/* Running code ----------------------------------------------------------------------------- */

function consoleNode() {
  return document.getElementById("console");
}

function write(text, className = "") {
  const node = consoleNode();
  node.querySelector(".console-empty")?.remove();
  let span = node.lastElementChild;
  if (!span || span.dataset.kind !== className || span.classList.contains("console-run")) {
    span = element("span", { class: className });
    span.dataset.kind = className;
    node.append(span);
  }
  appendOutput(span, text);
  if (node.textContent.length > 400000) {
    while (node.textContent.length > 300000 && node.firstChild) {
      node.firstChild.remove();
    }
  }
  node.scrollTop = node.scrollHeight;
}

function logInfo(text) {
  const node = consoleNode();
  node.querySelector(".console-empty")?.remove();
  node.append(element("div", { class: "console-run", text }));
  node.scrollTop = node.scrollHeight;
}

function setBadge(panel, count) {
  const badge = document.querySelector(`[data-panel="${panel}"] .badge`);
  badge.hidden = !count;
  badge.textContent = count || "";
}

function showPanel(name, reveal = true) {
  if (reveal && panelAvailable()) settings.panel = true;
  settings.panelTab = name;
  applyLayout();
  for (const tab of document.querySelectorAll(".panel-tab")) {
    tab.classList.toggle("active", tab.dataset.panel === name);
  }
  for (const body of document.querySelectorAll("[data-panel-body]")) {
    body.hidden = body.dataset.panelBody !== name;
  }
  if (name !== "console") {
    setBadge(name, 0);
  }
  storeSettings();
}

function addFigure(png, source) {
  figureCount += 1;
  const plots = document.getElementById("plots");
  plots.querySelector(".panel-empty")?.remove();
  const url = URL.createObjectURL(new Blob([png], { type: "image/png" }));
  const name = `${(source ?? "figure").replace(/\.py$/, "").replaceAll("/", "_")}-${figureCount}.png`;
  const card = element(
    "div",
    { class: "plot-card" },
    element("img", { src: url, alt: `Figure ${figureCount}`, onclick: () => showLightbox(url) }),
    element(
      "div",
      { class: "card-bar" },
      element("span", { class: "card-title", text: `${source ?? ""} · figure ${figureCount}` }),
      element("button", { type: "button", class: "icon-button", text: "Save to workspace", onclick: () => saveFigure(png, name) }),
      element("button", { type: "button", class: "icon-button", text: "Download", onclick: () => download(name, png, "image/png") }),
      element("button", { type: "button", class: "icon-button", text: "✕", title: "Remove", onclick: () => card.remove() }),
    ),
  );
  plots.prepend(card);
  if (settings.panelTab !== "plots") {
    const badge = document.querySelector('[data-panel="plots"] .badge');
    setBadge("plots", Number(badge.textContent || 0) + 1);
  }
}

async function saveFigure(png, name) {
  const path = workspace.freePath(`output/${name}`);
  await workspace.write(path, png);
  expanded.add("output");
  renderTree();
  logInfo(`Saved ${path}`);
}

function addTable(table, source) {
  const tables = document.getElementById("tables");
  tables.querySelector(".panel-empty")?.remove();
  const title = table.title || "Table";
  const note =
    table.total_rows > table.rows.length ? `, first ${table.rows.length} of ${table.total_rows} rows` : `, ${table.rows.length} rows`;
  const card = element(
    "div",
    { class: "table-card" },
    element(
      "div",
      { class: "card-bar" },
      element("span", { class: "card-title", text: `${title} · ${source ?? ""}${note}` }),
      element("button", {
        type: "button",
        class: "icon-button",
        text: "Download CSV",
        onclick: () => download(`${title.replace(/[^\w.-]+/g, "_")}.csv`, tableToCsv(table), "text/csv"),
      }),
      element("button", { type: "button", class: "icon-button", text: "✕", title: "Remove", onclick: () => card.remove() }),
    ),
    element("div", { class: "table-scroll" }, renderTable(table.columns, table.rows)),
  );
  tables.prepend(card);
  if (settings.panelTab !== "tables") {
    const badge = document.querySelector('[data-panel="tables"] .badge');
    setBadge("tables", Number(badge.textContent || 0) + 1);
  }
}

function showLightbox(url) {
  const box = document.getElementById("lightbox");
  box.replaceChildren(element("img", { src: url, alt: "Figure" }));
  box.hidden = false;
}

async function runPath(path) {
  const tab = openFile(path);
  if (tab?.model) {
    await runCode(tab.model.getValue(), path, true);
  }
}

async function runCode(code, filename, fresh, { signal, agent = false } = {}) {
  if (python.state === "running") {
    logInfo("A run is in progress: wait for it to end, or stop it.");
    return;
  }
  try {
    await saveAll();
  } catch (error) {
    if (signal) throw error;
    await ask(error.message);
    return;
  }
  signal?.throwIfAborted();
  if (python.state === "running") return;
  if (signal && !DESKTOP && runtime.cropyEndpoint === publicChat) {
    const unchanged = runGuard(workspace, tabs, filename, code);
    const approved = await reviewPython(filename, code, signal);
    signal.throwIfAborted();
    if (!approved || python.state === "running" || !unchanged()) {
      if (approved) logInfo("Workspace changed during review. Request a new run.");
      assistant.stopRun(); // Abort the whole agent task, including any queued calls.
      return;
    }
  }
  if (workspace.exists(filename)) lastRunFile = filename;
  const before = { figures: figureCount };
  let tables = 0;
  const onTable = () => {
    tables += 1;
  };
  python.addEventListener("table", onTable);
  showPanel(settings.panelTab === "plots" || settings.panelTab === "tables" ? settings.panelTab : "console");
  logInfo(`▶ ${fresh ? "Running" : "Running a selection of"} ${filename}   ${new Date().toLocaleTimeString()}`);
  let result, output = "";
  const onOutput = ({ detail }) => {
    output = (output + detail.text).slice(-4096);
  };
  const stop = () => python.stop();
  if (signal) python.addEventListener("output", onOutput);
  signal?.addEventListener("abort", stop, { once: true });
  const checkOutputs = signal ? workspace.guardAgentRun(tabs) : null;
  try {
    result = await python.run({ code, filename, files: workspace.snapshot(), linked: workspace.linkedFiles(), fresh, agent });
  } finally {
    python.removeEventListener("table", onTable);
    python.removeEventListener("output", onOutput);
    signal?.removeEventListener("abort", stop);
  }
  signal?.throwIfAborted();
  if (checkOutputs && result.type === "done") {
    try {
      checkOutputs(result);
    } catch (error) {
      result = { type: "error", text: error.message, seconds: result.seconds };
    }
  }
  if (result.type === "done") {
    const changed = Object.keys(result.changed ?? {});
    if (changed.length) {
      await workspace.writeMany(result.changed);
      for (const path of changed) {
        let folder = folderOf(path);
        while (folder) {
          expanded.add(folder);
          folder = folderOf(folder);
        }
      }
    }
    if (result.deleted?.length) {
      await workspace.removeMany(result.deleted);
    }
    renderTree();
    await reloadChangedFiles(changed);
    const notes = [];
    if (figureCount > before.figures) {
      notes.push(`${figureCount - before.figures} figure${figureCount - before.figures > 1 ? "s" : ""}`);
    }
    if (tables) {
      notes.push(`${tables} table${tables > 1 ? "s" : ""}`);
    }
    if (changed.length) {
      notes.push(`${changed.length} file${changed.length > 1 ? "s" : ""} written`);
    }
    write(`✓ Finished in ${result.seconds.toFixed(result.seconds < 10 ? 2 : 1)} s${notes.length ? ` · ${notes.join(", ")}` : ""}\n`, "console-ok");
    if (figureCount > before.figures && settings.panelTab === "console") {
      showPanel("plots");
    } else if (tables && settings.panelTab === "console" && figureCount === before.figures) {
      showPanel("tables");
    }
  } else {
    write(`${result.text}\n`, "console-error");
    if (/ModuleNotFoundError/.test(result.text)) {
      write(
        DESKTOP
          ? `Included packages are ${["cropsimpy", ...(runtime.packages ?? [])].join(", ")}. ` +
            "To add another package, put a line like %pip install humanize before the import.\n"
          : `Available packages: ${(runtime.packages ?? []).join(", ")}, and the standard library. ` +
            "Install others for this session with a line like %pip install humanize.\n",
        "console-stderr",
      );
    }
    showPanel("console");
    highlightError(result.text, filename);
  }
  if (signal && result.stopped) throw new DOMException("Stopped.", "AbortError");
  return { ok: result.type === "done", seconds: result.seconds, output, error: result.text?.slice(-2500) ?? "",
    figures: figureCount - before.figures, tables, changed: Object.keys(result.changed ?? {}),
    ...(agent && result.evidence ? { evidence: result.evidence } : {}) };
}

function highlightError(text, filename) {
  const matches = [...text.matchAll(new RegExp(`File "${filename.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}", line (\\d+)`, "g"))];
  const tab = tabs.find((candidate) => candidate.path === filename);
  if (!matches.length || !tab?.model) {
    return;
  }
  const line = Number(matches.at(-1)[1]);
  const message = text.trim().split("\n").at(-1);
  monaco.editor.setModelMarkers(tab.model, "python", [
    {
      startLineNumber: line,
      endLineNumber: line,
      startColumn: 1,
      endColumn: tab.model.getLineMaxColumn(line),
      message,
      severity: monaco.MarkerSeverity.Error,
    },
  ]);
  if (tab === activeTab) {
    editor.revealLineInCenterIfOutsideViewport(line);
  }
}

function clearMarkers() {
  for (const tab of tabs) {
    if (tab.model) {
      monaco.editor.setModelMarkers(tab.model, "python", []);
    }
  }
}

function setupPython() {
  const status = document.getElementById("python-status");
  python.addEventListener("state", ({ detail }) => {
    status.className = `status-item python-${detail.state === "stopped" ? "error" : detail.state}`;
    let text = detail.text;
    if (detail.state === "ready") {
      text = DESKTOP ? "Native CPython ready" : "Python ready";
    }
    status.querySelector(".text").textContent = text;
    const running = detail.state === "running";
    document.querySelectorAll('[data-command="stop"]').forEach((button) => {
      button.disabled = !running;
    });
    applyLayout();
    if (detail.state === "ready") inputs?.refresh(activeTab);
    clearInterval(runTimer);
    if (running) {
      runStarted = runStarted || performance.now();
      runTimer = setInterval(() => {
        const seconds = Math.round((performance.now() - runStarted) / 1000);
        if (seconds >= 2) {
          status.querySelector(".text").textContent = `${detail.text} ${seconds} s`;
        }
      }, 1000);
    } else {
      runStarted = 0;
    }
  });
  python.addEventListener("output", ({ detail }) => {
    write(detail.text, detail.stream === "stderr" ? "console-stderr" : "");
  });
  python.addEventListener("figure", ({ detail }) => addFigure(detail.png, lastRunFile));
  python.addEventListener("table", ({ detail }) => addTable(detail.table, lastRunFile));
  python.start();
}

/* Monaco: editor, DSSAT syntax, completions, help --------------------------------------------- */

function loadMonaco() {
  return new Promise((resolve, reject) => {
    self.MonacoEnvironment = { getWorkerUrl: () => new URL("monaco/editor.worker.js", RUNTIME).href };
    const script = document.createElement("script");
    script.src = new URL("monaco/vs/loader.js", RUNTIME).href;
    script.onload = () => {
      window.require.config({ paths: { vs: new URL("monaco/vs", RUNTIME).href.replace(/\/$/, "") } });
      window.require(["vs/editor/editor.main"], () => resolve(window.monaco), reject);
    };
    script.onerror = () => reject(new Error("The editor could not be loaded"));
    document.head.append(script);
  });
}

function registerLanguages() {
  monaco.languages.register({ id: "dssat" });
  monaco.languages.setMonarchTokensProvider("dssat", {
    tokenizer: {
      root: [
        [/^!.*$/, "comment"],
        [/^[*$].*$/, "keyword"],
        [/^@.*$/, "type"],
        [/-99(\.0*)?\b/, "comment"],
        [/-?\d+(\.\d*)?|\.\d+/, "number"],
      ],
    },
  });

  const kinds = monaco.languages.CompletionItemKind;
  const kindOf = {
    module: kinds.Module,
    class: kinds.Class,
    instance: kinds.Variable,
    function: kinds.Function,
    param: kinds.Variable,
    path: kinds.File,
    keyword: kinds.Keyword,
    property: kinds.Property,
    statement: kinds.Variable,
  };
  const request = (model, position) => ({
    code: model.getValue(),
    line: position.lineNumber,
    column: position.column - 1,
    filename: model.uri.path.slice(1),
  });
  monaco.languages.registerCompletionItemProvider("python", {
    triggerCharacters: ["."],
    async provideCompletionItems(model, position) {
      const query = request(model, position);
      const items = await python.ask("complete", query);
      if (!items) {
        return { suggestions: [] };
      }
      const word = model.getWordUntilPosition(position);
      const range = new monaco.Range(position.lineNumber, word.startColumn, position.lineNumber, word.endColumn);
      return {
        suggestions: items.map((item, index) => ({
          // The type goes in the label: as the detail, it would open the documentation panel
          // of a name that has none.
          label: { label: item.name, description: item.detail },
          query,
          kind: kindOf[item.type] ?? kinds.Text,
          insertText: item.name,
          range,
          sortText: String(index).padStart(4, "0"),
        })),
      };
    },
    async resolveCompletionItem(item) {
      const doc = await python.ask("describe", { ...item.query, name: item.insertText }, 4000);
      return doc ? { ...item, documentation: { value: doc } } : item;
    },
  });
  monaco.languages.registerHoverProvider("python", {
    async provideHover(model, position) {
      if (!model.getWordAtPosition(position)) {
        return null;
      }
      const help = await python.ask("help", request(model, position), 4000);
      if (!help?.doc) {
        return null;
      }
      return { contents: [{ value: `**${help.name}**` }, { value: help.doc }] };
    },
  });
  monaco.languages.registerSignatureHelpProvider("python", {
    signatureHelpTriggerCharacters: ["(", ","],
    async provideSignatureHelp(model, position) {
      const signatures = await python.ask("signatures", request(model, position), 4000);
      if (!signatures?.length) {
        return null;
      }
      return {
        value: {
          signatures: signatures.map((signature) => ({
            label: signature.label,
            documentation: { value: signature.doc },
            parameters: signature.parameters.map((label) => ({ label })),
          })),
          activeSignature: 0,
          activeParameter: Math.max(0, signatures[0].index ?? 0),
        },
        dispose() {},
      };
    },
  });
}

function createEditor() {
  editor = monaco.editor.create(document.getElementById("editor"), {
    model: null,
    automaticLayout: false,
    fontSize: 15,
    fontFamily: 'ui-monospace, "Cascadia Code", Menlo, Consolas, "DejaVu Sans Mono", monospace',
    minimap: { enabled: true, renderCharacters: false },
    rulers: [100],
    scrollBeyondLastLine: false,
    tabSize: 4,
    insertSpaces: true,
    wordBasedSuggestions: "currentDocument",
    quickSuggestions: { other: true, comments: false, strings: false },
    renderWhitespace: "selection",
    smoothScrolling: true,
    stickyScroll: { enabled: true },
  });
  // Show the documentation of the selected suggestion. Monaco has no option for its initial state;
  // Ctrl+Space, or the arrow of the suggestion, still hides it.
  editor.getContribution("editor.contrib.suggestController")?.widget?.value?._setDetailsVisible?.(true);
  editor.addCommand(monaco.KeyMod.CtrlCmd | monaco.KeyCode.Enter, () => commands.runFile());
  // On a Mac CtrlCmd is Cmd: let Ctrl+Enter run too.
  editor.addCommand(monaco.KeyMod.WinCtrl | monaco.KeyCode.Enter, () => commands.runFile());
  editor.addCommand(monaco.KeyCode.F5, () => commands.runFile());
  editor.addCommand(monaco.KeyMod.Shift | monaco.KeyCode.Enter, () => commands.runSelection());
  editor.addCommand(monaco.KeyMod.CtrlCmd | monaco.KeyCode.KeyS, () => commands.save());
  editor.addAction({
    id: "cropsimpy.run",
    label: "Run this file",
    contextMenuGroupId: "navigation",
    contextMenuOrder: 0,
    run: () => commands.runFile(),
  });
  editor.addAction({
    id: "cropsimpy.runSelection",
    label: "Run the selection or line",
    contextMenuGroupId: "navigation",
    contextMenuOrder: 0.1,
    run: () => commands.runSelection(),
  });
  editor.onDidChangeCursorPosition(({ position }) => {
    document.getElementById("cursor-status").textContent = `Ln ${position.lineNumber}, Col ${position.column}`;
  });
  editor.onDidChangeModelContent(() => clearMarkers());
}

/* Commands --------------------------------------------------------------------------------- */

const commands = {
  async newFile() {
    const folder = targetFolder();
    const proposal = workspace.freePath(`${folder ? `${folder}/` : ""}untitled.py`);
    const answer = await ask("Name of the new file", proposal);
    if (!answer) {
      return;
    }
    await attempt(async () => {
      const path = cleanPath(answer);
      if (workspace.exists(path)) {
        throw new Error(`${path} already exists`);
      }
      await workspace.write(path, path.endsWith(".py") ? "" : "");
      renderTree();
      openFile(path);
    });
  },
  async newFolder() {
    const folder = targetFolder();
    const answer = await ask("Name of the new folder", workspace.freePath(`${folder ? `${folder}/` : ""}folder`));
    if (!answer) {
      return;
    }
    await attempt(async () => {
      const path = await workspace.createFolder(answer);
      expanded.add(path);
      selected = path;
      renderTree();
    });
  },
  openFromComputer() {
    document.getElementById("open-input").click();
  },
  upload() {
    document.getElementById("upload-input").click();
  },
  async save() {
    if (activeTab?.form) return attempt(() => inputs.save(activeTab));
    if (activeTab?.model) {
      activeTab.dirty = true;
      await saveTab(activeTab);
    }
  },
  async downloadFile() {
    if (activeTab?.form && await attempt(() => inputs.save(activeTab)) === null) return;
    if (activeTab?.path) {
      if (activeTab.model) {
        download(baseName(activeTab.path), activeTab.model.getValue(), "text/plain");
      } else {
        downloadPath(activeTab.path);
      }
    }
  },
  async downloadWorkspace() {
    if (await attempt(saveAll) !== null) downloadFolder("");
  },
  shareDrive,
  importWorkspace() {
    if (driveBusy) return;
    document.getElementById("import-input").click();
  },
  async restoreData() {
    const confirmed = await ask("Put back the example files of data/ as they were distributed? Changes you made to them are lost.");
    if (confirmed) {
      if (await attempt(saveAll) === null) return;
      await seedData();
      await reloadChangedFiles(workspace.files().filter((path) => path.startsWith("data/")));
      renderTree();
      logInfo("The example data was restored.");
    }
  },
  async resetWorkspace() {
    if (driveBusy) return;
    const confirmed = await ask("Delete every file of the workspace and start again with the example data? Download the workspace first if you want to keep it.");
    if (!confirmed) {
      return;
    }
    for (const tab of [...tabs]) {
      if (tab.path) {
        closeTab(tab, false);
      }
    }
    assistant.reset();
    await workspace.clear();
    disconnectWorkspace();
    await seedData();
    await workspace.write("main.py", STARTER);
    settings.recent = [];
    renderTree();
    openPage("welcome");
  },
  runFile() {
    if (!panelAvailable()) {
      logInfo("Open a Python file to run it.");
      return;
    }
    if (activeTab.model.getLanguageId() !== "python") {
      logInfo(`${activeTab.path} is not a Python file.`);
      return;
    }
    runCode(activeTab.model.getValue(), activeTab.path, true);
  },
  runSelection() {
    if (!panelAvailable() || activeTab.model.getLanguageId() !== "python") {
      return;
    }
    const selection = editor.getSelection();
    let code;
    if (selection.isEmpty()) {
      const line = selection.positionLineNumber;
      code = activeTab.model.getLineContent(line);
      const next = Math.min(line + 1, activeTab.model.getLineCount());
      editor.setPosition({ lineNumber: next, column: activeTab.model.getLineMaxColumn(next) });
    } else {
      code = activeTab.model.getValueInRange(selection);
    }
    if (code.trim()) {
      runCode(dedent(code), activeTab.path, false);
    }
  },
  stop() {
    if (!assistant.stopRun()) python.stop();
  },
  restartPython() {
    assistant.stopRun();
    python.restart();
    logInfo("Python restarted.");
  },
  showInputs() {
    if (innerWidth <= 720) settings.sidebar = false;
    openPage("inputs");
  },
  toggleAssistant() {
    assistant.toggle();
  },
  showWelcome() {
    openPage("welcome");
  },
  showHelp() {
    openPage("help");
  },
  showAbout() {
    openPage("about");
  },
  toggleSidebar() {
    settings.sidebar = settings.sidebar === false;
    applyLayout();
    storeSettings();
  },
  togglePanel() {
    if (!panelAvailable()) return;
    settings.panel = settings.panel === false;
    applyLayout();
    storeSettings();
  },
  toggleTheme() {
    settings.theme = document.documentElement.dataset.theme === "light" ? "dark" : "light";
    applyTheme();
    storeSettings();
  },
  clearPanel() {
    const name = settings.panelTab ?? "console";
    const body = document.querySelector(`[data-panel-body="${name}"]`);
    body.replaceChildren();
    setBadge(name, 0);
  },
  collapseAll() {
    expanded.clear();
    renderTree();
    storeSettings();
  },
};

function dedent(code) {
  const lines = code.split("\n");
  const indents = lines.filter((line) => line.trim()).map((line) => line.match(/^\s*/)[0].length);
  const cut = Math.min(...indents);
  return lines.map((line) => line.slice(cut)).join("\n");
}

function setupCommands() {
  document.addEventListener("click", (event) => {
    const button = event.target.closest("[data-command]");
    if (button && !button.disabled) {
      closeMenus();
      commands[button.dataset.command]?.();
      return;
    }
    const menuButton = event.target.closest("[data-menu]");
    if (menuButton) {
      const items = document.querySelector(`[data-menu-items="${menuButton.dataset.menu}"]`);
      const wasOpen = !items.hidden;
      closeMenus();
      if (!wasOpen) {
        items.hidden = false;
        menuButton.setAttribute("aria-expanded", "true");
      }
      return;
    }
    if (!event.target.closest(".menu-items")) {
      closeMenus();
    }
  });
  document.addEventListener("mouseover", (event) => {
    const menuButton = event.target.closest("[data-menu]");
    const open = document.querySelector(".menu-items:not([hidden]):not(.floating)");
    if (menuButton && open && open.dataset.menuItems !== menuButton.dataset.menu) {
      closeMenus();
      document.querySelector(`[data-menu-items="${menuButton.dataset.menu}"]`).hidden = false;
      menuButton.setAttribute("aria-expanded", "true");
    }
  });
  document.querySelector('[data-view="explorer"]').addEventListener("click", () => commands.toggleSidebar());
  for (const tab of document.querySelectorAll(".panel-tab")) {
    tab.addEventListener("click", () => showPanel(tab.dataset.panel));
  }
  document.getElementById("lightbox").addEventListener("click", (event) => {
    event.currentTarget.hidden = true;
  });

  document.getElementById("open-input").addEventListener("change", async (event) => {
    const [file] = event.target.files;
    event.target.value = "";
    if (!file) {
      return;
    }
    if (shouldLink(file)) return attempt(() => uploadFiles([file], ""));
    const path = workspace.freePath(cleanPath(file.name));
    await workspace.write(path, await readUpload(file));
    renderTree();
    openFile(path);
  });
  document.getElementById("upload-input").addEventListener("change", async (event) => {
    const files = [...event.target.files];
    event.target.value = "";
    await attempt(() => uploadFiles(files));
  });
  document.getElementById("import-input").addEventListener("change", async (event) => {
    const [file] = event.target.files;
    event.target.value = "";
    if (file && !driveBusy) {
      if (python.state === "running") {
        await ask("Stop the current Python run before importing a workspace.");
        return;
      }
      app.inert = true;
      try {
        await attempt(() => importWorkspace(file));
      } finally {
        app.inert = false;
        if (activeTab?.model) editor.focus();
      }
    }
  });

  document.addEventListener("keydown", (event) => {
    if (app.inert) return;
    const ctrl = event.ctrlKey || event.metaKey;
    const key = event.key.toLowerCase();
    if (event.key === "Escape") {
      closeMenus();
      document.getElementById("lightbox").hidden = true;
    }
    if (ctrl && !event.shiftKey && key === "s") {
      event.preventDefault();
      commands.save();
    } else if (ctrl && event.shiftKey && key === "s") {
      event.preventDefault();
      commands.downloadFile();
    } else if (ctrl && key === "o") {
      event.preventDefault();
      commands.openFromComputer();
    } else if (ctrl && key === "b") {
      event.preventDefault();
      commands.toggleSidebar();
    } else if (ctrl && key === "j") {
      event.preventDefault();
      commands.togglePanel();
    } else if (event.altKey && key === "n") {
      event.preventDefault();
      commands.newFile();
    } else if ((ctrl && key === "enter") || event.key === "F5") {
      if (!event.target.closest(".monaco-editor")) {
        event.preventDefault();
        commands.runFile();
      }
    }
  });

  // Files dropped anywhere on the window are uploaded.
  let dragDepth = 0;
  const hasFiles = (event) => [...(event.dataTransfer?.types ?? [])].includes("Files");
  window.addEventListener("dragenter", (event) => {
    if (hasFiles(event)) {
      dragDepth += 1;
      document.getElementById("drop-hint").hidden = false;
    }
  });
  window.addEventListener("dragleave", (event) => {
    if (hasFiles(event)) {
      dragDepth = Math.max(0, dragDepth - 1);
      if (!dragDepth) {
        hideDropHint();
      }
    }
  });
  window.addEventListener("dragover", (event) => {
    if (hasFiles(event)) {
      event.preventDefault();
    }
  });
  window.addEventListener("drop", async (event) => {
    if (hasFiles(event)) {
      event.preventDefault();
      dragDepth = 0;
      hideDropHint();
      if (app.inert) return;
      await attempt(() => uploadFiles(event.dataTransfer.files));
    }
  });
  window.addEventListener("beforeunload", () => {
    for (const tab of tabs) {
      if (tab.dirty) {
        saveTab(tab);
      }
    }
  });
}

function hideDropHint() {
  document.getElementById("drop-hint").hidden = true;
}

function closeMenus() {
  document.querySelectorAll(".menu-items").forEach((menu) => {
    menu.hidden = true;
  });
  document.querySelectorAll("[data-menu]").forEach((button) => button.removeAttribute("aria-expanded"));
}

/* Start ------------------------------------------------------------------------------------ */

async function main() {
  app.inert = true;
  if (DESKTOP) setupDesktop();
  applyTheme();
  applyLayout();
  setupSashes();
  setupCommands();
  setupPython();

  workspace = await Workspace.open();
  const firstVisit = workspace.isEmpty;
  const [manifest, examplesResponse] = await Promise.all([
    fetchRuntime("runtime.json"),
    fetch(new URL("examples.json", EXAMPLES)).catch(() => null),
  ]);
  runtime = await manifest.json();
  examples = examplesResponse?.ok ? (await examplesResponse.json()).examples : [];
  // The manifest is needed for help and documentation examples, even in a custom workspace.
  // Only a new, unlinked workspace should start with the bundled files.
  if (firstVisit && (DESKTOP || !new URLSearchParams(location.hash.slice(1)).has("gdrive"))) {
    await seedData();
    await workspace.write("main.py", STARTER);
  }
  setupExplorer();
  renderTree();

  monaco = await loadMonaco();
  applyTheme();
  registerLanguages();
  createEditor();
  inputs = inputTabs({ workspace, python, tabs, active: () => activeTab, activate, openFile, ask, attempt,
    renderTabs, saveTab, editor, upload: commands.openFromComputer });
  assistant = createAssistant({ workspace, tabs, active: () => activeTab, editor, inputs, isText,
    openFile, python, runCode, saveTab, saveAll, runtime, examples });
  window.addEventListener("beforeunload", (event) => {
    if (tabs.some(tab => tab.form?.dirty)) {
      event.preventDefault();
      event.returnValue = true;
    }
  });

  for (const item of settings.tabs ?? []) {
    if (item === "welcome" || item === "inputs" || item === "help" || item === "about") {
      tabs.push({ id: item, kind: item });
    } else if (workspace.isFile(item)) {
      openFile(item, { activateTab: false });
    }
  }
  if (!tabs.some((tab) => tab.kind === "welcome")) {
    tabs.unshift({ id: "welcome", kind: "welcome" });
  }
  const active = tabs.find((tab) => (tab.path ?? tab.kind) === settings.active) ?? tabs[0];
  activate(active);
  if (firstVisit && workspace.isFile("main.py")) {
    openFile("main.py", { activateTab: false });
  }
  showPanel(settings.panelTab ?? "console", false);
  if (!consoleNode().childElementCount) {
    consoleNode().append(
      element("div", { class: "console-empty", text: "Output of your code appears here. Run a file with Ctrl+Enter." }),
    );
  }
  document.getElementById("plots").append(element("div", { class: "panel-empty", text: "Figures appear here when your code calls plt.show(), or when it ends with figures open." }));
  document.getElementById("tables").append(element("div", { class: "panel-empty", text: "Tables appear here when your code calls display(table)." }));
  workspace.addEventListener("change", () => {
    renderTree();
    assistant.refresh();
    if (activeTab?.kind === "inputs") {
      document.getElementById("page").replaceChildren(inputs.home());
    }
  });
  app.classList.remove("loading");
  app.inert = false;
  editor.layout();
  // Native Python must never receive workspace or code input from a URL.
  if (!DESKTOP) {
    driveStatus("");
    window.addEventListener("hashchange", () => openLink());
    await openLink(firstVisit);
  }
}

/* Examples sent by the documentation ---------------------------------------------------------- */

/**
 * Open and run an example that the documentation's "Run on the Web IDE" button sent.
 *
 * The button opens /ide/#code=…&name=…&source=…, with the code in base64url (UTF-8). The code
 * becomes docs/<name>.py, and its input files, which the documentation finds in the working
 * folder, are read from data/: "KSAS8101.WTH" becomes "data/KSAS8101.WTH".
 */
async function openFromDocumentation() {
  if (DESKTOP) return;
  const parameters = new URLSearchParams(location.hash.slice(1));
  const encoded = parameters.get("code");
  if (encoded === null) {
    return;
  }
  history.replaceState(null, "", location.pathname + location.search);
  let code;
  try {
    const binary = atob(encoded.replace(/-/g, "+").replace(/_/g, "/"));
    code = new TextDecoder().decode(Uint8Array.from(binary, (character) => character.charCodeAt(0)));
  } catch {
    logInfo("The example sent by the documentation could not be read.");
    return;
  }

  const used = [];
  for (const name of runtime.files ?? []) {
    const escaped = name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    const pattern = new RegExp(`(["'])${escaped}\\1`, "g");
    if (pattern.test(code)) {
      used.push(name);
      code = code.replace(pattern, `$1data/${name}$1`);
    }
  }
  // Put back the input files the example needs, if they were deleted from data/.
  const missing = {};
  await Promise.all(
    used
      .filter((name) => !workspace.exists(`data/${name}`))
      .map(async (name) => {
        const file = await fetchRuntime(`files/${name}`);
        missing[`data/${name}`] = new Uint8Array(await file.arrayBuffer());
      }),
  );
  if (Object.keys(missing).length) {
    await workspace.writeMany(missing);
  }

  const source = parameters.get("source");
  const header = source ? `# From the documentation: ${source}\n` : "";
  const name = (parameters.get("name") ?? "example").replace(/[^\w-]/g, "_") || "example";
  const path = workspace.freePath(`docs/${name}.py`);
  await workspace.write(path, header + code + (code.endsWith("\n") ? "" : "\n"));
  expanded.add("docs");
  renderTree();
  openFile(path);
  await commands.runFile();
}

main().catch((error) => {
  app.classList.remove("loading");
  document.getElementById("python-status").querySelector(".text").textContent = `The IDE could not start: ${error.message ?? error}`;
  console.error(error);
});
