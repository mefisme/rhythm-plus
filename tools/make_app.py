"""The Rhythm Plus app (the installer, the SD card tools, backup and tidy), with the installer's builds. Two copies of one page:
tools/rhythm_plus_app.html for this computer, docs/index.html for GitHub Pages.

    python tools/make_app.py         (needs the builds' .bin files and the stock image)
    node tests/app_patch_test.mjs    (checks the page's builds)
"""
import base64
import hashlib
import html
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE / d) for d in ("modules", "builds", "tests", "remix/tools")]
import dsppack  # noqa: E402
import dsprc  # noqa: E402
import dzjs  # noqa: E402
import make_rm_uploader as m  # noqa: E402
import rh_fw  # noqa: E402

APP = HERE / "tools" / "app"
OUT = HERE / "tools" / "rhythm_plus_app.html"
SITE = HERE / "docs" / "index.html"
# (name, kind, folder, Spanish, English); the first one is picked when the page opens.
# Keep descriptions short: included features and key fixes; controls belong in the manual.
# Keep the stable entry. When an in-development build passes hardware testing,
# replace the previous in-development entry with the new baseline.
BUILDS = (
    ("A342", "stable", HERE / "firmware" / "a342",
     "Páginas Filter, Pitch y Extras en el editor de parámetros de pista. MIDI Merge. Cuantizar el patrón. Scrub con cues: saltos a tiempo y bucles que siguen solos. Los ajustes del pack interno se guardan en la tarjeta SD.",
     "Filter, Pitch and Extras pages in the Track Parameter Editor. MIDI Merge. Pattern quantize. Cue scrub: timed jumps and loops that keep going. Internal pack settings kept on the SD card."),
    ("A355", "test", HERE / "firmware" / "a355",
     "A342 con deshacer y rehacer para el patrón, también los cambios a mano, duplicar una pista completa y un looper: pistas con 8 loops que se graban desde las entradas, con overdub. Cargar un proyecto o un pack para antes el looper.",
     "A342 with undo and redo for the pattern, changes by hand too, duplicate for a whole track, and a looper: tracks with 8 loops recorded from the inputs, with overdub. A project or pack load stops the looper first."),
)

INSTALLER = APP / "installer.js"


def make_patch(stock, img):
    """The ops from the official image to img. The packed DSP programs hold Novation's code, so each one travels as a patch
    of its unpacked words, and the page packs it."""
    if img[dsppack.BLK1 - dsppack.BASE:][:4] != dsppack.MAGIC_RC:
        assert not dsppack.is_packed(img), "only range-coded DSP programs can be packed in the page"
        ops = m.make_patch(stock, img)
        m.check_add(stock, ops)
        return ops
    _, _, _, at0, _, at1, _ = struct.unpack_from("<4s6I", img, dsppack.BLK1 - dsppack.BASE)
    ops, pos = [], 0
    for at, raw in zip((at0 - dsppack.BASE, at1 - dsppack.BASE), dsppack.raw_streams(img)):
        ops += m.make_patch(stock, img[pos:at]) + [[2, m.make_patch(stock, raw)]]
        pos = at + len(dsprc.pack(raw))
    ops += m.make_patch(stock, img[pos:])
    m.check_add(stock, ops)
    for o in ops:
        if o[0] == 2:
            m.check_add(stock, o[1])
    return ops


def apply(stock, ops):
    """as applyPatch in installer.js"""
    return b"".join(stock[o[1]:o[1] + o[2]] if o[0] == 0 else base64.b64decode(o[1]) if o[0] == 1 else dsprc.pack(apply(stock, o[1]))
                    for o in ops)


def packer_js():
    """Circuit Remix's range coder in JavaScript: the same bytes as dsprc.pack"""
    a = dzjs.JS.index("const DZRC = ")
    end = "\n})();\n"
    return dzjs.JS[a:dzjs.JS.index(end, a) + len(end)].rstrip()


def fill(template):
    """the page with the installer script and the builds: patches from the official image, each checked"""
    stock = m.STOCK_BIN.read_bytes()
    assert hashlib.sha256(stock).hexdigest() == rh_fw.STOCK_5706["image_sha256"]
    patches, builds = {}, []
    for v, kind, d, es, en in BUILDS:
        man = json.loads((d / "manifest.json").read_text())
        img = next(d.glob("*.bin")).read_bytes()
        assert hashlib.sha256(img).hexdigest() == man["image_sha256"], v
        ops = make_patch(stock, img)
        assert apply(stock, ops) == img, v
        assert hashlib.sha256(rh_fw.encode(img)).hexdigest() == man["syx_sha256"], v
        patches[v] = dict(image_sha256=man["image_sha256"], syx_sha256=man["syx_sha256"], ops=ops)
        builds.append(dict(v=v, kind=kind, es=es, en=en))
        print(v, len(ops), "ops")
    page = template.replace("__INSTALLER__", INSTALLER.read_text(encoding="utf-8"))
    for key, value in (("__DZRC__", packer_js()), ("__PATCHES__", json.dumps(patches, separators=(",", ":"))), ("__BUILDS__", json.dumps(builds, ensure_ascii=False)),
                       ("__STOCK_SYX__", rh_fw.STOCK_5706["syx_sha256"]), ("__STOCK_IMG__", rh_fw.STOCK_5706["image_sha256"])):
        assert page.count(key) == 1, key
        page = page.replace(key, value)
    return page


def main():
    page = (APP / "template.html").read_text(encoding="utf-8")
    for key, value in (("__CORE__", (APP / "core.js").read_text(encoding="utf-8")),
                       ("__LICENSE__", html.escape((HERE / "remix" / "LICENSE").read_text(encoding="utf-8").strip()))):
        assert page.count(key) == 1, key
        page = page.replace(key, value)
    page = fill(page)
    assert "__" + "INSTALLER__" not in page and "</script" not in (APP / "core.js").read_text(encoding="utf-8")
    SITE.parent.mkdir(exist_ok=True)
    for out in (OUT, SITE):
        out.write_text(page, encoding="utf-8", newline="")
        print(out, len(page), "bytes")


if __name__ == "__main__":
    main()
