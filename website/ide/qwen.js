// Hosted and direct chat use the same validated MCP dispatcher. Only the IDE
// can execute tools. A continuation carries just the latest bounded results.
import { contentsFor, proposal } from "./gemini.js";
import { publicChat, webSession } from "./cropy-session.js";
import { sdkContext } from "./cropy-sdk.js";

export function qwenEndpoint(runtime, location) {
  if (!runtime.cropyEndpoint) return null;
  const endpoint = new URL(runtime.cropyEndpoint);
  if (endpoint.href === "http://127.0.0.1:18766/v1/chat" &&
      (location.origin === "http://127.0.0.1:18765" || location.protocol === "app:")) return endpoint.href;
  if (endpoint.href === publicChat || runtime.cropySitekey !== undefined) {
    if (endpoint.href === publicChat && location.origin === "https://cropsimpy.agronomia.uy" &&
        /^0x[\w-]{20,26}$/.test(runtime.cropySitekey)) return publicChat;
    throw new Error("This Cropy build is only available on the cropsimpy Web IDE.");
  }
  if (endpoint.protocol === "https:" && endpoint.origin === location.origin && endpoint.pathname === "/v1/chat" &&
      !endpoint.search && !endpoint.hash && !endpoint.username && !endpoint.password) return endpoint.href;
  throw new Error("Unrecognized Cropy service for this IDE build.");
}

async function start(request, runtime, agent, workspace) {
  const messages = request.contents;
  const parts = messages.at(-1).parts;
  const question = parts.at(-1).text;
  const history = messages.slice(0, -1).map(m => ({ text: m.parts[0].text }));
  const context = parts.slice(0, -1).filter(p => p.text).map(p => p.text).join("\n");
  const images = parts.filter(p => p.inlineData).map(p => p.inlineData);
  const build = [runtime.ideVersion, runtime.reference ?? runtime.wheel].join(":");
  const body = { question, history, context, images, build, agent };
  // A missing or mismatched index must not prevent the user from asking for help.
  const sdk = await sdkContext(body, runtime, workspace).catch(() =>
    "SDK index unavailable. Check the current IDE examples for API details.");
  if (sdk) body.sdk = sdk;
  return body;
}

// Each HTTP attempt owns its own poller. Queue checks share the existing bearer
// and never renew it, resend a question or advance an Agent task.
function watchQueue(headers, signal, status) {
  const previous = status.textContent;
  let shown = previous;
  const active = new AbortController();
  function display(text) {
    if (status.textContent !== shown || shown === text) return;
    status.textContent = shown = text;
  }
  function stop() {
    if (active.signal.aborted) return;
    clearTimeout(timer);
    signal.removeEventListener("abort", stop);
    active.abort();
    display(previous);
  }
  async function poll() {
    if (active.signal.aborted) return;
    try {
      const response = await fetch("https://cropy.agronomia.uy/v1/queue", {
        method: "POST", credentials: "omit", redirect: "error", cache: "no-store",
        headers, body: "{}", signal: AbortSignal.any([active.signal, AbortSignal.timeout(5000)]),
      });
      if (!response.ok) return stop();
      const { position } = await response.json();
      if (active.signal.aborted) return;
      if (position === 0) {
        display("Processing…");
        return; // The request has left the queue.
      }
      if (position === null) display(previous);
      else if (Number.isSafeInteger(position) && position > 0 && position <= 10) {
        display("In queue · #" + position + (position === 1 ? " (next)" : ""));
      } else return stop();
    } catch {
      // An unavailable status endpoint must never interrupt a working chat.
      return stop();
    }
    timer = setTimeout(poll, 2500);
  }
  let timer = setTimeout(poll, 1000);
  signal.addEventListener("abort", stop, { once: true });
  return stop;
}

// The service and the IDE can update independently. Preserve actionable
// guidance from older gateways without surfacing their hardware or model.
function serviceMessage(error) {
  if (typeof error !== "string" || !error.trim()) return "Cropy is unavailable. Please retry.";
  const text = error.replace(/\bGPU time limit\b/i, "time limit");
  if (/\bGPU\b/i.test(text)) return "Cropy is busy. Try again shortly.";
  return text.replace(/\b(?:Gemma|Qwen|Gemini)\b/gi, "Cropy");
}

export function qwenSession(endpoint, runtime, slot, status, workspace) {
  const authorize = endpoint === publicChat ? webSession(runtime.cropySitekey, slot) : null;
  const sessions = new WeakMap();
  // Rotate per chat, independently of authentication. Nothing goes to local storage.
  let chat;
  async function send(body, signal, retries = 2, renewed = false) {
    signal?.throwIfAborted();
    const headers = { "Content-Type": "application/json" };
    if (authorize) headers.Authorization = "Bearer " + await authorize(signal);
    signal?.throwIfAborted();
    const timeout = AbortSignal.timeout(320000);
    const request = signal ? AbortSignal.any([signal, timeout]) : timeout;
    const stopQueue = authorize && status ? watchQueue(headers, request, status) : null;
    let response, result;
    try {
      response = await fetch(endpoint, { method: "POST", credentials: "omit", redirect: "error",
        headers, body: JSON.stringify(body), signal: request });
      result = await response.json().catch(() => null);
    } catch {
      signal?.throwIfAborted();
      throw new Error("Could not reach Cropy. Check the connection and retry.");
    } finally {
      stopQueue?.();
    }
    signal?.throwIfAborted();
    if (authorize && response.status === 401) {
      if (renewed) throw new Error("Cropy could not verify this session. Please retry.");
      // A 401 always precedes inference. Resubmit only this HTTP request.
      await authorize(signal, true);
      return send(body, signal, retries, true);
    }
    if (body.continuation && response.status === 503 && retries > 0) {
      // Only retry submission of an already completed tool response. Never rerun the tool.
      const seconds = Math.min(10, Math.max(0.25, Number(response.headers.get("Retry-After")) || 2));
      signal?.throwIfAborted();
      await new Promise((resolve, reject) => {
        const cancel = () => { clearTimeout(timer); reject(signal.reason); };
        const timer = setTimeout(() => { signal?.removeEventListener("abort", cancel); resolve(); }, seconds * 1000);
        signal?.addEventListener("abort", cancel, { once: true });
      });
      return send(body, signal, retries - 1, renewed);
    }
    if (!response.ok) throw Object.assign(new Error(serviceMessage(result?.error)),
      { status: response.status, retryAfter: Number(response.headers.get("Retry-After")) });
    if (!result) throw new Error("Invalid response from Cropy.");
    return result;
  }
  return {
    available: true, qwen: true,
    newChat() {
      if (endpoint === publicChat) chat = crypto.randomUUID().replaceAll("-", "");
    },
    async ask(payload, signal) {
      const body = await start({ contents: contentsFor(payload) }, runtime, false);
      if (chat) body.chat = chat;
      const answer = await send(body, signal);
      let data;
      try { data = JSON.parse(answer.text); } catch {
        // Show it as inert text. Only structured responses can propose an edit.
        if (typeof answer.text === "string" && !/^\s*(?:\{|```json)/i.test(answer.text)) data = { text: answer.text };
      }
      if (typeof data?.text !== "string" || !data.text.trim()) throw new Error("Cropy returned an incomplete answer.");
      const edit = proposal(payload.context, data.edit);
      return { text: data.text.slice(0, 12000), ...(edit ? { edit } : {}) };
    },
    async generate(request, signal) {
      const tools = (request.tools?.[0].functionDeclarations ?? []).map(tool => tool.name);
      const continuation = sessions.get(signal ?? request.contents);
      const body = continuation ? { continuation,
        results: request.contents.at(-1).parts.map(p => p.functionResponse) } : await start(request, runtime, true, workspace);
      if (chat && !continuation) body.chat = chat;
      const answer = await send({ ...body, tools }, signal);
      if (answer.calls?.length && answer.continuation) {
        sessions.set(signal ?? request.contents, answer.continuation);
        return { parts: answer.calls.map(functionCall => ({ functionCall })) };
      }
      sessions.delete(signal ?? request.contents);
      return { parts: [{ text: answer.text }] };
    },
  };
}
