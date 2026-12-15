// Public browser identifiers. Restrict the key to the IDE referrer and the Google Drive API.
// A web OAuth client secret must never be included in the static site.
export const GOOGLE_CLIENT_ID = "869139882074-vvivpfngsqu1eq7vu5nqh86djpfpjuiu.apps.googleusercontent.com";

// Pages supplies this public browser key at build time. Sharing requires no backend.
// Load it only when opening an anonymous link, so the IDE also runs without Drive configured.
export async function googleApiKey(signal) {
  const response = await fetch(new URL("./drive-key.json", import.meta.url), { signal, cache: "no-cache" });
  if (response.ok) {
    const { GOOGLE_API_KEY } = await response.json();
    if (GOOGLE_API_KEY) return GOOGLE_API_KEY;
  }
  throw new Error("Google Drive links are not configured for this site.");
}
