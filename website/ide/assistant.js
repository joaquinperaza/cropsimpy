import { element as el } from "./util.js";
import { MODEL, askGemini, askRelay } from "./gemini.js";
import { capture, checkText, excerpt, recentMessages, sensitive } from "./assistant-context.js";

const button = (text, onclick, title = text) => el("button", { type: "button", text, title, onclick });
const block = (tag, cls, ...children) => el(tag, { class: cls }, ...children);

export function createAssistant({ workspace, active, tabs, editor, inputs, isText }) {
  const panel = document.querySelector("#assistant");
  const toggleButton = document.querySelector("#assistant-toggle");
  const history = [];
  const log = el("div", { class: "chat-log", role: "log", "aria-live": "polite" });
  const status = el("div", { class: "chat-status", role: "status" });
  const input = el("textarea", { placeholder: "Ask about your model or request an edit…",
    "aria-label": "Ask Cropy", rows: 3, maxlength: 4000 });
  const send = button("Send", submit);
  send.className = "input-primary";
  let endpoint = "";
  let personalKey = "";
  const keyInput = el("input", { type: "password", autocomplete: "off", spellcheck: "false",
    "aria-label": "Personal Gemini API key", placeholder: "Paste your Gemini API key" });
  const setup = el("details", { class: "chat-setup", hidden: true },
    el("summary", { text: "Connect Cropy" }),
    el("p", {}, "Sign in to ", el("a", { href: "https://aistudio.google.com/apikey", target: "_blank",
      rel: "noopener noreferrer", text: "Google AI Studio" }),
      ", create an API key and copy it here. The key goes directly to Google and is forgotten when this window reloads."),
    keyInput);
  const connect = button("Use for this session", () => {
    if (personalKey) {
      personalKey = "";
      connect.textContent = "Use for this session";
      keyInput.hidden = false;
      setup.querySelector("summary").textContent = "Connect Cropy";
      status.textContent = "";
      keyInput.focus();
      return;
    }
    if (!keyInput.value.trim()) return keyInput.focus();
    personalKey = keyInput.value.trim();
    keyInput.value = "";
    keyInput.hidden = true;
    setup.open = false;
    connect.textContent = "Forget key";
    setup.querySelector("summary").textContent = "Using your personal Gemini key";
    status.textContent = "";
    input.focus();
  });
  keyInput.onkeydown = e => {
    if (e.key === "Enter") { e.preventDefault(); e.stopPropagation(); connect.click(); }
  };
  setup.append(connect);
  const config = fetch(new URL("./assistant-config.json", import.meta.url))
    .then(response => response.ok ? response.json() : null).catch(() => null)
    .then(value => {
      endpoint = value?.endpoint || "";
      setup.hidden = !!endpoint;
      setup.open = !endpoint;
    });
  const include = el("input", { type: "checkbox" });
  const label = el("span");
  const source = block("label", "chat-source", include, label);
  const refs = new Set();
  const files = el("select", { "aria-label": "Attach a reference file" });
  const attachments = block("div", "chat-files");
  const preview = el("pre");
  const details = el("details", { class: "chat-preview" }, el("summary", { text: "Preview context" }), preview);
  const suggestions = block("div", "chat-intro");
  let current, pending, suggestion;

  function toggle() {
    panel.hidden = !panel.hidden;
    toggleButton.setAttribute("aria-expanded", String(!panel.hidden));
    if (!panel.hidden) {
      refresh();
      input.focus();
    } else toggleButton.focus();
  }

  function clear() {
    pending?.abort();
    pending = null;
    send.textContent = "Send";
    status.textContent = "";
    history.length = 0;
    suggestion = null;
    log.replaceChildren(suggestions);
  }

  function reset() {
    clear();
    refs.clear();
    input.value = "";
    include.checked = false;
    current = null;
    preview.textContent = "";
    details.open = false;
  }

  function attachable(path) {
    const data = workspace.read(path);
    return data && !sensitive(path) && isText(path, data);
  }

  function context() {
    const snapshot = include.checked && !source.hidden ? capture(active(), editor) : null;
    const references = Array.from(refs, name => {
      if (!attachable(name)) throw new Error("Remove the unavailable reference " + name);
      const tab = tabs.find(t => t.path === name && t.model);
      const raw = tab?.form ? JSON.stringify(tab.form.data, null, 2) : tab?.model?.getValue()
        ?? new TextDecoder().decode(workspace.read(name).subarray(0, 12000));
      return { name, text: checkText(excerpt(name, raw, 2400)) };
    });
    const payload = snapshot || references.length ? { name: snapshot?.name ?? "", kind: snapshot?.kind ?? "",
      text: snapshot?.text ?? "", references } : undefined;
    return { snapshot, payload };
  }

  function showPreview() {
    details.hidden = !include.checked && !refs.size;
    preview.textContent = "";
    if (!details.open || details.hidden) return;
    try {
      const { payload } = context();
      preview.textContent = [payload, ...(payload?.references ?? [])].filter(f => f?.name)
        .map(f => f.name + "\n" + f.text).join("\n\n");
    } catch (error) { preview.textContent = error.message; }
  }

  function refresh() {
    const tab = active();
    if (tab !== current) {
      current = tab;
      include.checked = false;
      refs.delete(tab?.path);
    }
    if (panel.hidden) return;
    source.hidden = !tab?.model || sensitive(tab.path);
    updateScope();
    files.replaceChildren(new Option(refs.size === 2 ? "Two references attached" : "+ Reference file…", ""));
    for (const name of workspace.files()) {
      if (name !== tab?.path && !refs.has(name) && attachable(name)) files.add(new Option(name, name));
    }
    files.disabled = refs.size === 2;
    attachments.replaceChildren(...Array.from(refs, name => button(name + " ×", () => {
      refs.delete(name);
      refresh();
    }, "Remove " + name)));
    const question = tab?.form ? "Which fields are required in this " + tab.form.kind + " editor?"
      : tab?.model ? "Explain the selected text and suggest a check." : "How do I set up my first experiment?";
    suggestions.replaceChildren(el("strong", { text: "I’m Cropy, the cropsimpy assistant." }),
      el("p", { text: "Ask about DSSAT inputs, debug a script or review a suggested change." }),
      el("p", { text: "Click a form field or select text, then check Include to share it." }),
      el("small", { text: "For professional use by adults in supported free-tier regions. Google may use chats to improve its products." }),
      button(question, () => { input.value = question; input.focus(); }));
    showPreview();
  }
  function updateScope() {
    if (panel.hidden) return;
    const tab = active();
    const field = tab?.form?.controls.focused();
    const scope = field ? " · " + field.input.getAttribute("aria-label") + " and related fields"
      : tab?.form ? " (form excerpt)" : " or selection";
    label.textContent = tab?.path ? "Include " + tab.path + scope : "";
    showPreview();
  }
  const page = document.querySelector("#page");
  for (const event of ["focusin", "input", "change", "click"]) {
    page.addEventListener(event, updateScope);
  }
  include.onchange = showPreview;
  details.ontoggle = showPreview;
  files.onchange = () => {
    if (files.value && refs.size < 2) refs.add(files.value);
    refresh();
  };
  editor.onDidChangeCursorSelection(() => { if (details.open && !panel.hidden) showPreview(); });

  function review(snapshot, edit) {
    const note = el("span", { role: "status" });
    const buttons = block("div", "chat-actions");
    const box = block("section", "chat-proposal", el("strong", { text: "Proposed edit · " + edit.path }),
      block("pre", "chat-before", edit.before || "(empty)"), block("pre", "chat-after", edit.after || "(delete)"),
      buttons, note);
    const apply = button("Apply edit", async () => {
      apply.disabled = true;
      try {
        await snapshot.apply(edit, active, inputs);
        buttons.remove();
        note.textContent = active().form ? "Applied to draft. Save to update the file." : "Applied. Undo in the text editor.";
        showPreview();
      } catch (error) {
        note.textContent = error.message;
        apply.disabled = false;
      }
    });
    apply.className = "input-primary";
    buttons.append(apply, button("Discard", () => box.remove()));
    return box;
  }

  function message(role, text) {
    const node = block("div", "chat-message " + role);
    node.append(el("strong", { text: role === "user" ? "You" : "Cropy" }));
    // Never render remote Markdown as HTML or execute its code.
    text.split(/```[^\n]*\n([\s\S]*?)```/g).forEach((part, i) => {
      if (i % 2) {
        const copy = button("Copy", async () => {
          try { await navigator.clipboard.writeText(part); copy.textContent = "Copied"; }
          catch { copy.textContent = "Select and copy"; }
        });
        node.append(block("pre", "chat-code", part), copy);
      } else node.append(el("div", { text: part.trim() }));
    });
    log.append(node);
    log.scrollTop = log.scrollHeight;
    return node;
  }

  async function submit() {
    if (pending) { pending.abort(); return; }
    await config;
    if (!personalKey && !endpoint) {
      setup.open = true;
      keyInput.focus();
      status.textContent = "Connect Cropy above before sending.";
      return;
    }
    const question = input.value.trim();
    if (!question) return input.focus();
    let request;
    try {
      checkText(question);
      request = context();
    } catch (error) { status.textContent = error.message; return; }
    suggestion?.remove();
    suggestion = null;
    suggestions.remove();
    const controller = new AbortController();
    pending = controller;
    const questionNode = message("user", question);
    const { snapshot, payload } = request;
    const messages = recentMessages(history, question);
    status.textContent = "Asking Cropy…";
    input.value = "";
    send.textContent = "Stop";
    const timer = setTimeout(() => controller.abort(), 60000);
    try {
      const data = { messages, context: payload };
      const result = personalKey
        ? await askGemini(personalKey, data, controller.signal)
        : await askRelay(endpoint, data, controller.signal);
      if (pending !== controller || controller.signal.aborted) return;
      history.push([question, result.text]);
      if (history.length > 3) history.shift();
      const node = message("assistant", result.text);
      if (snapshot && result.edit) {
        suggestion = review(snapshot, result.edit);
        node.append(suggestion);
      }
      status.textContent = "";
      log.scrollTop = log.scrollHeight;
    } catch (error) {
      if (pending !== controller) return;
      questionNode.remove();
      if (!input.value) input.value = question;
      status.textContent = controller.signal.aborted ? "Request stopped." : error.message;
    } finally {
      clearTimeout(timer);
      if (pending === controller) {
        pending = null;
        send.textContent = "Send";
      }
    }
  }
  input.onkeydown = event => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      event.stopPropagation();
      submit();
    }
  };
  panel.onkeydown = event => { if (event.key === "Escape") toggle(); };
  panel.append(block("div", "chat-header", el("strong", { text: "Cropy" }),
      button("New chat", () => { reset(); refresh(); }), button("✕", toggle, "Close Cropy")),
    setup, log, block("div", "chat-compose", source, attachments, files, details,
      el("small", { text: "Google may review your question, recent chat and chosen excerpts. Large tables are sampled. Keep sensitive data out of chat." }),
      status, input, block("div", "chat-actions", el("small", { text: MODEL.replace("gemini-", "Gemini ").replace("flash-lite", "Flash-Lite") }), send)));
  clear();
  return { refresh, toggle, reset };
}
