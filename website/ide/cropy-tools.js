import { createCropyMcp, validTool } from "./cropy-mcp.js";
import { checkText, sensitive } from "./assistant-context.js";
import { calculationFor, dataReaders, exampleMatcher, exampleSources, inspectSdk, lookupReference, searchSdk } from "./cropy-reference.js";
import { errorReference } from "./cropy-sdk.js";
import { workspaceInventory } from "./cropy-inventory.js";
import { folderOf } from "./workspace.js";

const decoder = new TextDecoder();
const encoder = new TextEncoder();
const table = /\.(?:csv|tsv|wth|wtg|out)$/i;
const validAsset = name => /^[\w-][\w.-]*$/.test(name);

export function permitted(path) {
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

  // Only a full read or a newly created, exact draft can bind a revision.
  // A partial excerpt or a changed buffer must never authorize a whole-file rewrite.
  const reads = new Map();
  // A repair may target a still-matching fragment after the user has edited
  // another line. Never treat that mixed file as the agent's own revision.
  const authored = new Map();
  function checkDraft(path) {
    if (!authored.has(path)) return;
    const expected = authored.get(path);
    const tab = tabFor(path);
    if ((tab && tab.model.getValue() !== expected) || workspace.readText(path) !== expected) {
      throw new Error("The script changed outside Cropy. Start a new request to use the latest version.");
    }
  }

  function readScript(path, source, args) {
    // Compact scripts often exceed 120 lines. Let the existing 5000-character
    // cap bound a default script read, while honoring explicit excerpts.
    const page = excerpt(path, source, /\.py$/i.test(path) && !args.max_lines
      ? { ...args, max_lines: 5000 } : args);
    if (/\.py$/i.test(path) && page.start_line === 1 && !page.truncated) {
      page.revision = crypto.randomUUID();
      reads.set(path, { revision: page.revision, content: page.content });
    }
    return page;
  }

  async function applyEdit(tab, index, length, text, signal) {
    idle(signal);
    const { path, model } = tab;
    checkDraft(path);
    const start = model.getPositionAt(index);
    const end = model.getPositionAt(index + length);
    const range = { startLineNumber: start.lineNumber, startColumn: start.column,
      endLineNumber: end.lineNumber, endColumn: end.column };
    reads.delete(path);
    model.pushStackElement();
    model.pushEditOperations([], [{ range, text }], () => null);
    model.pushStackElement();
    const edited = model.getValue();
    await saveTab(tab);
    signal.throwIfAborted();
    if (tabFor(path) !== tab || model.getValue() !== edited || workspace.readText(path) !== edited) {
      throw new Error("The editor changed during save. Read the latest file before continuing.");
    }
    const result = { path, line: start.lineNumber, replacements: 1 };
    if (authored.has(path)) {
      authored.set(path, edited);
      result.revision = crypto.randomUUID();
      reads.set(path, { revision: result.revision, content: edited });
    }
    return result;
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
  catalog.set("scripts/weather_stream.py", {
    title: "Stream daily or hourly weather CSV to WTH and JSON", topic: "CSV conversion",
    url: new URL("./examples/weather_stream.py", import.meta.url),
  });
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
    checkDraft(path);
    await saveAll();
    idle(signal);
    if (path) {
      const tab = await open(path, "text", signal);
      checkDraft(path);
      code = tab.model.getValue();
    }
    idle(signal);
    checkText(code);
    if (runtime.cropyEndpoint && (!path || authored.get(path) === code)) {
      const { issues } = await python.input({ action: "review_script", text: code });
      idle(signal);
      checkDraft(path);
      if (path && tabFor(path)?.model.getValue() !== code) {
        throw new Error("Script changed during review. Read the latest file before running.");
      }
      if (issues?.length) return { path, ok: false, error: safeOutput(
        "Local checks found problems before execution. Fix these and retry:\n" + issues.join("\n"), 1600) };
    }
    const result = await runCode(code, path || workspace.freePath("cropy-cell.py"), true, { signal, agent: true });
    signal.throwIfAborted();
    if (!result) throw new Error("Python could not start this run.");
    const { ok, output, error, seconds, figures, tables, changed = [] } = result;
    const diagnostic = safeOutput(error, 1200);
    const reference = !ok && await errorReference(diagnostic, runtime).catch(() => undefined);
    return { path, ok, output: safeOutput(output, 3200), error: diagnostic,
      ...(reference ? { reference } : {}),
      ...(result.evidence ? { evidence: result.evidence } : {}),
      seconds, figures, tables, changed: changed.filter(permitted).slice(0, 12) };
  }

  const handlers = {
    search_sdk: args => searchSdk(args, runtime),
    inspect_sdk: args => inspectSdk(args, runtime),
    async lookup_reference(args) {
      const reference = await lookupReference(args, runtime);
      const calculation = await calculationFor(args.query, runtime);
      return calculation ? { ...reference, relatedSdkSource: calculation } : reference;
    },
    async profile_csv({ path }) {
      requirePath(path);
      const profile = await workspace.profileCsv(path);
      checkText(JSON.stringify(profile));
      return profile;
    },
    async list_files({ prefix = "", offset = 0 }) {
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
      const inventory = workspaceInventory(workspace, { prefix, offset }, permitted);
      const readers = await dataReaders(files, runtime).catch(() => []);
      return { inventory, readers, files,
        ...(runtime.cropyEndpoint && !prefix && !offset ? { new_script: workspace.freePath("analysis.py") } : {}),
        linked: paths.filter(path => workspace.isLinked?.(path)).slice(0, 8), total: paths.length, next_offset: next < paths.length ? next : null,
        active: permitted(current) ? current : null };
    },

    async read_file(args, signal) {
      const { path } = args;
      const bytes = sourceFor(path);
      if (workspace.isLinked?.(path)) return handlers.profile_csv({ path });
      const tab = tabFor(path);
      const draft = tab?.form;
      if (!draft?.dirty) return readScript(path, tab?.model.getValue() ?? bytes, args);
      // Read the current draft without committing, discarding or leaving the form.
      idle(signal);
      const { kind, format, data, version } = draft;
      const result = await python.input({ action: "format", kind, format, path, data, text: tab.model.getValue() });
      signal.throwIfAborted();
      if (tabFor(path)?.form !== draft || draft.version !== version) throw new Error("The form changed. Read it again.");
      return { ...excerpt(path, result.text, args), draft: true };
    },

    async write_file({ path, content, revision }, signal) {
      if (revision !== undefined) {
        idle(signal);
        requirePath(path);
        checkText(content);
        const prior = reads.get(path);
        if (!prior || prior.revision !== revision || !/\.py$/i.test(path)) {
          throw new Error("Use the revision from a complete read_file of this script, or use replace_text.");
        }
        if (!content.trim() || content === prior.content) throw new Error("Provide a changed, nonempty script.");
        const tab = await open(path, "text", signal);
        if (tab.model.getValue() !== prior.content) throw new Error("Script changed since read_file. Read it again.");
        return applyEdit(tab, 0, prior.content.length, content, signal);
      }
      if (/\.py$/i.test(path)) {
        if (!content.trim()) throw new Error("Provide a nonempty Python script.");
        if (workspace.isFile(path)) {
          throw new Error("To edit this script use its revision from read_file, or use replace_text.");
        }
      }
      const result = await create(path, content, signal);
      const tab = openFile(path);
      // Cropy already knows the complete text it just created. Bind only this
      // draft, never a copied example, pre-existing file or changed editor.
      if (runtime.cropyEndpoint && /\.py$/i.test(path) && tab?.model?.getValue() === content &&
          workspace.readText(path) === content) {
        authored.set(path, content);
        result.revision = crypto.randomUUID();
        reads.set(path, { revision: result.revision, content });
      }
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
      if (before === after) throw new Error("The replacement would not change the file.");
      return applyEdit(tab, index, before.length, after, signal);
    },

    run_python: ({ code }, signal) => execute(undefined, code, signal),
    run_file: ({ path }, signal) => execute(path, undefined, signal),

    async list_examples({ query = "" }) {
      const sources = query ? await exampleSources(runtime) : new Map();
      const scripts = [];
      const data = [];
      const match = exampleMatcher(query);
      const ranked = [...catalog].map(([path, entry]) =>
        ({ path, entry, score: match(path, entry, sources.get(path)) }));
      ranked.sort((a, b) => b.score - a.score);
      for (const { path, entry: { title, crop }, score } of ranked) {
        if (!score) continue;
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
      const output = destination ?? workspace.freePath(path);
      if (path === "scripts/weather_stream.py") {
        const name = output.replace(/\.py$/, "").split("/");
        if (!output.endsWith(".py") || !name.every(part => /^[A-Za-z_]\w*$/.test(part))) {
          throw new Error("Use an importable .py name such as scripts/weather_stream_local.py.");
        }
        const result = await create(output, bytes, signal);
        return { ...result, python_import: "from " + name.join(".") + " import convert_csv" };
      }
      return create(output, bytes, signal);
    },

    async create_input({ kind, crop, path }, signal) {
      idle(signal);
      available(path);
      const format = /\.json$/i.test(path) ? "json" : "dssat";
      if (kind === "experiment" && !crop) throw new Error("Choose a crop for the experiment.");
      if (kind === "cultivar") {
        if (!crop || !/\.(cul|eco)$/i.test(path)) throw new Error("Choose a crop and a .CUL or .ECO path.");
      } else if (format === "dssat") {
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
      if (workspace.isLinked?.(path)) {
        requirePath(path);
        openFile(path);
        return { path, mode: "read-only preview" };
      }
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
