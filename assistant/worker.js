import { askGemini } from "../website/ide/gemini.js";

const origins = new Set(["https://cropsimpy.agronomia.uy", "app://cropsimpy"]);
// Supported countries for the free service, excluding the EEA, Switzerland and UK.
// https://ai.google.dev/gemini-api/docs/available-regions and /docs/terms
const regions = new Set(`
  AL DZ AS AD AO AI AQ AG AR AM AW AU AZ BS BH BD BB BZ BJ BM BT BO BA BW BR IO VG BN BF BI
  CV KH CM CA BQ KY CF TD CL CX CC CO KM CK CR CI CW CD DJ DM DO EC EG SV GQ ER SZ ET FK FO
  FJ GA GM GE GH GI GL GD GU GT GG GN GW GY HT HM HN IN ID IQ IM IL JM JP JE JO KZ KE KI XK
  KW KG LA LB LS LR LY MG MW MY MV ML MH MR MU MX FM MD MC MN ME MS MA MZ NA NR NP NC NZ NI
  NE NG NU NF MK MP OM PK PW PS PA PG PY PE PH PN PR QA CG RW BL SH KN LC PM VC WS SM ST SA
  SN RS SC SL SG SB SO ZA GS KR SS LK SD SR SY TW TJ TZ TH TL TG TK TO TT TN TM TC TV TR UG
  UA AE US UM UY VI UZ VU VA VE VN WF EH YE ZM ZW
`.trim().split(/\s+/));

const maxBytes = 192 * 1024;
async function readJSON(request) {
  if (!request.body) throw new Error("Missing body");
  if (Number(request.headers.get("Content-Length")) > maxBytes) throw new RangeError();
  const reader = request.body.getReader();
  const decoder = new TextDecoder("utf-8", { fatal: true });
  let size = 0;
  let body = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    size += value.length;
    if (size > maxBytes) {
      await reader.cancel();
      throw new RangeError();
    }
    body += decoder.decode(value, { stream: true });
  }
  return JSON.parse(body + decoder.decode());
}

function limited(seconds = 60, error = "The assistant is busy. Please try again later.") {
  return { status: 429, error, seconds };
}

// Keep only retry times and indexes between requests on this isolate, never messages or credentials.
export function createWorker() {
  const readyAt = [];
  let next = 0;
  async function ask(env, keys, body, signal) {
    const now = Date.now();
    const start = next % keys.length;
    let earliest = Infinity;
    let tries = 0;
    for (let offset = 0; offset < keys.length && tries < 3; offset++) {
      const i = (start + offset) % keys.length;
      if (readyAt[i] > now) {
        earliest = Math.min(earliest, readyAt[i]);
        continue;
      }
      if (!(await env.UPSTREAM_LIMIT.limit({ key: "gemini" })).success) return limited();
      tries++;
      try {
        return await askGemini(keys[i], body, signal);
      } catch (error) {
        if (error.status !== 429 || error.exhausted) {
          if (![400, 422, 429, 502, 503].includes(error.status)) throw error;
          return { status: error.status, error: error.message, seconds: error.retryAfter };
        }
        // Only a transient 429 can advance to another independently provisioned key.
        readyAt[i] = Date.now() + 1000 * error.retryAfter;
        earliest = Math.min(earliest, readyAt[i]);
        next = (i + 1) % keys.length;
      }
    }
    return limited(Math.max(1, Math.ceil((earliest - Date.now()) / 1000)));
  }

  return {
    async fetch(request, env) {
      const origin = request.headers.get("Origin");
      const headers = new Headers({ "Cache-Control": "no-store", Vary: "Origin" });
      function send({ status = 200, text, edit, error, seconds }) {
        if (seconds) headers.set("Retry-After", String(seconds));
        return Response.json(error ? { error } : { text, edit }, { status, headers });
      }
      if (new URL(request.url).pathname !== "/chat") return send({ status: 404, error: "Unknown path." });
      if (!origins.has(origin)) return send({ status: 403, error: "Unknown IDE origin." });
      headers.set("Access-Control-Allow-Origin", origin);
      headers.set("Access-Control-Expose-Headers", "Retry-After");
      if (request.method === "OPTIONS") {
        headers.set("Access-Control-Allow-Methods", "POST");
        headers.set("Access-Control-Allow-Headers", "Content-Type");
        headers.set("Access-Control-Max-Age", "600");
        return new Response(null, { status: 204, headers });
      }
      if (request.method !== "POST") return send({ status: 405, error: "Send a POST request." });
      if (!regions.has(request.cf?.country)) {
        return send({ status: 403, error: "The free Gemini assistant is unavailable in your region." });
      }
      if (request.headers.get("Content-Type")?.split(";")[0].trim().toLowerCase() !== "application/json") {
        return send({ status: 415, error: "Send JSON." });
      }
      const keys = [...new Set((env.GEMINI_APIKEYS || "").split("\n").map(s => s.trim()).filter(Boolean))];
      if (!keys.length || !env.CLIENT_LIMIT || !env.UPSTREAM_LIMIT) {
        return send({ status: 503, error: "The shared assistant is not configured." });
      }
      try {
        const key = request.headers.get("CF-Connecting-IP");
        if (!key || !(await env.CLIENT_LIMIT.limit({ key })).success) return send(limited());
        let body;
        try {
          body = await readJSON(request);
        } catch (error) {
          if (error instanceof RangeError) return send({ status: 413, error: "The request is too large." });
        }
        if (!body) return send({ status: 400, error: "Check the conversation and shorten the attached text." });
        const signal = AbortSignal.timeout(45000);
        return send(await ask(env, keys, body, signal));
      } catch {
        // Upstream errors can contain credentials or prompts. Never return or log them.
        return send({ status: 503, error: "The assistant is temporarily unavailable. Please try again." });
      }
    },
  };
}

export default createWorker();
