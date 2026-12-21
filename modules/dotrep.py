"""Dotted Beat Repeat (MIT): a third value, dotted, on the Beat Repeat settings' triplet knob (dotrep.c).
A pad's rate byte keeps 0-8 as the stock's; 9-11 are new: 1/32D, 1/16D, 1/8D, all in the DSP's shared sync table.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / d) for d in ("modules", "builds", "tests", "remix/tools")]
from stepmut import compile_c  # noqa: E402

KIND_MAX = 0x0804A256                       # movs r3, #1: the triplet knob's highest value
TO_KNOBS = 0x08069518                       # rate -> (length knob, triplet knob), 2 B a rate; 9 rates, then zeros
TO_RATE = 0x0804A026                        # (length, triplet) -> rate: two stock tables picked by triplet != 0
DSP_RATE = 0x08030E74                       # rate -> the DSP's sync table index; 12 B copied, the last 3 unused
DOTTED = {9: (2, 2, 5), 10: (1, 2, 8), 11: (0, 2, 11)}   # rate: length knob, triplet knob, sync index (9, 18, 36 ticks)


def install(img, report, base_addr):
    import rhbuild
    from thumb import bl

    def data(addr, old, new):
        o = addr - rhbuild.BASE
        assert bytes(img[o:o + len(old)]) == old, (hex(addr), bytes(img[o:o + len(old)]).hex())
        img[o:o + len(new)] = new

    base_addr = (base_addr + 3) & ~3
    code, labels = compile_c(base_addr, {}, src=ROOT / "modules" / "dotrep.c", name="dotrep", prefix="c_dr_", need=("c_dr_rate",), code_at={})
    assert base_addr >= rhbuild.BASE + len(img)
    img += b"\xff" * (base_addr - rhbuild.BASE - len(img)) + code
    img += b"\xff" * (-len(img) % 4)
    rhbuild.patch(img, KIND_MAX, "movs r3, #1", b"\x02\x23")
    for r, (ln, kind, sync) in DOTTED.items():
        data(TO_KNOBS + 2 * r, b"\x00\x00", bytes([ln, kind]))
        data(DSP_RATE + r, b"\x00", bytes([sync]))
    call = bl(TO_RATE + 2, labels["c_dr_rate"])
    rhbuild.patch(img, TO_RATE, "cmp r0, #0|mov r2, r5|ittee ne|ldrne r0, [pc, #0x324]|ldrbne r3, [r0, r7]|ldreq r1, [pc, #0x324]|ldrbeq r3, [r1, r7]",
                  b"\x39\x46" + call + b"\x03\x46\x2a\x46\x00\xbf\x00\xbf")
    report["dotrep"] = dict(base=hex(base_addr), code=len(code), labels={k: hex(v) for k, v in labels.items()})
    return base_addr + len(code)
