// Run with node --test website/test_workspace_zip.mjs
import assert from "node:assert/strict";
import test from "node:test";
import { MAX_SHARED_FILES, MAX_SHARED_ZIP_BYTES, unzipFiles, validateSharedWorkspace, zipFiles } from "./ide/util.js";

const text = new TextEncoder().encode("print(42)\n");
const encode = async (files) => new Uint8Array(await zipFiles(files).arrayBuffer());
const read = (bytes) => unzipFiles(bytes, { shared: true });

test("the download and share readers both preserve a workspace's text and binary files", async () => {
  const files = { "main.py": text, "data/año.WTH": new Uint8Array([0, 127, 150, 255]) };
  validateSharedWorkspace(files);
  const zip = await encode(files);
  assert.deepEqual({ ...await unzipFiles(zip) }, files);
  assert.deepEqual({ ...await read(zip) }, files);
});

test("local imports reject corrupt or ambiguous snapshots before replacing the workspace", async () => {
  for (const paths of [["main.py", "./main.py"], ["data", "data/soil"], ["data/soil", "data"], ["../file"]]) {
    const files = Object.fromEntries(paths.map((path) => [path, text]));
    await assert.rejects(unzipFiles(await encode(files)));
  }
  const zip = await encode({ "main.py": text });
  zip[37] ^= 1;
  await assert.rejects(unzipFiles(zip), /checksum/);
  assert.deepEqual({ ...await unzipFiles(await encode({ "./src/run.py": text })) }, { "src/run.py": text });
});

test("a shared ZIP cannot create ambiguous, unsafe or conflicting workspace paths", async () => {
  for (const paths of [
    ["../file"], ["a\\..\\file"], ["/root"], ["C:/file"], ["__proto__"], ["constructor/name"],
    ["main.py", "./main.py"], ["a", "a/file"], ["a/file", "a"], ["a/", "a"], ["a".repeat(1025)],
  ]) {
    const files = Object.fromEntries(paths.map((path) => [path, text]));
    assert.throws(() => validateSharedWorkspace(files));
    await assert.rejects(read(await encode(files)), paths.join(", "));
  }
});

test("a damaged or too large archive fails before import", async () => {
  const zip = await encode({ "main.py": text });
  await assert.rejects(read(zip.slice(0, -1)), /ZIP/);
  zip[37] ^= 1; // Corrupt the first byte after the local header and filename.
  await assert.rejects(read(zip), /checksum/);
  const view = new DataView(zip.buffer);
  const central = view.getUint32(zip.length - 6, true);
  view.setUint32(central + 42, zip.length, true);
  await assert.rejects(read(zip), /header/);
  view.setUint16(zip.length - 12, MAX_SHARED_FILES + 1, true);
  await assert.rejects(read(zip), /entries/);
  assert.throws(() => validateSharedWorkspace({ "file.csv": { length: MAX_SHARED_ZIP_BYTES } }), /50 MiB/);
});

test("a deflated entry must respect both declared and actual expansion limits", async () => {
  // Python zipfile.ZIP_DEFLATED, main.py containing "print(42)\n".
  const zip = Buffer.from(
    "UEsDBBQAAAAIAK58j116iYxCDAAAAAoAAAAHAAAAbWFpbi5weSsoyswr0TAx0uQCAFBLAQIUAxQAAAAIAK58j116iYxC" +
    "DAAAAAoAAAAHAAAAAAAAAAAAAACAAQAAAABtYWluLnB5UEsFBgAAAAABAAEANQAAADEAAAAAAA==", "base64",
  );
  assert.deepEqual((await read(zip))["main.py"], text);
  const central = zip.readUInt32LE(zip.length - 6);
  zip.writeUInt32LE(1, central + 24);
  await assert.rejects(read(zip), /stated size/);
  zip.writeUInt32LE(101 * 1024 ** 2, central + 24);
  await assert.rejects(read(zip), /100 MiB/);
});
