// A Qwen turn uses the same validated MCP dispatcher as Gemini. Only the IDE
// can execute tools. A continuation carries just the latest bounded results.
import { contentsFor, proposal } from "./gemini.js";
import { publicChat, webSession } from "./cropy-session.js";
import { lookupReference } from "./cropy-reference.js";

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

function start(request, runtime, agent) {
  const messages = request.contents;
  const parts = messages.at(-1).parts;
  const question = parts.at(-1).text;
  const history = messages.slice(0, -1).map(m => ({ text: m.parts[0].text }));
  const context = parts.slice(0, -1).filter(p => p.text).map(p => p.text).join("\n");
  const images = parts.filter(p => p.inlineData).map(p => p.inlineData);
  const build = [runtime.ideVersion, runtime.reference ?? runtime.wheel].join(":");
  return { question, history, context, images, build, agent };
}

export function qwenSession(endpoint, runtime, slot) {
  const authorize = endpoint === publicChat ? webSession(runtime.cropySitekey, slot) : null;
  const sessions = new WeakMap();
  async function send(body, signal, retries = 2, renewed = false) {
    signal?.throwIfAborted();
    const headers = { "Content-Type": "application/json" };
    if (authorize) headers.Authorization = "Bearer " + await authorize(signal);
    let response;
    try {
      const timeout = AbortSignal.timeout(320000);
      response = await fetch(endpoint, { method: "POST", credentials: "omit", redirect: "error",
        headers, body: JSON.stringify(body),
        signal: signal ? AbortSignal.any([signal, timeout]) : timeout });
    } catch {
      signal?.throwIfAborted();
      throw new Error("Could not reach Cropy on the Qwen server. Check the connection and retry.");
    }
    const result = await response.json().catch(() => null);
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
    if (!response.ok) throw Object.assign(new Error(result?.error || "Cropy is unavailable. Please retry."),
      { status: response.status, retryAfter: Number(response.headers.get("Retry-After")) });
    if (!result) throw new Error("Invalid response from Cropy.");
    return result;
  }
  return {
    available: true, qwen: true,
    async ask(payload, signal) {
      const body = start({ contents: contentsFor(payload) }, runtime, false);
      const symbols = body.question.match(/\b[A-Z]\w*\.\w+|\b\w+_\w+\b/g);
      if (runtime.reference) {
        const query = symbols?.join(" ") ?? body.question;
        const match = await lookupReference({ query: query.slice(0, 200), limit: 2 }, runtime);
        if (match.results.length) body.context = (body.context + "\nAPI for this build: " + JSON.stringify(match)).trim();
      }
      const answer = await send(body, signal);
      let data;
      try { data = JSON.parse(answer.text); } catch {
        // Some llama.cpp templates return ordinary Markdown even in JSON mode.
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
        results: request.contents.at(-1).parts.map(p => p.functionResponse) } : start(request, runtime, true);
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
