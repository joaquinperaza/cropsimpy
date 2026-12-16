// Only the published Web IDE can request anonymous sessions. The widget sitekey
// is public. Keep the bearer in this page's memory, outside the workspace.
export const publicChat = "https://cropy.agronomia.uy/v1/chat";
const sessionURL = "https://cropy.agronomia.uy/v1/session";
const loadFailure = "Couldn’t load Turnstile. Allow challenges.cloudflare.com and try again.";
const invalidSession = "Cropy returned an invalid session. Reload the IDE and try again.";

// Only a numeric diagnostic may leave the widget. Never display provider payloads.
function widgetError(stage, code) {
  const number = typeof code === "string" || typeof code === "number" ? String(code) : "";
  if (number === "110200") {
    return new Error("Turnstile (110200). Please ask the site owner to authorize cropsimpy.agronomia.uy in the Turnstile widget settings.");
  }
  const suffix = /^\d{3,6}$/.test(number) ? " (" + number + ")" : "";
  return new Error("Turnstile " + stage + suffix + ". Reload the IDE and try again.");
}
const timeout = "Verification timed out. Send your message again.";

let loading;
function loadWidget() {
  if (window.turnstile) return Promise.resolve(window.turnstile);
  return loading ??= new Promise((resolve, reject) => {
    const script = document.createElement("script");
    const fail = () => {
      clearTimeout(timer);
      script.remove();
      loading = null;
      reject(new Error(loadFailure));
    };
    const timer = setTimeout(fail, 15000);
    script.async = true;
    script.src = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";
    script.onerror = fail;
    script.onload = () => {
      clearTimeout(timer);
      if (window.turnstile) resolve(window.turnstile);
      else fail();
    };
    document.head.append(script);
  });
}

function challenge(sitekey, slot, signal) {
  signal?.throwIfAborted();
  const target = slot.ownerDocument.createElement("div");
  slot.append(target);
  let widget, id, cancel, timer;
  return new Promise((resolve, reject) => {
    cancel = () => reject(signal.reason);
    signal?.addEventListener("abort", cancel, { once: true });
    timer = setTimeout(() => reject(new Error(timeout)), 120000);
    loadWidget().then(api => {
      if (signal?.aborted) return;
      widget = api;
      id = api.render(target, {
        sitekey, action: "cropy", size: "flexible", retry: "never", "response-field": false,
        callback: resolve,
        "expired-callback": () => reject(new Error(timeout)),
        "timeout-callback": () => reject(new Error(timeout)),
        "unsupported-callback": () => reject(new Error("Turnstile needs a supported browser. Try an updated browser.")),
        "error-callback": code => { reject(widgetError("verification failed", code)); return true; },
      });
    }, () => reject(new Error(loadFailure))).catch(error => reject(widgetError("couldn’t open", error?.code)));
  }).finally(() => {
    clearTimeout(timer);
    signal?.removeEventListener("abort", cancel);
    try { if (id != null) widget.remove(id); } catch { /* Keep the original verification result. */ }
    target.remove();
  });
}

export function webSession(sitekey, slot) {
  let bearer, expires = 0, forget;
  return async function authorize(signal, renew = false) {
    signal?.throwIfAborted();
    if (!renew && bearer && Date.now() < expires - 10000) return bearer;
    const token = await challenge(sitekey, slot, signal);
    signal?.throwIfAborted();
    if (typeof token !== "string" || !token || token.length > 2048) throw widgetError("returned an invalid response");
    const headers = { "Content-Type": "application/json" };
    // Keep an interrupted MCP task attached to the same verified visitor.
    if (bearer && Date.now() < expires + 1200000) headers.Authorization = "Bearer " + bearer;
    const deadline = AbortSignal.timeout(20000);
    let response;
    try {
      response = await fetch(sessionURL, {
        method: "POST", credentials: "omit", redirect: "error", cache: "no-store",
        headers, body: JSON.stringify({ token }),
        signal: signal ? AbortSignal.any([signal, deadline]) : deadline,
      });
    } catch {
      signal?.throwIfAborted();
      throw new Error(deadline.aborted ? "Cropy verification timed out. Try again."
        : "Couldn’t reach Cropy for verification. Check your connection and try again.");
    }
    signal?.throwIfAborted();
    if (response.status === 429) {
      const seconds = Number(response.headers.get("Retry-After"));
      const wait = seconds > 0 ? " in " + Math.ceil(seconds / 60) + " min" : " later";
      const reason = await response.json().catch(() => null);
      const message = reason?.error?.startsWith?.("More than 10 unrelated questions.") && seconds > 0
        ? "More than 10 unrelated questions. This session is paused for " + Math.ceil(seconds / 60) + " min."
        : "Too many requests. Try again" + wait + ".";
      throw Object.assign(new Error(message), { status: 429, retryAfter: seconds });
    }
    if (!response.ok) {
      const reason = response.status >= 500 ? "Cropy verification is unavailable" : "Cropy rejected verification";
      throw Object.assign(new Error(reason + " (HTTP " + response.status + "). Try again later."), { status: response.status });
    }
    const result = await response.json().catch(() => null);
    signal?.throwIfAborted();
    if (deadline.aborted) throw new Error("Cropy verification timed out. Try again.");
    if (typeof result?.token !== "string" || !/^[a-zA-Z0-9._~-]{1,2048}$/.test(result.token) ||
        !Number.isInteger(result.expires_in) || result.expires_in < 1 || result.expires_in > 1800) {
      throw new Error(invalidSession);
    }
    bearer = result.token;
    expires = Date.now() + result.expires_in * 1000;
    clearTimeout(forget);
    forget = setTimeout(() => { bearer = null; }, result.expires_in * 1000 + 1200000);
    return bearer;
  };
}
