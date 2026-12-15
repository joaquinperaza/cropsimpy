/** Google Drive v3. Only an explicit Share click may start OAuth or send workspace data. */
import { googleApiKey, GOOGLE_CLIENT_ID } from "./drive-config.js";
import { MAX_SHARED_ZIP_BYTES } from "./util.js";

const SCOPE = "https://www.googleapis.com/auth/drive.file";
const FILES = "https://www.googleapis.com/drive/v3/files";
const UPLOAD = "https://www.googleapis.com/upload/drive/v3/files";
const OWNED = "cropsimpy-ide-owned-drive-file";
// IndexedDB is shared between tabs. Replacing a workspace in one tab invalidates
// old ownership on the next reload in another tab. The file ID stays session-only.
const WORKSPACE = "cropsimpy-ide-workspace-generation";
const validId = (value) => typeof value === "string" && /^[\w-]{1,256}$/.test(value);
let token;
let owned;
let generation;
try {
  generation = localStorage.getItem(WORKSPACE);
  const saved = JSON.parse(sessionStorage.getItem(OWNED));
  if (validId(saved?.id) && saved.generation === generation) owned = saved;
} catch {
  // When storage is unavailable, ownership lasts only until this page is closed.
}

function remember(file) {
  owned = file;
  try {
    if (file) sessionStorage.setItem(OWNED, JSON.stringify({ ...file, generation }));
    else sessionStorage.removeItem(OWNED);
  } catch {
    // Keep the in-memory value.
  }
}

export function ownedId() {
  return owned?.shared ? owned.id : null;
}

export function detachDrive() {
  remember(null);
  generation = crypto.randomUUID();
  try {
    localStorage.setItem(WORKSPACE, generation);
  } catch {
    // The current tab has already forgotten its previous file.
  }
}

// This function must run synchronously up to requestAccessToken, before any await.
function authorize() {
  if (token && Date.now() < token.until) return Promise.resolve(token.value);
  const oauth = globalThis.google?.accounts?.oauth2;
  if (!oauth?.initTokenClient) {
    throw new Error("Google sign-in is unavailable. Check your connection or content blocker and try Share again. You can still download a ZIP from File.");
  }
  return new Promise((resolve, reject) => {
    const client = oauth.initTokenClient({
      client_id: GOOGLE_CLIENT_ID,
      scope: SCOPE,
      include_granted_scopes: false,
      callback(response) {
        if (!response.access_token || response.error ||
            (response.scope && !response.scope.split(/\s+/).includes(SCOPE))) {
          reject(new Error("Drive access was not granted. Choose Share to sign in and allow access to files created by the IDE."));
          return;
        }
        token = {
          value: response.access_token,
          until: Date.now() + Math.max(0, Number(response.expires_in) - 60) * 1000,
        };
        resolve(token.value);
      },
      error_callback(error) {
        reject(new Error(error.type === "popup_closed"
          ? "Google sign-in was canceled. Your workspace is still local."
          : "Google sign-in could not open. Allow pop-ups for this site and try again."));
      },
    });
    client.requestAccessToken({ prompt: "select_account" });
  });
}

async function send(url, bearer, method, body, headers = {}) {
  const response = await fetch(url, {
    method, body, credentials: "omit", redirect: "error",
    headers: { ...headers, Authorization: "Bearer " + bearer },
  });
  if (response.status === 401) {
    token = null;
    throw new Error("Your Drive session expired. Click Share to sign in again.");
  }
  return response;
}

async function upload(blob, bearer, id) {
  const path = id ? UPLOAD + "/" + id : UPLOAD;
  const method = id ? "PATCH" : "POST";
  const metadata = JSON.stringify(id ? {} : { name: "cropsimpy-workspace.zip", mimeType: "application/zip" });
  if (blob.size <= 5 * 1024 * 1024) {
    const boundary = "cropsimpy_" + crypto.randomUUID();
    const body = new Blob([
      "--" + boundary + "\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n",
      metadata, "\r\n--" + boundary + "\r\nContent-Type: application/zip\r\n\r\n",
      blob, "\r\n--" + boundary + "--\r\n",
    ], { type: "multipart/related; boundary=" + boundary });
    return send(path + "?uploadType=multipart", bearer, method, body);
  }
  // Drive recommends resumable uploads above 5 MiB. Send the ZIP in one PUT.
  const session = await send(path + "?uploadType=resumable", bearer, method, metadata, {
    "Content-Type": "application/json; charset=UTF-8",
    "X-Upload-Content-Type": "application/zip",
    "X-Upload-Content-Length": String(blob.size),
  });
  if (!session.ok) return session;
  const location = session.headers.get("Location");
  if (!location?.startsWith(UPLOAD + "?") && !location?.startsWith(UPLOAD + "/")) {
    throw new Error("Drive did not return a valid upload location. Try Share again.");
  }
  return send(location, bearer, "PUT", blob, { "Content-Type": "application/zip" });
}

export async function shareWorkspace(makeArchive) {
  const bearer = await authorize();
  const blob = await makeArchive();
  let response = await upload(blob, bearer, owned?.id);
  if (owned && response.status === 404) {
    remember(null);
    response = await upload(blob, bearer);
  }
  if (!response.ok) {
    throw new Error("Drive could not save the workspace (HTTP " + response.status + "). Check Drive access and available space.");
  }
  if (!owned) {
    const { id } = await response.json();
    if (!validId(id)) throw new Error("Drive did not return a valid file ID.");
    // If granting access is interrupted, retry it on this same file on the next click.
    remember({ id, shared: false });
  }
  if (!owned.shared) {
    const permission = await send(FILES + "/" + owned.id + "/permissions", bearer, "POST",
      JSON.stringify({ role: "reader", type: "anyone", allowFileDiscovery: false }),
      { "Content-Type": "application/json" });
    if (permission.status === 403) {
      token = null;
      remember(null);
      throw new Error("The ZIP was saved to your Google Drive, but Drive blocked public links. Your organization may restrict sharing. Try Share with a personal @gmail.com account.");
    }
    if (!permission.ok) {
      throw new Error("The ZIP was saved to Google Drive, but sharing failed (HTTP " + permission.status + "). Click Share to retry.");
    }
    remember({ id: owned.id, shared: true });
  }
  return owned.id;
}

export async function readSharedWorkspace(id, signal) {
  if (!validId(id)) throw new Error("This Google Drive link has an invalid file ID.");
  const url = new URL(FILES + "/" + id);
  url.searchParams.set("alt", "media");
  url.searchParams.set("key", await googleApiKey(signal));
  const response = await fetch(url, { credentials: "omit", cache: "no-store", signal });
  if (!response.ok) {
    throw new Error(response.status === 404 || response.status === 403
      ? "This workspace is missing or cannot be read publicly. Ask its owner to check link access in Google Drive."
      : "Google Drive could not open the shared workspace (HTTP " + response.status + ").");
  }
  const tooLarge = () => new Error("This shared ZIP exceeds the " + (MAX_SHARED_ZIP_BYTES / 1048576) + " MiB limit.");
  if (Number(response.headers.get("Content-Length")) > MAX_SHARED_ZIP_BYTES) {
    await response.body?.cancel();
    throw tooLarge();
  }
  if (!response.body) throw new Error("Google Drive returned an empty file.");
  const reader = response.body.getReader();
  const chunks = [];
  let size = 0;
  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    size += value.byteLength;
    if (size > MAX_SHARED_ZIP_BYTES) {
      await reader.cancel();
      throw tooLarge();
    }
    chunks.push(value);
  }
  return new Uint8Array(await new Blob(chunks).arrayBuffer());
}
