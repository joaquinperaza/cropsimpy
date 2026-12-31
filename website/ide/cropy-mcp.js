// In-process MCP transport. One JSON-RPC 2.0 envelope per message, using the
// 2025-11-25 session handshake and cancellation notifications. Only IDE-supplied
// handlers can access the workspace or Python. There is no network listener.
const protocolVersion = "2025-11-25";
const string = (maxLength, minLength = 0) => ({ type: "string", minLength, maxLength });
const integer = (minimum, maximum) => ({ type: "integer", minimum, maximum });
const path = string(512, 1);
const readRange = { path, start_line: integer(1, 10000000), max_lines: integer(1, 120) };

function tool(name, description, properties, required = Object.keys(properties)) {
  return { name, description, inputSchema: { type: "object", properties, required, additionalProperties: false } };
}

const tools = [
  tool("search_sdk", "Discover public Python classes, methods and functions by topic, field, keyword or name. Use inspect_sdk on a returned symbol.",
    { query: string(200, 1), limit: integer(1, 8) }, ["query"]),
  tool("inspect_sdk", "Inspect an exact Python symbol, Class.member or qualified name for imports, signatures, field types, units and related symbols.",
    { symbol: string(200, 1) }),
  tool("lookup_reference", "Search this IDE build's actual cropsimpy Python API, DSSAT/Fortran format notes and examples. Query a symbol like Weather.from_json or WeatherDay.",
    { query: string(200, 1), limit: integer(1, 5) }, ["query"]),
  tool("profile_csv", "Only for CSV/TSV. Inspect size, header, delimiter and bounded first/last samples. Python open(path) can stream the full local file.",
    { path }),
  tool("list_files", "Discover saved workspace paths, station coverage, soil profiles and experiment metadata. Optional path prefix and zero-based offset.",
    { prefix: string(512), offset: integer(0, 1000000) }, []),
  tool("read_file", "Read workspace text including unsaved edits. A complete Python file includes a revision for write_file. Lines start at 1.",
    readRange, ["path"]),
  tool("write_file", "Save a new file, or rewrite a Python file with its exact read_file revision. Send the complete content. Opens the saved file in the IDE.",
    { path, content: string(12000), revision: string(36, 1) }, ["path", "content"]),
  tool("replace_text", "Replace exactly one unique occurrence of before in a workspace text file. Read it first.",
    { path, before: string(6000, 1), after: string(6000) }),
  tool("run_python", "Short diagnostic to inspect SDK attributes, data, or assumptions. No variables survive between calls. For a simulation or edit use write_file or replace_text, then run_file.",
    { code: string(6000, 1) }),
  tool("run_file", "Execute a saved workspace .py script from scratch. Returns output, errors, figure and table counts and generated paths.", { path }),
  tool("list_examples", "Search the bundled scripts and data catalog. Use the returned paths with read_example or copy_example.",
    { query: string(120) }, []),
  tool("read_example", "Read a bundled scripts/*.py or data/* excerpt. Line numbers start at 1.",
    readRange, ["path"]),
  tool("copy_example", "Copy a bundled scripts/*.py or data/* file into the workspace, optionally at a new relative path.",
    { path, destination: path }, ["path"]),
  tool("create_input", "Create an editable input from an IDE template at a new workspace path. Provide a crop for experiments and for cultivar (.CUL) or ecotype (.ECO) files of kind cultivar.",
    { kind: { type: "string", enum: ["soil", "weather", "experiment", "cultivar"] }, path,
      crop: { type: "string", enum: ["WH", "BA", "RY", "MZ", "SB", "CN"] } }, ["kind", "path"]),
  tool("open_file", "Open a workspace file as text or in its supported input form.",
    { path, mode: { type: "string", enum: ["text", "form"] } }, ["path"]),
];

const record = value => value !== null && typeof value === "object" &&
  [Object.prototype, null].includes(Object.getPrototypeOf(value));
const validId = id => typeof id === "string" || Number.isSafeInteger(id);

// Reject ambiguous paths rather than normalizing them to a different workspace entry.
function checkPath(value, prefix) {
  if (prefix && !value) return;
  const parts = (prefix && value.endsWith("/") ? value.slice(0, -1) : value).split("/");
  if (parts.length > 64 || parts.some(part =>
    !part || part.length > 255 || part !== part.trim() || part.endsWith(".") ||
    /[\\:*?"<>|\x00-\x1f\x7f]|%(?:00|2e|2f|5c)/i.test(part) ||
    /^(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)/i.test(part) ||
    ["__proto__", "prototype", "constructor"].includes(part))) {
    throw new Error("Use a relative path with simple folder names separated by /.");
  }
}

function validate({ name, inputSchema: { properties, required } }, args) {
  for (const key of required) {
    if (!Object.hasOwn(args, key)) throw new Error("Missing " + key + ".");
  }
  for (const key of Object.keys(args)) {
    if (!Object.hasOwn(properties, key)) throw new Error("Unexpected argument " + key + ".");
    const field = properties[key], value = args[key];
    if (field.type === "integer") {
      if (!Number.isSafeInteger(value) || value < field.minimum || value > field.maximum) {
        throw new Error(key + " must be an integer from " + field.minimum + " to " + field.maximum + ".");
      }
    } else if (typeof value !== "string" || value.includes("\0") || (field.enum && !field.enum.includes(value)) ||
        value.length < field.minLength || value.length > field.maxLength || (key === "code" && !value.trim())) {
      throw new Error("Invalid " + key + ".");
    }
    if (["path", "destination", "prefix"].includes(key)) checkPath(value, key === "prefix");
  }
  if (name === "run_file" && !/[^/]\.py$/i.test(args.path)) throw new Error("Choose a .py script.");
  if ((name === "read_example" || name === "copy_example") &&
      !(/^scripts\/.+\.py$/i.test(args.path) || args.path.startsWith("data/"))) {
    throw new Error("Choose a scripts/*.py or data/* path from list_examples.");
  }
}

export function validTool(name, args) {
  const definition = tools.find(t => t.name === name);
  if (!definition || !record(args)) return false;
  try {
    validate(definition, args);
    return true;
  } catch {
    return false;
  }
}

export function createCropyMcp(handlers) {
  const running = new Map();
  let phase = "new";
  let nextId = 0;

  async function request(message) {
    const { id, method, params = {} } = message ?? {};
    const result = value => ({ jsonrpc: "2.0", id, result: value });
    const error = (code, message) => ({ jsonrpc: "2.0", id: validId(id) ? id : null, error: { code, message } });
    if (!record(message) || message.jsonrpc !== "2.0" || typeof method !== "string") {
      return error(-32600, "Invalid request.");
    }
    if (id === undefined) {
      if (method === "notifications/initialized" && phase === "starting") phase = "ready";
      if (method === "notifications/cancelled") running.get(params?.requestId)?.abort();
      return;
    }
    if (!validId(id) || running.has(id)) return error(-32600, "Invalid or duplicate request ID.");
    if (!record(params)) return error(-32602, "Expected an object of parameters.");
    if (method === "ping") return result({});
    if (method === "initialize") {
      if (phase !== "new") return error(-32600, "Already initialized.");
      if (typeof params.protocolVersion !== "string" || !record(params.clientInfo) || !record(params.capabilities)) {
        return error(-32602, "Invalid initialization parameters.");
      }
      phase = "starting";
      return result({ protocolVersion, capabilities: { tools: {} }, serverInfo: { name: "cropsimpy-ide", version: "1" } });
    }
    if (phase !== "ready") return error(-32002, "Initialize Cropy first.");
    if (method === "tools/list") return result({ tools: structuredClone(tools) });
    if (method !== "tools/call") return error(-32601, "Unknown method.");
    const { name, arguments: args = {} } = params;
    const definition = tools.find(t => t.name === name);
    if (!definition || !Object.hasOwn(handlers, name) || typeof handlers[name] !== "function") {
      return error(-32602, "Unknown tool.");
    }
    if (!record(args)) return error(-32602, "Expected an object of arguments.");

    const controller = new AbortController();
    const { signal } = controller;
    running.set(id, controller);
    try {
      validate(definition, args);
      const cancelled = new Promise((_, reject) => {
        signal.addEventListener("abort", () => reject(signal.reason), { once: true });
      });
      const value = await Promise.race([handlers[name]({ ...args }, signal), cancelled]);
      if (signal.aborted) return;
      if (!record(value)) throw new Error("The IDE tool returned an invalid result.");
      const text = JSON.stringify(value);
      return result({ content: [{ type: "text", text }], structuredContent: JSON.parse(text) });
    } catch (err) {
      if (signal.aborted) return;
      const text = err?.message || "The IDE tool failed.";
      return result({ isError: true, content: [{ type: "text", text }] });
    } finally {
      running.delete(id);
    }
  }

  async function rpc(method, params, signal) {
    signal?.throwIfAborted();
    const id = ++nextId;
    const cancel = () => request({ jsonrpc: "2.0", method: "notifications/cancelled", params: { requestId: id } });
    signal?.addEventListener("abort", cancel, { once: true });
    try {
      const reply = await request({ jsonrpc: "2.0", id, method, params });
      signal?.throwIfAborted();
      if (reply?.error) throw Object.assign(new Error(reply.error.message), { code: reply.error.code });
      if (reply?.result?.isError) throw new Error(reply.result.content[0].text);
      return reply.result;
    } finally {
      signal?.removeEventListener("abort", cancel);
    }
  }

  let handshake;
  function ready() {
    if (phase === "ready") return;
    return handshake ??= rpc("initialize", {
      protocolVersion, clientInfo: { name: "Cropy", version: "1" }, capabilities: {},
    }).then(() => request({ jsonrpc: "2.0", method: "notifications/initialized" }));
  }

  return {
    request,
    async list() {
      await ready();
      return (await rpc("tools/list", {})).tools;
    },
    async call(name, args = {}, signal) {
      await ready();
      return (await rpc("tools/call", { name, arguments: args }, signal)).structuredContent;
    },
  };
}
