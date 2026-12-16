# Cropy, the shared cropsimpy assistant

GitHub Pages and the desktop installers receive only a public HTTPS endpoint.
Cropy runs on a Cloudflare Worker named `cropsimpy-assistant`. The shared [Gemini API keys](https://ai.google.dev/gemini-api/docs/api-key) stay in GitHub
Actions and the deployed Cloudflare Worker. The client and Worker share the request
format in [gemini.js](../website/ide/gemini.js).

## Enable the service

1. In Cloudflare, register a Workers subdomain and create an API token with **Workers Scripts
   Edit** scoped to that account. For a fork, change the IDE origins in `worker.js` and
   choose a unique Worker name in `wrangler.jsonc` and in the workflow URL check.
2. In the repository under **Settings → Secrets and variables → Actions**, add the repository
   secrets `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN` and `GEMINI_APIKEYS`. Put one
   Gemini key per line in the last secret. Restrict each key to the Gemini API in Google.
   Use only authorized projects with independent capacity. Keep billing off for free-tier use.
3. Under **Actions**, run **Cropy assistant** on `main`. The workflow tests the Worker
   and [uploads the keys as secrets](https://developers.cloudflare.com/workers/configuration/secrets/)
   in the deployment. It skips deployment if any secret is missing. Pull requests run checks only.
4. Copy `https://cropsimpy-assistant.<subdomain>.workers.dev/chat` with the actual subdomain
   from the run summary into the **repository variable**
   `GEMINI_PROXY_URL`. Rebuild **Deploy docs and Web IDE** and **Build native IDE** on `main`.
   Select the publish option in the desktop workflow to update the preview downloads.

Changes to the Worker or shared Gemini client on `main` repeat the deploy. After changing
a secret, run **Cropy assistant** again. Removing a GitHub secret leaves an existing
Worker active. To disable the service, disable the Worker and revoke its Gemini keys.

## Limits and privacy

- The Worker accepts `POST /chat` from the web and desktop IDE origins. Origin checks
  protect browsers. Anyone can forge an origin outside a browser. This is a public service.
  [Cloudflare rate limits](https://developers.cloudflare.com/workers/runtime-apis/bindings/rate-limit/)
  are approximate per location. Defaults are six questions per client IP and fifteen
  upstream calls per location per minute. Use provider quotas as an additional safeguard.
- Each question includes up to eleven messages and, optionally, a source excerpt and two
  read-only references. The limits are 24,000 characters each for conversation and
  combined attachments and 192 KiB overall. No prompts, responses or keys are logged
  by this Worker. Gemini receives submitted text and may use free-tier content for
  product improvement or human review. Avoid sensitive, confidential and personal data.
- The [free Gemini model](https://ai.google.dev/gemini-api/docs/pricing#gemini-3.5-flash-lite)
  is for adult professional users in [eligible regions](https://ai.google.dev/gemini-api/docs/available-regions).
  The Worker checks Cloudflare country metadata and excludes the EEA, Switzerland and the
  UK, where [Google requires a paid service](https://ai.google.dev/gemini-api/docs/terms).
  Recheck the allowlist when Google's supported regions or terms change.
- [Gemini quotas](https://ai.google.dev/gemini-api/docs/rate-limits) apply per project.
  Multiple keys for one project share capacity. A transient HTTP 429 pauses that key
  in the current Worker instance for the indicated retry interval or 60 seconds.
  Each request tries at most three distinct keys. Daily quota errors, disabled capacity
  and other failures end the request immediately.

## Verify locally

In this directory, use Node.js 24 and run `npm ci --ignore-scripts`, `npm test` and
`npm run check`. Tests use simulated responses, including a local Cloudflare runtime.
The check bundles the Worker without uploading anything.
