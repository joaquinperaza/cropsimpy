// Keep Cropy credentials outside the workspace (including ZIP and Drive exports).
// A browser origin can use its own non-extractable key. This protects data at rest,
// not against code running on this origin. Native builds use the OS secret store.
const ID = "gemini";

async function transact(mode, action) {
  const db = await new Promise((resolve, reject) => {
    const opening = indexedDB.open("cropsimpy-credentials", 1);
    opening.onupgradeneeded = () => opening.result.createObjectStore("keys");
    opening.onsuccess = () => resolve(opening.result);
    opening.onerror = () => reject(opening.error);
  });
  try {
    return await new Promise((resolve, reject) => {
      const tx = db.transaction("keys", mode);
      const request = action(tx.objectStore("keys"));
      tx.oncomplete = () => resolve(request.result);
      tx.onabort = () => reject(tx.error);
    });
  } finally {
    db.close();
  }
}

export const vault = window.cropsimpyDesktop?.credentials ?? {
  async load() {
    const entry = await transact("readonly", store => store.get(ID));
    if (!entry) return "";
    const bytes = await crypto.subtle.decrypt({ name: "AES-GCM", iv: entry.iv }, entry.key, entry.data);
    return new TextDecoder().decode(bytes);
  },
  async save(value) {
    const key = await crypto.subtle.generateKey({ name: "AES-GCM", length: 256 }, false, ["encrypt", "decrypt"]);
    const iv = crypto.getRandomValues(new Uint8Array(12));
    const data = await crypto.subtle.encrypt({ name: "AES-GCM", iv }, key, new TextEncoder().encode(value));
    await transact("readwrite", store => store.put({ key, iv, data }, ID));
  },
  async forget() {
    await transact("readwrite", store => store.delete(ID));
  },
};
