// The published app (docs/index.html): every build it holds, made from the official image as the page makes it.
//   node tests/app_patch_test.mjs
import {readFileSync} from "fs";
import {createHash, webcrypto} from "crypto";

const root = new URL("../", import.meta.url);
const page = readFileSync(new URL("docs/index.html", root), "utf8");
const stock = new Uint8Array(readFileSync(new URL("remix/stock/circuitrhythm-firmware-5706-STOCK.bin", root)));
const part = (a, b) => { const i = page.indexOf(a), j = page.indexOf(b, i); if (i < 0 || j < 0) throw Error(a); return page.slice(i, j); };
const code = part("const PATCHES", "const KIND") + part("const NOV", "const $") + "const t = (es, en) => en;" + part("const hex", "let midi")
  + part("// ---------- CRC-32", "// ---------- the official file");
const {PATCHES, BUILDS, applyPatch, encodeSyx, decodeSyx, concat} = new Function("crypto",
  code + "return {PATCHES, BUILDS, applyPatch, encodeSyx, decodeSyx, concat};")(webcrypto);

let fails = 0;
const check = (name, ok) => { console.log((ok ? "PASS " : "FAIL ") + name); if (!ok) fails++; };
const sha = u => createHash("sha256").update(u).digest("hex");
const keys = new Set(); for (let i = 0; i + 8 <= stock.length; i++) keys.add(Buffer.from(stock.subarray(i, i + 8)).toString("latin1"));
const clean = ops => ops.every(o => { if (o[0] === 0) return true; if (o[0] === 2) return clean(o[1]);
  const s = Buffer.from(o[1], "base64").toString("latin1"); for (let i = 0; i + 8 <= s.length; i++) if (keys.has(s.slice(i, i + 8))) return false; return true; });

check("the page lists at least one build", BUILDS.length > 0);
for (const {v} of BUILDS) {
  const P = PATCHES[v], t0 = performance.now(), img = applyPatch(stock, P.ops), ms = performance.now() - t0;
  console.log(`${v}: patched in ${Math.round(ms)} ms`);
  check(`${v}: the image matches the manifest`, sha(img) === P.image_sha256
    && P.image_sha256 === JSON.parse(readFileSync(new URL(`firmware/${v.toLowerCase()}/manifest.json`, root))).image_sha256);
  const syx = concat(encodeSyx(img));
  check(`${v}: the .syx matches the manifest`, sha(syx) === P.syx_sha256);
  check(`${v}: the .syx decodes to the image`, sha(decodeSyx(syx.buffer).img) === P.image_sha256);
  check(`${v}: no run of 8 official bytes in the page`, clean(P.ops));
}
console.log(fails ? `${fails} FAIL` : "ALL PASS");
process.exit(fails ? 1 : 0);
