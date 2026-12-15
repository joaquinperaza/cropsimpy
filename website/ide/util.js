/* Small helpers of the Web IDE: ZIP archives, CSV, downloads. */

import { cleanPath } from "./workspace.js";

const encoder = new TextEncoder();

/* CRC-32, as ZIP archives need it. */
const CRC_TABLE = (() => {
  const table = new Uint32Array(256);
  for (let n = 0; n < 256; n += 1) {
    let c = n;
    for (let k = 0; k < 8; k += 1) {
      c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    }
    table[n] = c >>> 0;
  }
  return table;
})();

function crc32(data) {
  let crc = 0xffffffff;
  for (let i = 0; i < data.length; i += 1) {
    crc = CRC_TABLE[(crc ^ data[i]) & 0xff] ^ (crc >>> 8);
  }
  return (crc ^ 0xffffffff) >>> 0;
}

/** A ZIP archive (stored, not compressed) of {path: Uint8Array}. */
export function zipFiles(files) {
  const chunks = [];
  const central = [];
  let offset = 0;
  const now = new Date();
  const time = (now.getHours() << 11) | (now.getMinutes() << 5) | (now.getSeconds() >> 1);
  const date = ((now.getFullYear() - 1980) << 9) | ((now.getMonth() + 1) << 5) | now.getDate();
  for (const [path, data] of Object.entries(files)) {
    const name = encoder.encode(path);
    const crc = crc32(data);
    const local = new DataView(new ArrayBuffer(30));
    local.setUint32(0, 0x04034b50, true);
    local.setUint16(4, 20, true);
    local.setUint16(6, 0x0800, true); // UTF-8 names
    local.setUint16(8, 0, true);
    local.setUint16(10, time, true);
    local.setUint16(12, date, true);
    local.setUint32(14, crc, true);
    local.setUint32(18, data.length, true);
    local.setUint32(22, data.length, true);
    local.setUint16(26, name.length, true);
    chunks.push(new Uint8Array(local.buffer), name, data);
    const entry = new DataView(new ArrayBuffer(46));
    entry.setUint32(0, 0x02014b50, true);
    entry.setUint16(4, 20, true);
    entry.setUint16(6, 20, true);
    entry.setUint16(8, 0x0800, true);
    entry.setUint16(12, time, true);
    entry.setUint16(14, date, true);
    entry.setUint32(16, crc, true);
    entry.setUint32(20, data.length, true);
    entry.setUint32(24, data.length, true);
    entry.setUint16(28, name.length, true);
    entry.setUint32(42, offset, true);
    central.push(new Uint8Array(entry.buffer), name);
    offset += 30 + name.length + data.length;
  }
  const size = central.reduce((total, chunk) => total + chunk.length, 0);
  const end = new DataView(new ArrayBuffer(22));
  end.setUint32(0, 0x06054b50, true);
  end.setUint16(8, Object.keys(files).length, true);
  end.setUint16(10, Object.keys(files).length, true);
  end.setUint32(12, size, true);
  end.setUint32(16, offset, true);
  return new Blob([...chunks, ...central, new Uint8Array(end.buffer)], { type: "application/zip" });
}

// A shared link may open an arbitrary archive without a file picker or user gesture.
export const MAX_SHARED_ZIP_BYTES = 50 * 1024 * 1024;
export const MAX_SHARED_FILES = 5000;
const MAX_EXPANDED_BYTES = 100 * 1024 * 1024;

function archivePath(name, files, folders, shared) {
  const path = cleanPath(name);
  const parts = path.split("/");
  if (!path || /^[\\/]|^[a-z]:|[\x00-\x1f]/i.test(name) ||
      (shared && (parts.length > 64 || parts.some((part) => ["__proto__", "prototype", "constructor"].includes(part))))) {
    throw new Error("invalid path in the ZIP");
  }
  if (Object.hasOwn(files, path) || (!name.endsWith("/") && folders.has(path))) {
    throw new Error("duplicate or conflicting paths in the ZIP");
  }
  let parent = "";
  for (const part of parts.slice(0, -1)) {
    parent = parent ? `${parent}/${part}` : part;
    if (Object.hasOwn(files, parent)) {
      throw new Error("a ZIP file also appears as a folder");
    }
    folders.add(parent);
  }
  if (name.endsWith("/")) {
    folders.add(path);
  }
  return path;
}

/** Check the same limits before publishing a ZIP made by zipFiles (stored entries). */
export function validateSharedWorkspace(files) {
  const entries = Object.entries(files);
  if (!entries.length || entries.length > MAX_SHARED_FILES) {
    throw new Error("Choose a workspace with between 1 and 5,000 files.");
  }
  const seen = Object.create(null);
  const folders = new Set();
  let size = 22; // End of central directory.
  for (const [name, bytes] of entries) {
    const length = encoder.encode(name).length;
    if (length > 1024 || archivePath(name, seen, folders, true) !== name) {
      throw new Error("A workspace path is too long or invalid for sharing.");
    }
    seen[name] = true;
    size += 30 + 46 + 2 * length + bytes.length; // Local and central headers both store the path.
    if (size > MAX_SHARED_ZIP_BYTES) {
      throw new Error("Shared ZIPs cannot exceed 50 MiB. Download a local ZIP instead.");
    }
  }
}

// The size in the central directory may be forged. Check actual output as it arrives.
async function readInflated(stream, size) {
  const result = new Uint8Array(size);
  const reader = stream.getReader();
  let written = 0;
  while (true) {
    const { done, value } = await reader.read();
    if (done) {
      break;
    }
    if (written + value.length > size) {
      await reader.cancel();
      throw new Error("a shared ZIP entry exceeds its stated size");
    }
    result.set(value, written);
    written += value.length;
  }
  if (written !== size) {
    throw new Error("a shared ZIP entry is incomplete");
  }
  return result;
}

/**
 * The files of a ZIP archive: {path: Uint8Array}. Reads stored and deflated entries (the two
 * methods that ZIP tools use), skips folders and the extra files macOS adds, and throws on
 * anything else, such as an encrypted archive.
 */
export async function unzipFiles(bytes, { shared = false } = {}) {
  if (shared && bytes.length > MAX_SHARED_ZIP_BYTES) {
    throw new Error("shared ZIPs cannot exceed 50 MiB");
  }
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  let end = -1;
  for (let i = bytes.length - 22; i >= Math.max(0, bytes.length - 65557); i -= 1) {
    if (view.getUint32(i, true) === 0x06054b50 && i + 22 + view.getUint16(i + 20, true) === bytes.length) {
      end = i;
      break;
    }
  }
  if (end < 0) {
    throw new Error("this is not a ZIP file");
  }
  const count = view.getUint16(end + 10, true);
  let position = view.getUint32(end + 16, true);
  if (shared && count > MAX_SHARED_FILES) {
    throw new Error("shared ZIPs cannot exceed 5,000 entries");
  }
  if (position + view.getUint32(end + 12, true) !== end ||
      view.getUint32(end + 4, true) !== 0 || view.getUint16(end + 8, true) !== count) {
    throw new Error("invalid ZIP directory");
  }
  const directory = position;
  const decoder = new TextDecoder("utf-8", { fatal: shared });
  const files = Object.create(null);
  const folders = new Set();
  let expanded = 0;
  for (let n = 0; n < count; n += 1) {
    if (position + 46 > end || view.getUint32(position, true) !== 0x02014b50) {
      throw new Error("the ZIP file is damaged");
    }
    const flags = view.getUint16(position + 8, true);
    const method = view.getUint16(position + 10, true);
    const crc = view.getUint32(position + 16, true);
    const compressed = view.getUint32(position + 20, true);
    const size = view.getUint32(position + 24, true);
    const nameLength = view.getUint16(position + 28, true);
    const extraLength = view.getUint16(position + 30, true);
    const commentLength = view.getUint16(position + 32, true);
    const offset = view.getUint32(position + 42, true);
    if (position + 46 + nameLength + extraLength + commentLength > end || (shared && nameLength > 1024)) {
      throw new Error("invalid ZIP filename or entry length");
    }
    const name = decoder.decode(bytes.subarray(position + 46, position + 46 + nameLength));
    position += 46 + nameLength + extraLength + commentLength;

    if (name.startsWith("__MACOSX/") || /(^|\/)\.DS_Store$/.test(name)) {
      continue;
    }
    if (name === "./") continue;
    const path = archivePath(name, files, folders, shared);
    if (name.endsWith("/")) {
      continue;
    }
    if (flags & 1) {
      throw new Error(`${name} is encrypted`);
    }
    if (offset + 30 > directory || view.getUint32(offset, true) !== 0x04034b50) {
      throw new Error("invalid ZIP entry header");
    }
    const localLength = view.getUint16(offset + 26, true);
    const start = offset + 30 + localLength + view.getUint16(offset + 28, true);
    if (start + compressed > directory || (method === 0 && compressed !== size)) {
      throw new Error("invalid ZIP entry size");
    }
    if (shared) {
      if (view.getUint16(offset + 8, true) !== method || view.getUint16(offset + 6, true) !== flags ||
          localLength !== nameLength || decoder.decode(bytes.subarray(offset + 30, offset + 30 + localLength)) !== name) {
        throw new Error("inconsistent shared ZIP entry headers");
      }
      expanded += size;
      if (expanded > MAX_EXPANDED_BYTES) {
        throw new Error("shared ZIP contents cannot exceed 100 MiB");
      }
    }
    const data = bytes.subarray(start, start + compressed);
    if (method === 0) {
      files[path] = data.slice();
    } else if (method === 8) {
      const stream = new Blob([data]).stream().pipeThrough(new DecompressionStream("deflate-raw"));
      files[path] = shared ? await readInflated(stream, size) : new Uint8Array(await new Response(stream).arrayBuffer());
    } else {
      throw new Error(`${name} is compressed with a method the Web IDE cannot read`);
    }
    if (files[path].length !== size || crc32(files[path]) !== crc) {
      throw new Error("a ZIP entry failed its size or checksum check");
    }
  }
  if (position !== end) {
    throw new Error("incomplete ZIP directory");
  }
  return files;
}

/** Split CSV text into rows of cells (quotes, doubled quotes, commas or semicolons). */
export function parseCsv(text, limit = 2000) {
  const firstLine = text.slice(0, text.indexOf("\n") >>> 0);
  const separator =
    (firstLine.match(/;/g) ?? []).length > (firstLine.match(/,/g) ?? []).length
      ? ";"
      : firstLine.includes("\t") && !firstLine.includes(",")
        ? "\t"
        : ",";
  const rows = [];
  let row = [];
  let cell = "";
  let quoted = false;
  for (let i = 0; i < text.length; i += 1) {
    const char = text[i];
    if (quoted) {
      if (char === '"' && text[i + 1] === '"') {
        cell += '"';
        i += 1;
      } else if (char === '"') {
        quoted = false;
      } else {
        cell += char;
      }
    } else if (char === '"') {
      quoted = true;
    } else if (char === separator) {
      row.push(cell);
      cell = "";
    } else if (char === "\n" || char === "\r") {
      if (char === "\r" && text[i + 1] === "\n") {
        i += 1;
      }
      row.push(cell);
      rows.push(row);
      row = [];
      cell = "";
      if (rows.length > limit) {
        break;
      }
    } else {
      cell += char;
    }
  }
  if (cell || row.length) {
    row.push(cell);
    rows.push(row);
  }
  return rows;
}

/** CSV text of a table sent by display(). */
export function tableToCsv({ columns, rows }) {
  const quote = (value) => (/[",\n]/.test(value) ? `"${value.replaceAll('"', '""')}"` : value);
  return [columns, ...rows].map((row) => row.map((value) => quote(String(value))).join(",")).join("\n");
}

/** Make the browser save data as a file. */
export function download(name, data, type = "application/octet-stream") {
  const blob = data instanceof Blob ? data : new Blob([data], { type });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}

/** Build a table element from columns and rows of text, with text nodes only. */
export function renderTable(columns, rows) {
  const table = document.createElement("table");
  table.className = "data-table";
  const head = table.createTHead().insertRow();
  for (const column of columns) {
    const cell = document.createElement("th");
    cell.textContent = column;
    head.append(cell);
  }
  const body = table.createTBody();
  for (const row of rows) {
    const line = body.insertRow();
    for (const value of row) {
      line.insertCell().textContent = value;
    }
  }
  return table;
}

export function element(tag, attributes = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(attributes)) {
    if (name === "class") {
      node.className = value;
    } else if (name === "text") {
      node.textContent = value;
    } else if (name.startsWith("on")) {
      node.addEventListener(name.slice(2), value);
    } else if (value !== false && value !== null && value !== undefined) {
      node.setAttribute(name, value === true ? "" : value);
    }
  }
  node.append(...children.filter((child) => child !== null && child !== undefined));
  return node;
}
