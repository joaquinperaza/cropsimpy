// Only the published Web IDE can request anonymous sessions. The widget sitekey
// is public. Keep the bearer in this page's memory, outside the workspace.
export const publicChat = "https://cropy.agronomia.uy/v1/chat";
const sessionURL = "https://cropy.agronomia.uy/v1/session";
const failure = "Couldn’t verify this browser. Allow Cloudflare Turnstile and try again.";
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
      reject(new Error(failure));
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
        "unsupported-callback": () => reject(new Error(failure)),
        "error-callback": () => { reject(new Error(failure)); return true; },
      });
    }).catch(() => reject(new Error(failure)));
  }).finally(() => {
    clearTimeout(timer);
    signal?.removeEventListener("abort", cancel);
    if (id != null) widget.remove(id);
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
    if (typeof token !== "string" || !token || token.length > 2048) throw new Error(failure);
    const headers = { "Content-Type": "application/json" };
    // Keep an interrupted MCP task attached to the same verified visitor.
    if (bearer && Date.now() < expires + 1200000) headers.Authorization = "Bearer " + bearer;
    const deadline = AbortSignal.timeout(20000);
    let result;
    try {
      const response = await fetch(sessionURL, {
        method: "POST", credentials: "omit", redirect: "error", cache: "no-store",
        headers, body: JSON.stringify({ token }),
        signal: signal ? AbortSignal.any([signal, deadline]) : deadline,
      });
      if (response.status === 429) {
        const seconds = Number(response.headers.get("Retry-After"));
        const wait = seconds > 0 ? " in " + Math.ceil(seconds / 60) + " min" : " later";
        const reason = await response.json().catch(() => null);
        const message = reason?.error?.startsWith?.("More than 10 unrelated questions.")
          ? reason.error : "Too many requests. Try again" + wait + ".";
        throw Object.assign(new Error(message), { status: 429, retryAfter: seconds });
      }
      if (response.ok) result = await response.json();
    } catch (error) {
      signal?.throwIfAborted();
      if (error.status === 429) throw error;
      throw new Error(deadline.aborted ? timeout : failure);
    }
    signal?.throwIfAborted();
    if (typeof result?.token !== "string" || !/^[a-zA-Z0-9._~-]{1,2048}$/.test(result.token) ||
        !Number.isInteger(result.expires_in) || result.expires_in < 1 || result.expires_in > 1800) {
      throw new Error(failure);
    }
    bearer = result.token;
    expires = Date.now() + result.expires_in * 1000;
    clearTimeout(forget);
    forget = setTimeout(() => { bearer = null; }, result.expires_in * 1000 + 1200000);
    return bearer;
  };
}
