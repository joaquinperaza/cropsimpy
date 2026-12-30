// Local CSV inputs are transient File references. A preview fits in the editor and a
// much smaller sample can be passed to the model without decoding the full file.
export const PREVIEW_BYTES = 12 * 1024;
export const shouldLink = file => /\.(?:csv|tsv)$/i.test(file.name) && file.size >= 8 * 1024 ** 2;

export function csvDelimiter(text) {
  const counts = new Map([[",", 0], [";", 0], ["\t", 0], ["|", 0]]);
  let quoted = false;
  for (const character of text) {
    if (character === '"') quoted = !quoted;
    else if (!quoted && /[\r\n]/.test(character)) break;
    else if (!quoted && counts.has(character)) counts.set(character, counts.get(character) + 1);
  }
  return [...counts].sort((a, b) => b[1] - a[1])[0][0];
}

/** Split CSV text into rows of cells (quotes, doubled quotes). The first line gives the separator. */
export function parseCsv(text, limit = 2000, separator = csvDelimiter(text)) {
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

export async function profileCsv(path, entry) {
  if (!entry || !/\.(csv|tsv)$/i.test(path)) throw new Error("Choose a CSV or TSV file.");
  const { data, linked } = entry;
  const bytes = linked?.size ?? data.byteLength;
  const head = new TextDecoder().decode(data.subarray(0, PREVIEW_BYTES));
  if (head.includes("\0")) throw new Error("Use Python to check the encoding of this file.");
  const delimiter = csvDelimiter(head);
  const columns = (parseCsv(head, 0)[0] ?? []).slice(0, 32).map(field => field.slice(0, 48));
  const sample = head.split(/\r\n?|\n/, 6).join("\n").slice(0, 1200);
  const truncated = bytes > data.length || sample !== head.replace(/\r\n?/g, "\n");
  let tail = "";
  if (truncated) {
    const end = linked ? await linked.slice(-4096).text() : new TextDecoder().decode(data.subarray(-4096));
    tail = end.trimEnd().split(/\r\n?|\n/).slice(-2).join("\n").slice(-512);
  }
  return { path, bytes, linked: !!linked, delimiter, columns, sample, tail, truncated };
}
