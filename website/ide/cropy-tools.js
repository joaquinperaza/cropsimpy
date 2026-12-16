import { createCropyMcp, validTool } from "./cropy-mcp.js";
import { checkText, sensitive } from "./assistant-context.js";
import { folderOf } from "./workspace.js";

const decoder = new TextDecoder();
const encoder = new TextEncoder();
const table = /\.(?:csv|tsv|wth|wtg|out)$/i;
const validAsset = name => /^[\w-][\w.-]*$/.test(name);

function permitted(path) {
  if (!path || !validTool("read_file", { path }) || path.split("/").some(part =>
    sensitive(part) || /^(?:\.ssh|\.aws|\.git|\.gnupg|\.config)$/i.test(part))) return false;
  try { checkText(path); return true; } catch { return false; }
}

function requirePath(path) {
  if (!permitted(path)) throw new Error("Choose a workspace file without sensitive information.");
}

// Scan newline offsets without splitting a large file into rows or decoding the whole CSV.
// Accept Monaco strings and raw workspace bytes. Do not include line numbers in the content
// so a returned excerpt can be used verbatim for a unique replacement.
function excerpt(path, source, { start_line = 1, max_lines = 120 }) {
  const bytes = typeof source !== "string";
  const newline = bytes ? 10 : "\n";
  const rows = table.test(path) ? Math.min(max_lines, 12) : max_lines;
  const limit = table.test(path) ? 2400 : 5000;
  let from = 0;
  for (let line = 1; line < start_line; line++) {
    const next = source.indexOf(newline, from);
    if (next < 0) throw new Error("The requested line is past the end of this file.");
    from = next + 1;
  }
  let end = from;
  for (let i = 0; i < rows && end < source.length; i++) {
    const next = source.indexOf(newline, end);
    end = next < 0 ? source.length : next + 1;
    if (end - from >= limit) break;
  }
  const segment = bytes ? decoder.decode(source.subarray(from, Math.min(end, from + limit * 4)))
    : source.slice(from, end);
  const shortened = segment.length > limit;
  const boundary = shortened ? segment.lastIndexOf("\n", limit - 1) + 1 : segment.length;
  const content = checkText(segment.slice(0, boundary || limit));
  const truncated = shortened || end < source.length;
  const lines = content.split("\n").length - 1;
  return { path, content, start_line, truncated, next_line: truncated && lines ? start_line + lines : null };
}

function safeOutput(value, limit) {
  if (typeof value !== "string") return "";
  try { checkText(value); } catch { return "[Sensitive output omitted.]"; }
  return value.length > limit ? value.slice(0, limit / 2) + "\n[…]\n" + value.slice(-limit / 2) : value;
}

export function workspaceTools({ workspace, tabs, active, openFile, inputs, python, runCode,
  saveTab, saveAll, isText, runtime, examples }) {
  const tabFor = path => tabs.find(tab => tab.path === path && tab.model);
  function idle(signal) {
    signal.throwIfAborted();
    if (python.state === "running") throw new Error("Python is busy. Wait for this run to finish.");
  }

  function sourceFor(path) {
    requirePath(path);
    const bytes = workspace.read(path);
    if (!bytes) throw new Error("File not found. Check list_files for the exact path.");
    if (!isText(path, bytes)) throw new Error("Choose a text file.");
    return bytes;
  }

  function available(path) {
    requirePath(path);
    if (workspace.exists(path) || tabFor(path)) throw new Error("That name is already in use. Choose a new path.");
    for (let parent = folderOf(path); parent; parent = folderOf(parent)) {
      if (workspace.isFile(parent)) throw new Error("A file is blocking the requested folder.");
    }
  }

  async function create(path, content, signal) {
    idle(signal);
    available(path);
    const bytes = typeof content === "string" ? encoder.encode(checkText(content)) : content;
    if (!isText(path, bytes)) throw new Error("Choose a text file.");
    await workspace.write(path, bytes);
    signal.throwIfAborted();
    return { path, bytes: bytes.length };
  }

  async function open(path, mode, signal) {
    sourceFor(path);
    const previous = tabFor(path);
    if (mode === "text" && previous?.form) {
      await inputs.save(previous);
      signal.throwIfAborted();
      if (tabFor(path) !== previous || previous.form?.dirty) throw new Error("The form changed. Try again.");
      previous.form = null;
    }
    const tab = openFile(path);
    if (!tab?.model) throw new Error("The file is no longer available.");
    if (mode === "form") {
      await inputs.open(tab);
      signal.throwIfAborted();
      if (!tab.form) throw new Error("The active editor changed. Reopen this file.");
    }
    return tab;
  }

  const catalog = new Map();
  for (const { file, title, crop, topic, description } of examples) {
    if (validAsset(file) && file.endsWith(".py") && permitted("scripts/" + file)) {
      catalog.set("scripts/" + file, { title, crop, topic, description, url: new URL("./examples/" + file, import.meta.url) });
    }
  }
  for (const name of runtime.files) {
    if (validAsset(name) && permitted("data/" + name)) {
      catalog.set("data/" + name, { url: new URL("../_runtime/files/" + name, import.meta.url) });
    }
  }
  async function bundled(path, signal) {
    const entry = catalog.get(path);
    if (!entry) throw new Error("Use an exact path from list_examples.");
    const response = await fetch(entry.url, { signal, redirect: "error" });
    if (!response.ok) throw new Error("Could not load the bundled example.");
    const bytes = new Uint8Array(await response.arrayBuffer());
    signal.throwIfAborted();
    if (!bytes.length || !isText(path, bytes)) throw new Error("Could not read the bundled example.");
    return bytes;
  }

  async function execute(path, code, signal) {
    idle(signal);
    await saveAll();
    idle(signal);
    if (path) {
      const tab = await open(path, "text", signal);
      code = tab.model.getValue();
    }
    idle(signal);
    const result = await runCode(checkText(code), path || workspace.freePath("cropy-cell.py"), true, { signal });
    signal.throwIfAborted();
    if (!result) throw new Error("Python could not start this run.");
    const { ok, output, error, seconds, figures, tables, changed = [] } = result;
    return { path, ok, output: safeOutput(output, 3200), error: safeOutput(error, 1200),
      seconds, figures, tables, changed: changed.filter(permitted).slice(0, 12) };
  }

  const handlers = {
    list_files({ prefix = "", offset = 0 }) {
      const paths = workspace.files().filter(path => path.startsWith(prefix) && permitted(path));
      const files = [];
      let budget = 2700;
      for (const path of paths.slice(offset, offset + 80)) {
        budget -= path.length + 3;
        if (budget < 0) break;
        files.push(path);
      }
      const next = offset + files.length;
      const current = active()?.path;
      return { files, total: paths.length, next_offset: next < paths.length ? next : null,
        active: permitted(current) ? current : null };
    },

    async read_file(args, signal) {
      const { path } = args;
      const bytes = sourceFor(path);
      const tab = tabFor(path);
      const draft = tab?.form;
      if (!draft?.dirty) return excerpt(path, tab?.model.getValue() ?? bytes, args);
      // Read the current draft without committing, discarding or leaving the form.
      idle(signal);
      const { kind, format, data, version } = draft;
      const result = await python.input({ action: "format", kind, format, path, data, text: tab.model.getValue() });
      signal.throwIfAborted();
      if (tabFor(path)?.form !== draft || draft.version !== version) throw new Error("The form changed. Read it again.");
      return { ...excerpt(path, result.text, args), draft: true };
    },

    async write_file({ path, content }, signal) {
      const result = await create(path, content, signal);
      openFile(path);
      return result;
    },

    async replace_text({ path, before, after }, signal) {
      idle(signal);
      checkText(before);
      checkText(after);
      const tab = await open(path, "text", signal);
      idle(signal);
      const { model } = tab;
      const source = model.getValue();
      const index = source.indexOf(before);
      if (index < 0 || index !== source.lastIndexOf(before)) {
        throw new Error("Expected one exact match. Read the current file and include surrounding text.");
      }
      const start = model.getPositionAt(index);
      const end = model.getPositionAt(index + before.length);
      const range = { startLineNumber: start.lineNumber, startColumn: start.column,
        endLineNumber: end.lineNumber, endColumn: end.column };
      model.pushStackElement();
      model.pushEditOperations([], [{ range, text: after }], () => null);
      model.pushStackElement();
      await saveTab(tab);
      signal.throwIfAborted();
      return { path, line: start.lineNumber, replacements: 1 };
    },

    run_python: ({ code }, signal) => execute(undefined, code, signal),
    run_file: ({ path }, signal) => execute(path, undefined, signal),

    list_examples({ query = "" }) {
      const scripts = [];
      const data = [];
      const keywords = query.toLowerCase().trim().split(/\s+/);
      for (const [path, { title, crop, topic, description }] of catalog) {
        const searchable = [path, title, crop, topic, description].join(" ").toLowerCase();
        if (!keywords.every(term => searchable.includes(term))) continue;
        if (path.startsWith("scripts/")) scripts.push({ path, title, crop });
        else data.push(path);
      }
      return { scripts: scripts.slice(0, 25), data: data.slice(0, 80),
        truncated: scripts.length > 25 || data.length > 80 };
    },

    async read_example(args, signal) {
      return excerpt(args.path, await bundled(args.path, signal), args);
    },

    async copy_example({ path, destination }, signal) {
      const bytes = await bundled(path, signal);
      return create(destination ?? workspace.freePath(path), bytes, signal);
    },

    async create_input({ kind, crop, path }, signal) {
      idle(signal);
      available(path);
      const format = /\.json$/i.test(path) ? "json" : "dssat";
      if (kind === "experiment" && !crop) throw new Error("Choose a crop for the experiment.");
      if (format === "dssat") {
        const valid = kind === "soil" ? /\.sol$/i.test(path) : kind === "weather" ? /\.wt[hg]$/i.test(path)
          : path.toUpperCase().endsWith("." + crop + "X");
        if (!valid) throw new Error("Use the DSSAT extension for this input type or .json.");
      }
      const { text } = await python.input({ action: "new", kind, path, crop, format });
      const result = await create(path, text, signal);
      await open(path, "form", signal);
      return { ...result, kind, format };
    },

    async open_file({ path, mode }, signal) {
      const tab = await open(path, mode, signal);
      return { path, mode: tab.form ? "form" : "text" };
    },
  };
  // Python validators and editor errors may quote a user's data. Apply the same
  // limits to thrown diagnostics as to returned execution errors.
  const guarded = {};
  for (const [name, handler] of Object.entries(handlers)) {
    guarded[name] = async (args, signal) => {
      try { return await handler(args, signal); }
      catch (error) {
        signal.throwIfAborted();
        throw new Error(safeOutput(error?.message, 1200) || "The IDE tool failed.");
      }
    };
  }
  return createCropyMcp(guarded);
}
