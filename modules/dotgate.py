"""Dotted Gater (MIT): a third value, dotted, on the Gater settings' triplet knob (dotgate.c).
A pad's rate byte keeps 0-11 as the stock's; 12-17 are new: 1 bar, 1/2, 1/4, 1/8, 1/16 and 1/32, dotted.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / d) for d in ("modules", "builds", "tests", "remix/tools")]
from stepmut import compile_c  # noqa: E402

STATE = 0x39A8                              # ITCM, after the scales' state: the Gater clock's beat count
KIND_MAX = 0x0804A1E2                       # movs r3, #1: the triplet knob's highest value
TO_KNOBS_LIT = 0x0804A364                   # the loader's pointer to rate -> (length knob, triplet knob); 24 B, code after it
TO_KNOBS = 0x0806920C
TO_RATE = 0x0804A092                        # (length, triplet) -> rate: two stock tables picked by triplet != 0
SEND = 0x08030A32                           # rate -> the DSP word (Y:$116) from 2 B a rate
CLOCK = 0x080408E0                          # b.w to the stock's beat clock send
CLOCK_STOCK = 0x08030B60
WR16 = 0x08031200


def install(img, report, base_addr):
    import rhbuild
    from thumb import b_w, bl
    assert "scales" in report and STATE >= int(report["scales"]["state"], 16) + 8 and STATE + 4 <= 0x3ADF

    base_addr = (base_addr + 3) & ~3
    code, labels = compile_c(base_addr, dict(STATE=STATE), src=ROOT / "modules" / "dotgate.c", name="dotgate", prefix="c_dg_",
                             need=("c_dg_word", "c_dg_rate", "c_dg_clock"), code_at=dict(WR16=WR16))
    o = TO_KNOBS - rhbuild.BASE
    table = bytes(img[o:o + 24]) + bytes(b for ln in range(6) for b in (ln, 2))
    assert base_addr >= rhbuild.BASE + len(img)
    img += b"\xff" * (base_addr - rhbuild.BASE - len(img)) + code
    img += b"\xff" * (-len(img) % 4)
    table_at = rhbuild.BASE + len(img)
    img += table
    img += b"\xff" * (-len(img) % 4)
    rhbuild.patch(img, KIND_MAX, "movs r3, #1", b"\x02\x23")
    rhbuild.patch_word(img, TO_KNOBS_LIT, TO_KNOBS, table_at)
    call = bl(TO_RATE + 2, labels["c_dg_rate"])
    rhbuild.patch(img, TO_RATE, "cmp r0, #0|mov r2, r5|ittee ne|ldrne r0, [pc, #0x2c0]|ldrbne r3, [r0, r7]|ldreq r1, [pc, #0x2c0]|ldrbeq r3, [r1, r7]",
                  b"\x39\x46" + call + b"\x03\x46\x2a\x46\x00\xbf\x00\xbf")
    movw_r2 = bytes(img[SEND + 4 - rhbuild.BASE:SEND + 8 - rhbuild.BASE])
    rhbuild.patch(img, SEND, "addw r0, pc, #0x450|movw r2, #0x8116|add.w r1, r0, r4, lsl #1|ldrb.w r0, [r0, r4, lsl #1]|ldrb r1, [r1, #1]|orr.w r1, r1, r0, lsl #12",
                  b"\x20\x46" + bl(SEND + 2, labels["c_dg_word"]) + b"\x01\x46" + movw_r2 + b"\x00\xbf" * 5)
    rhbuild.patch(img, CLOCK, f"b.w #{CLOCK_STOCK:#x}", b_w(CLOCK, labels["c_dg_clock"]))
    end = rhbuild.BASE + len(img)
    report["dotgate"] = dict(base=hex(base_addr), code=len(code), table=hex(table_at), state=hex(STATE),
                             labels={k: hex(v) for k, v in labels.items()})
    return end


RATE_MAX = {0x08065B0C + 5: (10, 11, "dotrep"), 0x08065B34 + 5: (11, 17, "dotgate")}   # the FX settings' rate limits: Beat Repeat, Gater


def raise_max(img, report):
    """The stock's setter cuts a pad's rate at these limits; raise them to the dotted rates."""
    import rhbuild
    done = {}
    for at, (old, new, need) in RATE_MAX.items():
        if need not in report:
            continue
        o = at - rhbuild.BASE
        assert img[o] == old, (hex(at), img[o])
        img[o] = new
        done[hex(at)] = new
    report["ratemax"] = done

