// Bound the context attached to chat messages. Agent tool results have independent limits.
export function excerpt(name, text, limit = 6000) {
  const start = text.slice(0, limit);
  // Do not parse or tokenize an entire dataset to build an attachment.
  if (/\.(csv|tsv|out|wth|wtg)$/i.test(name)) {
    return start.split("\n", /\.(wth|wtg)$/i.test(name) ? 12 : 6).join("\n");
  }
  return start;
}

export function recentMessages(history, question) {
  const messages = [{ role: "user", text: question }];
  let remaining = 8000 - question.length;
  for (const [q, a] of history.slice(-3).reverse()) {
    if (q.length + a.length > remaining) break;
    messages.unshift({ role: "user", text: q }, { role: "assistant", text: a });
    remaining -= q.length + a.length;
  }
  return messages;
}

// Exclude common credentials even from the attachment picker. Prevent edits to masked text.
export const sensitive = path =>
  /(^|\/)(\.env(?:\..*)?|\.netrc|\.npmrc|id_[a-z0-9]+|credentials.*|client_secret.*|.*\.(pem|p12|pfx|key))$/i.test(path);
export function checkText(text) {
  if (/AIza[\w-]{32,}|-----BEGIN [A-Z ]*PRIVATE KEY|(?:api[_-]?key|password|access[_-]?token|client[_-]?secret)["']?\s*[:=]\s*["']?[^\s"']{8,}/i.test(text)) {
    throw new Error("This excerpt may contain credentials. Remove them or select a smaller range.");
  }
  return text;
}

// Restrict form suggestions to a single scalar. Rendering never follows a model-supplied
// property path or permits extra object keys, HTML, executable tools or arbitrary commands.
export function changedField(original, updated) {
  let count = 0;
  function visit(a, b) {
    if (a === b) return true;
    if (a === null || b === null || typeof a !== "object" || typeof b !== "object") {
      count++;
      return count === 1 && [a, b].every(x => x === null || ["string", "number", "boolean"].includes(typeof x)) &&
        (a == null || b == null || typeof a === typeof b);
    }
    return Array.isArray(a) === Array.isArray(b) && Object.keys(a).length === Object.keys(b).length &&
      Object.keys(a).every(k => Object.hasOwn(b, k) && visit(a[k], b[k]));
  }
  if (!visit(original, updated) || count !== 1) throw new Error("Only a single field value can change.");
}

export function capture(tab, editor) {
  if (!tab?.model || sensitive(tab.path)) throw new Error("Choose an editable file.");
  const { model, path, form } = tab;
  const version = model.getVersionId();
  const revision = form?.version;
  // A focused table cell gives Gemini one record even on the last page of a long series.
  // Keep the original object reference locally so repeated values in other rows are safe.
  const focus = form?.controls.focused();
  const scalars = focus && Object.fromEntries(Object.entries(focus.record)
    .filter(([, value]) => value == null || typeof value !== "object"));
  const source = form ? JSON.stringify(scalars ?? form.data, null, 2) : model.getValue();
  const selection = !form && editor.getSelection();
  const selected = selection && !selection.isEmpty();
  const offset = selected ? model.getOffsetAt(selection.getStartPosition()) : 0;
  const end = selected ? model.getOffsetAt(selection.getEndPosition()) : source.length;
  const text = checkText(excerpt(selected || form ? "" : path, source.slice(offset, end)));
  const kind = form ? form.kind + (focus ? " (" + focus.key + ")" : "") + " form" : selected ? "selected " + model.getLanguageId()
    : model.getLanguageId() + (text.length < source.length ? " excerpt" : "");
  function unchanged(current) {
    if (current !== tab || tab.form !== form || tab.model !== model || tab.path !== path ||
        model.isDisposed() || version !== model.getVersionId() || revision !== form?.version) {
      throw new Error("The file or editor changed. Ask again with the current version.");
    }
  }
  return {
    name: path, kind, text,
    async apply(edit, active, inputs) {
      unchanged(active());
      const { before, after } = edit;
      if (edit.path !== path || !text.includes(before) || (!before && source) ||
          text.indexOf(before) !== text.lastIndexOf(before) ||
          (!selected && source.indexOf(before) !== source.lastIndexOf(before))) {
        throw new Error("The target is ambiguous. Select the exact text and try again.");
      }
      const start = offset + text.indexOf(before);
      const stop = start + before.length;
      if (form) {
        const updated = JSON.parse(source.slice(0, start) + after + source.slice(stop));
        changedField(scalars ?? form.data, updated);
        let data = updated;
        if (focus) {
          const copy = structuredClone({ data: form.data, record: focus.record });
          Object.assign(copy.record, updated);
          data = copy.data;
          changedField(form.data, data);
        }
        const commit = await inputs.propose(tab, data);
        unchanged(active());
        commit();
      } else {
        const a = model.getPositionAt(start);
        const b = model.getPositionAt(stop);
        const range = { startLineNumber: a.lineNumber, startColumn: a.column,
          endLineNumber: b.lineNumber, endColumn: b.column };
        editor.pushUndoStop();
        if (!editor.executeEdits("gemini", [{ range, text: after }])) throw new Error("Cannot edit this file.");
        editor.pushUndoStop();
        editor.revealLineInCenterIfOutsideViewport(a.lineNumber);
      }
    },
  };
}
