import { element as el } from "./util.js";

export const MAX_IMAGES = 3;
export const MAX_IMAGE_CHARS = 2 * 1024 * 1024; // Base64 per image, separate from text context.

// Re-encode only pixels from an explicit paste. Never fetch HTML clipboard URLs or
// forward filenames, EXIF location data or the original file to the model.
async function prepare(file) {
  if (!/^image\/(png|jpe?g|webp|gif|bmp|avif)$/i.test(file.type)) {
    throw new Error("Paste a screenshot, PNG, JPEG or WebP image.");
  }
  if (file.size > 20 * 1024 * 1024) throw new Error("Paste an image smaller than 20 MB.");
  const bitmap = await createImageBitmap(file).catch(() => null);
  if (!bitmap) throw new Error("Couldn’t read this image. Try a screenshot.");
  const canvas = document.createElement("canvas");
  function draw(limit) {
    const scale = Math.min(1, limit / Math.max(bitmap.width, bitmap.height));
    canvas.width = Math.max(1, Math.round(bitmap.width * scale));
    canvas.height = Math.max(1, Math.round(bitmap.height * scale));
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = "white";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.imageSmoothingQuality = "high";
    ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  }
  try {
    draw(1920);
    // Keep small screenshots lossless. Compress photographs and very busy plots.
    let url = file.type === "image/png" ? canvas.toDataURL("image/png") : "";
    if (!url || url.length > MAX_IMAGE_CHARS) url = canvas.toDataURL("image/jpeg", 0.9);
    if (url.length > MAX_IMAGE_CHARS) {
      draw(1280);
      url = canvas.toDataURL("image/jpeg", 0.8);
    }
    if (!url.startsWith("data:image/") || url.length > MAX_IMAGE_CHARS) {
      throw new Error("This image is too large. Paste a smaller section.");
    }
    draw(180);
    return {
      thumbnail: canvas.toDataURL("image/jpeg", 0.85),
      image: { mimeType: url.slice(5, url.indexOf(";")), data: url.slice(url.indexOf(",") + 1) },
    };
  } finally {
    bitmap.close();
  }
}

export function imageDraft(input) {
  const row = el("div", { class: "chat-images", "aria-live": "polite" });
  const note = el("small", { class: "chat-image-note", role: "status" });
  let items = [];
  function show(next) {
    items = next;
    note.textContent = "";
    row.replaceChildren(...items.map(item => item.node));
  }

  input.addEventListener("paste", event => {
    const data = event.clipboardData;
    if (!data) return;
    const files = data.files.length ? [...data.files] : [...data.items].map(item => item.getAsFile());
    const images = files.filter(file => file?.type.startsWith("image/"));
    if (!images.length) return; // Let the textarea handle ordinary pasted text.
    event.preventDefault();
    const room = MAX_IMAGES - items.length;
    for (const file of images.slice(0, room)) {
      const label = el("span", { text: "Preparing…" });
      const remove = el("button", { type: "button", text: "×", title: "Remove image", "aria-label": "Remove image",
        onclick() { show(items.filter(entry => entry !== item)); input.focus(); } });
      const item = { node: el("div", { class: "chat-image" }, label, remove) };
      item.ready = prepare(file).then(result => {
        label.replaceWith(el("img", { src: result.thumbnail, alt: "Pasted image" }));
        return result;
      }).catch(error => {
        label.textContent = error.message;
        item.node.classList.add("chat-image-error");
        return null;
      });
      show([...items, item]);
    }
    if (images.length > room) note.textContent = "You can send up to " + MAX_IMAGES + " images at a time.";
  });

  return { row, note, get items() { return items; }, show };
}
