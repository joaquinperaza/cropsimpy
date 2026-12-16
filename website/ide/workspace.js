/*
 * The workspace: the user's files in this browser (IndexedDB).
 *
 * Paths are relative and use "/" ("data/KSAS8101.WTH"). A folder exists when a file is in it or
 * when it was created empty (kept as a marker whose path ends in "/").
 */

import { PREVIEW_BYTES, profileCsv } from "./linked-files.js";

const DATABASE = "cropsimpy-ide";
const STORE = "files";
const encoder = new TextEncoder();
const decoder = new TextDecoder();

function request(operation) {
  return new Promise((resolve, reject) => {
    operation.onsuccess = () => resolve(operation.result);
    operation.onerror = () => reject(operation.error);
  });
}

export function cleanPath(path) {
  const parts = String(path)
    .replaceAll("\\", "/")
    .split("/")
    .map((part) => part.trim())
    .filter((part) => part && part !== ".");
  if (parts.some((part) => part === "..")) {
    throw new Error("A path cannot go up with ..");
  }
  return parts.join("/");
}

export function baseName(path) {
  return path.slice(path.lastIndexOf("/") + 1);
}

export function folderOf(path) {
  const slash = path.lastIndexOf("/");
  return slash < 0 ? "" : path.slice(0, slash);
}

export class Workspace extends EventTarget {
  static async open() {
    const db = await new Promise((resolve, reject) => {
      const opening = indexedDB.open(DATABASE, 1);
      opening.onupgradeneeded = () => opening.result.createObjectStore(STORE);
      opening.onsuccess = () => resolve(opening.result);
      opening.onerror = () => reject(opening.error);
    });
    const workspace = new Workspace(db);
    const store = db.transaction(STORE).objectStore(STORE);
    const [keys, values] = await Promise.all([request(store.getAllKeys()), request(store.getAll())]);
    keys.forEach((key, index) => workspace.entries.set(key, values[index]));
    return workspace;
  }

  constructor(db) {
    super();
    this.db = db;
    // Persistent entries hold bytes and a timestamp. Session-only linked entries
    // hold a short preview in data and the original File in linked.
    this.entries = new Map();
  }

  get isEmpty() {
    return this.entries.size === 0;
  }

  #changed(detail) {
    this.dispatchEvent(new CustomEvent("change", { detail }));
  }

  async #put(pairs, removals = [], { replace = false } = {}) {
    const transaction = this.db.transaction(STORE, "readwrite");
    const store = transaction.objectStore(STORE);
    // Clear inside this transaction, including keys another tab added since open().
    if (replace) store.clear();
    for (const [path, entry] of pairs) {
      store.put(entry, path);
    }
    for (const path of removals) {
      store.delete(path);
    }
    await new Promise((resolve, reject) => {
      transaction.oncomplete = resolve;
      transaction.onerror = () => reject(transaction.error);
      transaction.onabort = () => reject(transaction.error);
    });
  }

  /** Paths of the files, sorted. */
  files() {
    return [...this.entries.keys()].filter((path) => !path.endsWith("/")).sort();
  }

  /** Paths of the folders, with and without files, sorted. */
  folders() {
    const folders = new Set();
    for (const path of this.entries.keys()) {
      const parts = (path.endsWith("/") ? path.slice(0, -1) : folderOf(path)).split("/");
      for (let i = 1; i <= parts.length; i += 1) {
        const folder = parts.slice(0, i).join("/");
        if (folder) {
          folders.add(folder);
        }
      }
    }
    return [...folders].sort();
  }

  isFile(path) {
    return this.entries.has(path) && !path.endsWith("/");
  }

  isFolder(path) {
    return this.folders().includes(path);
  }

  exists(path) {
    return this.isFile(path) || this.isFolder(path);
  }

  read(path) {
    return this.entries.get(path)?.data ?? null;
  }

  readText(path) {
    const data = this.read(path);
    return data === null ? null : decoder.decode(data);
  }

  linkedFile(path) {
    return this.entries.get(path)?.linked;
  }

  isLinked(path) {
    return !!this.linkedFile(path);
  }

  isLinkFolder(path) {
    return path === "linked" && this.files().some(name => this.isLinked(name));
  }

  #writable(path) {
    if (/^linked(\/|$)/i.test(path) && this.isLinkFolder("linked")) {
      throw new Error("Linked files are read-only. Save your changes outside linked/.");
    }
  }

  // Keep the original File handle only in memory, never in IndexedDB or an archive.
  async link(file) {
    if (!/\.(csv|tsv)$/i.test(file.name) || /[\\/\x00-\x1f:]/.test(file.name)) {
      throw new Error("Choose a CSV or TSV with a simple file name.");
    }
    const data = new Uint8Array(await file.slice(0, PREVIEW_BYTES).arrayBuffer());
    if ([...this.entries].some(([path, entry]) => /^linked(\/|$)/i.test(path) && !entry.linked)) {
      throw new Error("Rename the current linked folder or file before linking a large input.");
    }
    // The same files must be stageable on case-insensitive macOS and Windows volumes.
    const key = name => name.normalize("NFC").toLowerCase();
    const taken = new Set(this.linkedFiles().map(({ name }) => key(name)));
    const name = file.name.trim();
    const dot = name.lastIndexOf(".");
    let candidate = name;
    for (let n = 2; taken.has(key(candidate)); n++) {
      candidate = `${name.slice(0, dot)} (${n})${name.slice(dot)}`;
    }
    const path = "linked/" + candidate;
    this.entries.set(path, { data, linked: file });
    this.#changed({ kind: "create", path });
    return path;
  }

  profileCsv(path) {
    return profileCsv(path, this.entries.get(path));
  }

  linkedFiles() {
    return [...this.entries].filter(([, entry]) => entry.linked)
      .map(([path, entry]) => ({ name: baseName(path), data: entry.linked }));
  }

  /** Workspace content only. File handles travel separately to local Python. */
  snapshot() {
    return Object.fromEntries(this.files().filter(path => !this.isLinked(path)).map(path => [path, this.read(path)]));
  }

  /** Check a tool run against the exact inputs and editor revisions it started with.
   * Entries are replaced on save, so this retains references without copying the data.
   * Reject the entire batch before writing anything, including its other outputs. */
  guardAgentRun(tabs) {
    const entries = this.entries;
    const original = new Map(entries);
    const revisions = new Map(tabs.filter(tab => tab.model).map(tab => [tab.model, tab.model.getVersionId()]));
    return ({ changed, deleted }) => {
      if (deleted?.length) throw new Error("Agent runs cannot delete workspace files. No outputs were applied.");
      if (this.entries !== entries) throw new Error("The workspace changed during the run. No outputs were applied.");
      const folders = new Set(this.folders());
      const outputs = new Set(Object.keys(changed ?? {}));
      for (const path of outputs) {
        if (!path || cleanPath(path) !== path || folders.has(path) || this.isLinked(path)) {
          throw new Error("Choose a valid output file outside the linked folder. No outputs were applied.");
        }
        const conflict = () => {
          throw new Error("An output conflicts with a workspace edit. No outputs were applied. Check " + path);
        };
        if (original.get(path) !== entries.get(path)) conflict();
        for (let parent = folderOf(path); parent; parent = folderOf(parent)) {
          if (this.isFile(parent) || outputs.has(parent)) conflict();
        }
        for (const tab of tabs) {
          if (tab.path !== path) continue;
          if (tab.dirty || tab.form?.dirty || tab.form?.saving ||
              (revisions.has(tab.model) && tab.model.getVersionId() !== revisions.get(tab.model))) conflict();
        }
      }
    };
  }

  /** A path like the one given that is not taken: "name (2).py". */
  freePath(path) {
    if (!this.exists(path)) {
      return path;
    }
    const folder = folderOf(path);
    const name = baseName(path);
    const dot = name.lastIndexOf(".");
    const stem = dot > 0 ? name.slice(0, dot) : name;
    const extension = dot > 0 ? name.slice(dot) : "";
    for (let number = 2; ; number += 1) {
      const candidate = `${folder ? `${folder}/` : ""}${stem} (${number})${extension}`;
      if (!this.exists(candidate)) {
        return candidate;
      }
    }
  }

  async write(path, content) {
    const clean = cleanPath(path);
    this.#writable(clean);
    if (!clean) {
      throw new Error("The file needs a name");
    }
    if (this.isFolder(clean)) {
      throw new Error(`${clean} is a folder`);
    }
    const data = typeof content === "string" ? encoder.encode(content) : new Uint8Array(content);
    const entry = { data, modified: Date.now() };
    const created = !this.entries.has(clean);
    this.entries.set(clean, entry);
    const marker = folderOf(clean) ? `${folderOf(clean)}/` : null;
    const removals = marker && this.entries.has(marker) ? [marker] : [];
    removals.forEach((key) => this.entries.delete(key));
    await this.#put([[clean, entry]], removals);
    this.#changed({ kind: created ? "create" : "write", path: clean });
    return clean;
  }

  /** Write many files in one transaction (an upload, the files a run wrote). */
  async writeMany(files) {
    const pairs = Object.entries(files).map(([path, data]) => [
      cleanPath(path),
      { data: typeof data === "string" ? encoder.encode(data) : new Uint8Array(data), modified: Date.now() },
    ]);
    pairs.forEach(([path]) => this.#writable(path));
    const previous = new Map(pairs.map(([path]) => [path, this.entries.get(path)]));
    pairs.forEach(([path, entry]) => this.entries.set(path, entry));
    try {
      await this.#put(pairs);
    } catch (error) {
      // A failed quota check rolls back the IndexedDB transaction. Match it in
      // memory too, without reverting any newer edits made during the write.
      for (const [path, entry] of pairs) {
        if (this.entries.get(path) !== entry) continue;
        const old = previous.get(path);
        if (old) this.entries.set(path, old);
        else this.entries.delete(path);
      }
      throw error;
    }
    this.#changed({ kind: "many", paths: pairs.map(([path]) => path) });
  }

  /** Swap a validated snapshot atomically. A quota error must leave the old files intact. */
  async replace(files) {
    const next = new Map(Object.entries(files).map(([path, data]) => [
      path, { data, modified: Date.now() },
    ]));
    await this.#put(next, [], { replace: true });
    this.entries = next;
    this.#changed({ kind: "replace" });
  }

  async createFolder(path) {
    const clean = cleanPath(path);
    this.#writable(clean);
    if (!clean) {
      throw new Error("The folder needs a name");
    }
    if (this.exists(clean)) {
      throw new Error(`${clean} already exists`);
    }
    const entry = { data: new Uint8Array(), modified: Date.now() };
    this.entries.set(`${clean}/`, entry);
    await this.#put([[`${clean}/`, entry]]);
    this.#changed({ kind: "create", path: clean });
    return clean;
  }

  async remove(path) {
    const prefix = `${path}/`;
    const removals = [...this.entries.keys()].filter((key) => key === path || key.startsWith(prefix));
    const persisted = removals.filter(key => !this.isLinked(key));
    removals.forEach((key) => this.entries.delete(key));
    if (persisted.length) await this.#put([], persisted);
    this.#changed({ kind: "remove", path });
  }

  async removeMany(paths) {
    paths.forEach((key) => this.entries.delete(key));
    await this.#put([], paths);
    this.#changed({ kind: "many", paths });
  }

  async rename(from, to) {
    const target = cleanPath(to);
    this.#writable(from);
    this.#writable(target);
    if (!target) {
      throw new Error("The name cannot be empty");
    }
    if (target === from) {
      return target;
    }
    if (this.exists(target)) {
      throw new Error(`${target} already exists`);
    }
    if (target.startsWith(`${from}/`)) {
      throw new Error("A folder cannot be moved into itself");
    }
    const prefix = `${from}/`;
    const moves = [...this.entries.keys()]
      .filter((key) => key === from || key.startsWith(prefix))
      .map((key) => [key, key === from ? target : `${target}/${key.slice(prefix.length)}`]);
    const pairs = moves.map(([old, renamed]) => [renamed, this.entries.get(old)]);
    moves.forEach(([old]) => this.entries.delete(old));
    pairs.forEach(([path, entry]) => this.entries.set(path, entry));
    await this.#put(pairs, moves.map(([old]) => old));
    this.#changed({ kind: "rename", from, to: target, moves });
    return target;
  }

  async clear() {
    const removals = [...this.entries.keys()];
    this.entries.clear();
    await this.#put([], removals);
    this.#changed({ kind: "clear" });
  }
}
