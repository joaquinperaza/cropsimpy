import { candidate, gallery, newInput, formView } from "./inputs.js";

// A form edits a draft associated with the original Monaco model. Text mode, export and
// execution serialize only validated edits. Opening and leaving a form is lossless.
export function inputTabs({ workspace, python, active, tabs, activate, openFile, ask, attempt,
                            saveTab, renderTabs, upload, editor }) {
  const modes = document.querySelector("#editor-modes");
  const textButton = modes.querySelector(".text-mode");
  const formButton = modes.querySelector(".form-mode");
  let checkTimer;

  function modesFor(tab, visible) {
    if (!tab || active() !== tab) return;
    modes.hidden = !visible;
    textButton.setAttribute("aria-pressed", String(!tab.form));
    formButton.setAttribute("aria-pressed", String(!!tab.form));
  }

  function parse(tab) {
    const { model, path } = tab;
    const version = model.getVersionId();
    if (tab.parsing?.version === version && tab.parsing.model === model) return tab.parsing.result;
    const kind = candidate(path);
    const result = python.input({ action: "parse", path, text: model.getValue(),
      ...(kind === "json" ? {} : { kind }) });
    tab.parsing = { model, version, result };
    result.catch(() => {
      if (tab.parsing?.result === result) tab.parsing = null;
    });
    return result;
  }

  function refresh(tab, delay = 0) {
    if (!tab || tab !== active()) return;
    clearTimeout(checkTimer);
    modesFor(tab, !!tab.form);
    if (tab.form || !tab.model || !candidate(tab.path) || python.state !== "ready") return;
    const { model } = tab;
    const version = model.getVersionId();
    checkTimer = setTimeout(async () => {
      try {
        await parse(tab);
        if (!model.isDisposed() && model.getVersionId() === version) modesFor(tab, true);
      } catch {
        // Incomplete text is expected while typing. An explicit Open shows the error.
      }
    }, delay);
  }

  async function save(tab) {
    const draft = tab.form;
    if (!draft?.dirty) return;
    if (draft.saving) return draft.saving;
    const issue = draft.controls.validate();
    if (issue) {
      if (active() !== tab) activate(tab);
      draft.update(issue, true);
      draft.controls.focusError();
      throw new Error(`${tab.path} — ${issue}`);
    }
    if (python.state === "running") throw new Error("Wait for Python to finish before saving the form.");
    const { model, path } = tab;
    const { kind, format, data, version, source } = draft;
    const text = model.getValue();
    draft.saving = (async () => {
      const result = await python.input({ action: "format", kind, format, path, data, text });
      if (tab.form !== draft || tab.path !== path || tab.model !== model || model.isDisposed() ||
          model.getVersionId() !== source || draft.version !== version || !tabs.includes(tab)) {
        throw new Error("The input changed while saving. Check your edits and try again.");
      }
      if (result.text !== text) {
        model.pushStackElement();
        model.pushEditOperations([], [{ range: model.getFullModelRange(), text: result.text }], () => null);
        model.pushStackElement();
      }
      draft.source = model.getVersionId();
      await saveTab(tab);
      if (draft.version !== version) throw new Error("There are newer changes. Save again.");
      draft.dirty = false;
      draft.update("Saved");
      renderTabs();
    })();
    draft.update("Saving…");
    let failure;
    try {
      await draft.saving;
    } catch (error) {
      failure = error.message;
      throw error;
    } finally {
      draft.saving = null;
      draft.update(failure ?? (draft.dirty ? "Unsaved" : "Saved"), !!failure);
    }
  }

  function build(tab, parsed) {
    return formView(tab, { ...parsed, data: structuredClone(parsed.data) }, {
      files: workspace.files(), save: () => attempt(() => save(tab)), changed: renderTabs,
      discard: () => attempt(async () => {
        if (!await ask("Discard unsaved changes to this form?", null, { ok: "Revert" })) return;
        const original = await parse(tab);
        tab.form = build(tab, original);
        activate(tab);
      }),
    });
  }

  async function open(tab) {
    if (!tab?.model) throw new Error("Open a DSSAT or cropsimpy JSON text file.");
    if (tab.form) return;
    if (python.state === "running") throw new Error("Wait for Python to finish before opening a form.");
    const { model } = tab;
    const version = model.getVersionId();
    const parsed = await parse(tab);
    if (tab !== active() || tab.form || tab.model !== model || model.getVersionId() !== version) return;
    tab.view = editor.saveViewState();
    tab.form = build(tab, parsed);
    activate(tab);
  }

  formButton.onclick = () => attempt(() => open(active()));
  textButton.onclick = () => attempt(async () => {
    const tab = active();
    if (!tab?.form) return;
    await save(tab);
    tab.form = null;
    if (active() === tab) activate(tab);
  });

  // A draft edit from Gemini goes through the same validation as a manual edit.
  async function propose(tab, data) {
    const original = tab.form;
    const draft = build(tab, { ...original, data });
    const issue = draft.controls.validate();
    if (issue) throw new Error(issue);
    await python.input({ action: "format", kind: draft.kind, format: draft.format,
      path: tab.path, data, text: tab.model.getValue() });
    if (tab.form !== original || active() !== tab) throw new Error("Reopen the original form first.");
    return () => {
      draft.dirty = true;
      draft.update("Unsaved");
      tab.form = draft;
      activate(tab);
    };
  }

  function home() {
    return gallery({ workspace, upload,
      open: (path) => attempt(() => open(openFile(path))),
      create: (kind, crop, extension) => attempt(async () => {
        const path = await newInput({ kind, crop, extension, workspace, python, ask });
        if (path) await open(openFile(path));
      }),
    });
  }
  return { refresh, save, home, propose, open };
}
