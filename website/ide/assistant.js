import { element as el } from "./util.js";
import { imageDraft } from "./assistant-images.js";
import { runAgent } from "./cropy-agent.js";
import { permitted, workspaceTools } from "./cropy-tools.js";
import { qwenEndpoint, qwenSession } from "./qwen.js";
import { publicChat } from "./cropy-session.js";
import { vault } from "./cropy-vault.js";
import { previewKeys } from "./cropy-access.js";
import { sessionKeys } from "./gemini.js";
import { capture, checkText, excerpt, recentMessages, sensitive } from "./assistant-context.js";

const button = (text, onclick, title = text) => el("button", { type: "button", text, title, onclick });
const block = (tag, cls, ...children) => el(tag, { class: cls }, ...children);

// Replacing the text for a retry, a queue update or a success also clears the warning style.
function showWarning(node, text) {
  node.replaceChildren(el("span", { class: "chat-warning", text }));
}

export function createAssistant(params) {
  const { workspace, active, tabs, editor, inputs, isText } = params;
  const endpoint = qwenEndpoint(params.runtime, window.location);
  const agent = el("input", { id: "cropy-agent", type: "checkbox", "aria-describedby": "cropy-agent-permissions" });
  const agentMode = el("label", { class: "chat-source chat-mode", title: "Let Cropy edit files and run Python" },
    agent, el("strong", { text: "Agent" }));
  const info = el("section", { id: "cropy-info", "aria-label": "Cropy permissions and privacy", tabindex: 0, hidden: true },
    el("strong", { text: "Permissions and privacy" }),
    el("p", { id: "cropy-agent-permissions", text: "Agent can edit files, run Python and share workspace excerpts and results. " +
      (window.cropsimpyDesktop ? "Native Python can access this computer." : "Python can access the network.") }),
    el("p", { text: endpoint === publicChat
      ? "Cropy can send your messages, images and context to Google Gemini. On the free tier, Google may review inputs and use them to improve its products."
      : endpoint ? "Messages, images and context go to the Cropy server."
      : "Google Gemini processes your messages, images and context. Google may review free-tier inputs and use them to improve its products." }),
    endpoint === publicChat ? el("p", { text: "Cropy saves chat text and tool status for up to 30 days for troubleshooting. It does not store images or file excerpts separately." }) : null,
    el("p", { text: "Use trusted workspaces and keep sensitive data out of chat." }));
  function setInfo(open) {
    info.hidden = !open;
    infoToggle.setAttribute("aria-expanded", String(open));
  }
  const infoToggle = el("button", { id: "cropy-info-toggle", type: "button", title: "Cropy permissions and privacy",
    "aria-label": "Cropy permissions and privacy", "aria-expanded": "false", "aria-controls": info.id,
    onclick: () => setInfo(info.hidden) }, el("span", { "aria-hidden": "true", text: "i" }));
  agent.onchange = () => { if (!agent.checked) pending?.abort(); };
  const panel = document.querySelector("#assistant");
  const toggleButton = document.querySelector("#assistant-toggle");
  const history = [];
  const log = el("div", { class: "chat-log", role: "log", "aria-live": "polite" });
  const status = el("div", { class: "chat-status", role: "status" });
  const input = el("textarea", { placeholder: "Ask Cropy or paste an image…",
    "aria-label": "Ask Cropy", rows: 2, maxlength: 4000 });
  const photos = imageDraft(input);
  const send = button("Send", submit);
  send.className = "input-primary";
  const verification = el("div", { class: "chat-verification", "aria-label": "Verify your browser" });
  const keys = endpoint ? qwenSession(endpoint, params.runtime, verification, status, workspace) : sessionKeys(previewKeys);
  const keyInput = el("input", { type: "password", autocomplete: "off", spellcheck: "false",
    "aria-label": "Gemini API key", placeholder: "Paste your Gemini API key" });
  // Password fields collapse newlines. Retain separate pasted lines only until submit.
  let pasted = "";
  keyInput.onpaste = event => {
    const value = event.clipboardData?.getData("text/plain")?.trim();
    if (!value?.includes("\n")) return;
    event.preventDefault();
    pasted = value;
    keyInput.value = "••••••••";
  };
  keyInput.oninput = () => { pasted = ""; };
  const storageNote = el("small", { class: "chat-storage", role: "status" });
  let storage;
  function restore() {
    if (endpoint) return;
    storage ??= vault.load().then(value => {
      if (value) {
        keys.set(value);
        forget.hidden = false;
      }
    }).catch(() => {
      storageNote.textContent = "Couldn’t read the saved key. Paste it again to reconnect.";
      forget.hidden = false;
    });
    return storage;
  }
  const forget = button("Forget key", async () => {
    pending?.abort();
    keys.set("");
    hidePrompt();
    forget.disabled = true;
    storage = vault.forget().then(() => {
      forget.hidden = true;
      storageNote.textContent = "";
    }).catch(() => {
      storageNote.textContent = "Couldn’t remove the saved key. Try Forget key again.";
    });
    await storage;
    forget.disabled = false;
    input.focus();
  });
  forget.hidden = true;
  const setup = el("section", { class: "chat-setup", hidden: true },
    el("a", { href: "https://aistudio.google.com/apikey", target: "_blank",
      rel: "noopener noreferrer", text: "Get a Gemini API key ↗" }),
    keyInput, el("small", { text: "This device will remember your key. Use Forget key to remove it." }));
  function hidePrompt() {
    setup.hidden = true;
    pasted = "";
    keyInput.value = "";
  }
  function promptKey() {
    status.textContent = "";
    setup.hidden = false;
    keyInput.focus();
  }
  const connect = button("Use key & send", () => {
    if (pending) return;
    if (!keyInput.value.trim()) return keyInput.focus();
    const value = (pasted || keyInput.value).trim();
    keys.set(value);
    hidePrompt();
    forget.hidden = false;
    forget.disabled = true;
    storageNote.textContent = "";
    storage = vault.save(value).catch(() => {
      storageNote.textContent = "Secure storage unavailable. This key will work for this session only.";
    }).finally(() => { forget.disabled = false; });
    submit();
  });
  connect.className = "input-primary";
  keyInput.onkeydown = e => {
    if (e.key === "Enter") { e.preventDefault(); e.stopPropagation(); connect.click(); }
  };
  setup.append(block("div", "chat-actions", button("Cancel", () => { hidePrompt(); input.focus(); }), connect));
  const include = el("input", { type: "checkbox" });
  const label = el("span");
  const source = block("label", "chat-source", include, label);
  const refs = new Set();
  const files = el("select", { "aria-label": "Attach a reference file" });
  const attachments = block("div", "chat-files");
  const preview = el("pre");
  const details = el("details", { class: "chat-preview" }, el("summary", { text: "Preview context" }), preview);
  const suggestions = block("div", "chat-intro");
  let current, pending, suggestion, runningTool;

  function toggle() {
    panel.hidden = !panel.hidden;
    toggleButton.setAttribute("aria-expanded", String(!panel.hidden));
    if (!panel.hidden) {
      restore();
      refresh();
      input.focus();
    } else {
      setInfo(false);
      hidePrompt();
      toggleButton.focus();
    }
  }

  function clear() {
    setInfo(false);
    pending?.abort();
    pending = null;
    send.textContent = "Send";
    status.textContent = "";
    hidePrompt();
    history.length = 0;
    keys.newChat?.();
    photos.show([]);
    suggestion = null;
    log.replaceChildren(suggestions);
  }

  function reset() {
    clear();
    agent.checked = false;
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
    } catch (error) { showWarning(preview, error.message); }
  }

  function refresh() {
    const tab = active();
    if (tab !== current) {
      current = tab;
      include.checked = false;
      if (tab?.model) refs.delete(tab.path);
    }
    if (panel.hidden) return;
    source.hidden = !tab?.model || sensitive(tab.path);
    updateScope();
    files.replaceChildren(new Option(refs.size === 2 ? "Two references attached" : "+ Reference file…", ""));
    for (const name of workspace.files()) {
      if ((name !== tab?.path || workspace.isLinked(name)) && !refs.has(name) && attachable(name)) files.add(new Option(name, name));
    }
    files.disabled = refs.size === 2;
    attachments.replaceChildren(...Array.from(refs, name => button(name + " ×", () => {
      refs.delete(name);
      refresh();
    }, "Remove " + name)));
    const question = tab?.form ? "Which fields are required in this " + tab.form.kind + " editor?"
      : tab?.model ? "Explain the selected text and suggest a check." : "How do I set up my first experiment?";
    suggestions.replaceChildren(el("strong", { text: "I’m Cropy, the cropsimpy assistant." }),
      button(question, () => { input.value = question; input.focus(); }));
    showPreview();
  }
  function updateScope() {
    if (panel.hidden) return;
    const tab = active();
    const field = tab?.form?.controls.focused();
    const scope = field ? " · " + field.input.getAttribute("aria-label") + " and related fields"
      : tab?.form ? " (form excerpt)" : " or selection";
    label.title = label.textContent = tab?.path ? "Include " + tab.path + scope : "";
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
        showWarning(note, error.message);
        apply.disabled = false;
      }
    });
    apply.className = "input-primary";
    buttons.append(apply, button("Discard", () => box.remove()));
    return box;
  }

  function message(role, text, pictures = []) {
    const node = block("div", "chat-message " + role);
    node.append(el("strong", { text: role === "user" ? "You" : "Cropy" }));
    if (pictures.length) {
      node.append(block("div", "chat-images", ...pictures.map(({ thumbnail }, i) =>
        el("img", { src: thumbnail, alt: "Attached image " + (i + 1) }))));
    }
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

  function remember(question, answer) {
    history.push([question, answer]);
    if (history.length > 3) history.shift();
  }

  function fileReport(node, files) {
    const report = block("div", "chat-saved");
    report.append(el("strong", { text: files.length ? "Saved in workspace" : "No workspace files changed." }));
    const missing = el("span", { class: "chat-warning", role: "status" });
    for (const path of files) {
      report.append(button(path, () => {
        if (workspace.isFile(path)) params.openFile(path);
        else missing.textContent = "This file has been moved or removed.";
      }, "Open " + path));
    }
    if (files.length) report.append(missing);
    node.append(report);
    log.scrollTop = log.scrollHeight;
  }

  function showTool(name, args) {
    const action = name === "search_sdk" ? "Search SDK" : name === "inspect_sdk" ? "Inspect SDK"
      : name.charAt(0).toUpperCase() + name.slice(1).replaceAll("_", " ");
    const detail = name === "search_sdk" ? args?.query : name === "inspect_sdk" ? args?.symbol : args?.path;
    const title = action + (detail ? " · " + detail : "");
    const summary = el("summary", { text: "… " + title });
    const step = block("details", "chat-tool", summary, el("pre", { text: JSON.stringify(args, null, 2) }));
    log.append(step);
    log.scrollTop = log.scrollHeight;
    const owner = pending;
    if (name === "run_file" || name === "run_python") runningTool = owner;
    return result => {
      if (runningTool === owner) runningTool = null;
      summary.classList.toggle("chat-warning", result.ok === false);
      summary.textContent = (result.ok === false ? "× " : "✓ ") + title;
      step.append(el("pre", { text: JSON.stringify(result, null, 2) }));
    };
  }

  function stopRun() {
    if (!runningTool || runningTool !== pending) return false;
    runningTool.abort();
    return true;
  }

  async function submit() {
    if (pending) { pending.abort(); return; }
    const text = input.value.trim();
    const draft = photos.items;
    if (!text && !draft.length) return input.focus();
    await restore();
    const pictures = await Promise.all(draft.map(item => item.ready));
    if (pending || input.value.trim() !== text || draft !== photos.items || panel.hidden) return;
    if (pictures.includes(null)) {
      photos.note.textContent = "Remove the unreadable image before sending.";
      return;
    }
    // Images alone invite an explanation. Only a typed request can initiate tools.
    const question = text || (navigator.language.startsWith("es")
      ? "Explicá lo que ves en las imágenes y qué debería revisar."
      : "Explain what you see in the attached images and what I should check.");
    let request;
    try {
      checkText(question);
      request = context();
    } catch (error) { showWarning(status, error.message); return; }
    setInfo(false);
    if (!keys.available || !setup.hidden) return promptKey();
    suggestion?.remove();
    suggestion = null;
    suggestions.remove();
    const controller = new AbortController();
    pending = controller;
    const questionNode = message("user", text, pictures);
    photos.show([]);
    const { snapshot, payload } = request;
    const messages = recentMessages(history, question);
    status.textContent = "Asking Cropy…";
    input.value = "";
    send.textContent = "Stop";
    let steps = 0;
    const original = active()?.path;
    const activePath = permitted(original) ? original : null;
    const saved = new Set();
    const savedFiles = () => [...saved].filter(path => workspace.isFile(path));
    try {
      const data = { messages, context: payload, images: pictures.map(p => p.image) };
      const result = agent.checked && text
        ? await runAgent({ keys, mcp: workspaceTools(params), activePath, payload: data,
          signal: controller.signal, onSaved: path => saved.add(path),
          onTool(name, args) { steps++; return showTool(name, args); } })
        : await keys.ask(data, controller.signal);
      if (pending !== controller || controller.signal.aborted) return;
      remember(question, result.text);
      const node = message("assistant", result.text);
      if (steps) fileReport(node, savedFiles());
      if (snapshot && result.edit) {
        suggestion = review(snapshot, result.edit);
        node.append(suggestion);
      }
      status.textContent = "";
      log.scrollTop = log.scrollHeight;
    } catch (error) {
      if (pending !== controller) return;
      const cancelled = controller.signal.aborted || error.name === "AbortError";
      if (!steps) {
        questionNode.remove();
        if (!input.value && !photos.items.length) {
          input.value = text;
          photos.show(draft);
        }
      } else {
        const files = savedFiles();
        const stopped = "Stopped after " + steps + (steps === 1 ? " step." : " steps.");
        const notice = message("assistant", stopped);
        if (!cancelled) notice.classList.add("chat-warning");
        fileReport(notice, files);
        // Preserve the request across a failed turn so a follow-up can resume it.
        const note = files.length ? "Saved files " + JSON.stringify(files).slice(0, 1100) : "No workspace files changed.";
        remember(question, [stopped, note, activePath ? "Original file " + JSON.stringify(activePath) : "",
          cancelled ? "Cancelled by the user." : "Task incomplete. Check the workspace before continuing."].join(" "));
      }
      if (cancelled) status.textContent = "Request stopped.";
      else if (!endpoint && [400, 401, 403, 429].includes(error.status)) promptKey();
      else showWarning(status, error.message);
    } finally {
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
  panel.onkeydown = event => {
    if (event.key !== "Escape") return;
    if (info.hidden) return toggle();
    event.stopPropagation();
    setInfo(false);
    infoToggle.focus();
  };
  panel.append(block("div", "chat-header", el("strong", { text: "Cropy" }),
      infoToggle, forget, button("New chat", () => { reset(); refresh(); }), button("✕", toggle, "Close Cropy")),
    info, setup, storageNote, log, block("div", "chat-compose", source, attachments, details,
      status, verification, photos.note, block("div", "chat-draft", photos.row, input),
      block("div", "chat-actions", agentMode, files, send)));
  clear();
  return { refresh, toggle, reset, stopRun };
}
