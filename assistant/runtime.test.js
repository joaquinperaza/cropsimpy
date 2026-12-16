// Exercise the Cloudflare fetch implementation as well as the JS-only unit tests.
// All outbound requests are intercepted locally. No Cloudflare account or API key is needed.
import assert from "node:assert/strict";
import fs from "node:fs";
import test from "node:test";
import { convertV4MiniflareOptions, Miniflare } from "miniflare";

test("the packaged Worker can reach the mocked provider, fail over and throttle requests", async t => {
  const config = JSON.parse(fs.readFileSync("wrangler.jsonc"));
  const hits = [];
  const worker = new Miniflare(convertV4MiniflareOptions({
    cf: { country: "UY" },
    workers: [{
      name: config.name, compatibilityDate: config.compatibility_date,
      modulesRoot: "..",
      modules: [config.main, "../website/ide/gemini.js"].map(path => ({ type: "ESModule", path })),
      ratelimits: Object.fromEntries(config.ratelimits.map(({ name, ...limit }) => [name, limit])),
      bindings: { GEMINI_APIKEYS: "test-a\ntest-b" },
      outboundService: async request => {
        hits.push(request.headers.get("x-goog-api-key"));
        if (hits.length === 1) return Response.json({}, { status: 429 });
        const parts = [{ text: '{"text":"Hello"}' }];
        return Response.json({ candidates: [{ content: { parts } }] });
      },
    }],
  }));
  t.after(() => worker.dispose());
  const ask = () => worker.dispatchFetch("https://test.example/chat", {
    method: "POST",
    headers: { Origin: "app://cropsimpy", "CF-Connecting-IP": "192.0.2.3", "Content-Type": "application/json" },
    body: JSON.stringify({ messages: [{ role: "user", text: "What is SLPF?" }] }),
  });
  const response = await ask();
  assert.equal(response.status, 200);
  assert.deepEqual(await response.json(), { text: "Hello" });
  assert.deepEqual(hits, ["test-a", "test-b"]);
  const limit = config.ratelimits.find(binding => binding.name === "CLIENT_LIMIT").simple.limit;
  for (let i = 1; i < limit; i++) assert.equal((await ask()).status, 200);
  assert.equal((await ask()).status, 429);
});
