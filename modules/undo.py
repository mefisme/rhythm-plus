"""Undo (MIT): Clear + Duplicate on a track view brings the shown pattern back as it was before the last edit that destroyed steps;
Clear + Shift + Duplicate goes forward again (undo.c). The idea and the buttons: CIRCUIT-HACKS RC by Ghillermo (MIT).

A copy is made before: Step Mutate, quantize, Clear or Duplicate held with a pad, a button or (Clear) a knob, a pattern cleared or
pasted on the Patterns View, and a recording. One press of Clear, Duplicate or Record = one step back. With RH_UNDO_HAND also
before changes by hand, a pad pressed or a knob turned; those less than a second apart are one step back.
Copies: the backup SRAM, packed, about 100-500 bytes each; the oldest go when it is full. A project load drops them all.
Install last: its heads go in front of the other button, pad, knob and light hooks.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / d) for d in ("modules", "builds", "tests", "remix/tools")]
import countin as C  # noqa: E402
import tmenu as T  # noqa: E402
from stepmut import compile_c  # noqa: E402

PASTE_CALL, PASTE = 0x080363F2, 0x080479AC
CLEAR_CALL, CLEAR = 0x08036402, 0x08047AD8
LOAD_TAIL = 0x080379AE
BKP, BKP_LEN = 0x40024000, 4096
RCC_AHB1ENR, PWR_CR1 = 0x40023830, 0x40007000
BKP_USES = (0x0802F17C, 0x08045DDC)         # the stock's only words with that address: both in Easy Start
STATE, STATE_LEN, HAND_LEN, DUP_LEN = 0x3900, 20, 28, 36  # ITCM: undo.c's struct state, and with changes by hand, and duplicate track
O_USED, O_LIT, O_EATEN = 0, 12, 16
STUBS = (0x080661DC, 0x080662BC)            # a gap of Easy Start's freed code
LABELS = tuple("c_un_" + n for n in ("snap", "edit", "btn", "clear", "out"))


def stubs(base, lab, prev):
    """Each keeps r0-r3 and goes on to the code it stands in front of, but a Duplicate that undo.c took stops here."""
    from thumb import (Asm, b_cond, b_w, bl, cmp_imm, h, ldr_imm, mov_reg, movs_imm, movt, movw, orrs_reg, pop_list, push_list, raw,
                       str_imm)
    a = Asm(base)
    E = a.emit
    ALL, ldr_lr = [0, 1, 2, 3, 4], h(0xF85D) + h(0xEB04)    # ldr lr, [sp], #4

    def imm(r, v):
        E(movw, r, v & 0xFFFF)
        if v >> 16:
            E(movt, r, v >> 16)

    def back():
        E(pop_list, ALL)
        E(raw, ldr_lr)

    def front(name, fn, to):
        a.label("c_us_" + name)
        E(push_list, ALL, lr=True)
        if name == "paste":
            E(mov_reg, 1, 2)                                # (record, from, pattern)
        E(bl, lab[fn])
        back()
        E(b_w, to)

    front("pad", "c_un_edit", prev["PAD"])
    front("knob", "c_un_edit", prev["KNOB"])
    front("paste", "c_un_clear", PASTE)
    front("clear", "c_un_clear", CLEAR)
    a.label("c_us_btn")
    E(push_list, ALL, lr=True)
    E(bl, lab["c_un_btn"])
    E(cmp_imm, 0, 0)
    back()                                                  # the flags stay
    E(b_cond, "eaten", "ne")
    E(b_w, prev["BTN"])
    a.label("c_us_rel")
    E(cmp_imm, 1, 24)                                       # Duplicate
    E(b_cond, "rel", "ne")
    imm(3, STATE)
    E(ldr_imm, 2, 3, O_EATEN)
    E(cmp_imm, 2, 0)
    E(b_cond, "rel", "eq")
    E(movs_imm, 2, 0)
    E(str_imm, 2, 3, O_EATEN)
    a.label("eaten")
    E(movs_imm, 0, 0)
    E(raw, h(0x4770))
    a.label("rel")
    E(b_w, prev["REL"])
    a.label("c_us_out")                                     # (ctrl, out words, frame): after the output stage
    E(push_list, [0, 1, 4], lr=True)
    E(bl, prev["OUT"])
    E(mov_reg, 4, 0)
    E(raw, h(0x9801))                                       # ldr r0, [sp, #4]
    E(bl, lab["c_un_out"])
    E(mov_reg, 0, 4)
    E(raw, h(0xBC06) + h(0xBD10))                           # pop {r1, r2}; pop {r4, pc}
    a.label("c_us_load")                                    # the backup SRAM's clock and write access, then no copies
    E(push_list, ALL, lr=True)
    for reg, bit in ((RCC_AHB1ENR, 18), (PWR_CR1, 8)):
        imm(0, reg)
        E(ldr_imm, 1, 0, 0)
        imm(2, 1 << bit) if bit < 16 else E(raw, h(0xF44F) + h(0x2280))    # mov.w r2, #0x40000
        E(orrs_reg, 1, 2)
        E(str_imm, 1, 0, 0)
        E(ldr_imm, 1, 0, 0)
    imm(0, STATE)
    E(movs_imm, 1, 0)
    E(str_imm, 1, 0, O_LIT)
    E(str_imm, 1, 0, O_EATEN)
    imm(1, BKP)
    E(str_imm, 1, 0, O_USED)
    back()
    E(b_w, prev["LOAD"])
    return a.assemble()


def place(img, start, end, code):
    import rhbuild
    o = start - rhbuild.BASE
    assert start + len(code) <= end, f"undo: {len(code)} B do not fit {end - start}"
    assert all(b == 0xFF for b in img[o:o + len(code)])
    img[o:o + len(code)] = code


def install(img, report, start, end):
    import noeasystart
    import rhbuild
    from thumb import b_w, bl
    assert STUBS in noeasystart.HOLES and all(any(lo <= a < hi for lo, hi in noeasystart.HOLES) for a in BKP_USES)
    lab = lambda k, n: int(report[k]["labels"][n], 16)  # noqa: E731
    heads = dict(BTN=C.BTN_ENTRY, REL=C.BTN_RELEASE, PAD=T.PP_ENTRY, KNOB=T.KN_ENTRY, LOAD=LOAD_TAIL)
    calls = dict(OUT=T.OUT_CALL, PASTE=PASTE_CALL, CLEAR=CLEAR_CALL)
    prev = {k: rhbuild.bw_target(img, a) for k, a in heads.items()}
    prev["OUT"] = rhbuild.bl_target(img, T.OUT_CALL)
    start = (start + 3) & ~3
    defs = dict(STATE=STATE, C_RRT=lab("rhrec", "c_rrt"), C_CIOK=lab("countin", "c_ciok"), C_STEPFX=lab("gfxmix", "c_gx_stepfx"))
    hand = os.environ.get("RH_UNDO_HAND") == "1"
    low, low_end = None, noeasystart.HOLES[1][1]
    if hand:                                                # part of the code in Easy Start's gap, after the held lights
        low = (noeasystart.HOLES[1][0] + report["noeasystart"]["used"]["heldlights#0"] + 3) & ~3
        defs.update(HAND=1, SM_SLOT=int(report["stepmut"]["slot"], 16))
    dup = "trackdup" in report
    if dup:
        assert hand
        defs.update(TRACK_DUP=1, C_FXTRK=lab("gfxmix", "c_gx_autofx"), C_SCL=lab("tmenu", "c_tmscl"), C_COPY=lab("trackdup", "c_td_copy"))
        if os.environ.get("RH_DUP_GREEN") == "1":
            defs["DUP_GREEN"] = 1
    code, labels = compile_c(start, defs, src=ROOT / "modules" / "undo.c", name="undo", prefix="c_un_", need=LABELS, low=low)
    low_code = b""
    if hand:
        low_code, code = code[:low_end - low].rstrip(b"\xff"), code[start - low:]
        low_code += b"\xff" * (-len(low_code) & 3)
        place(img, low, low_end, low_code)
    place(img, start, end, code)
    stub, st = stubs(STUBS[0], labels, prev)
    place(img, *STUBS, stub)
    to = lambda k: st["c_us_" + k.lower()]  # noqa: E731
    for k, a in heads.items():
        rhbuild.patch(img, a, f"b.w #{prev[k]:#x}", b_w(a, to(k)))
    for k, a in calls.items():
        was = dict(OUT=prev["OUT"], PASTE=PASTE, CLEAR=CLEAR)[k]
        rhbuild.patch(img, a, f"bl #{was:#x}", bl(a, to(k)))
    at = lab("stepmut", "c_sm_undosnap")
    rhbuild.patch(img, at, "bx lr|nop", b_w(at, labels["c_un_snap"]))
    labels.update({k: v for k, v in st.items() if k.startswith("c_us_")})
    report["undo"] = dict(base=hex(start), bytes=len(code), stubs=hex(STUBS[0]), stub_bytes=len(stub), ram=hex(BKP), ram_len=BKP_LEN,
                          state=hex(STATE), state_len=DUP_LEN if dup else HAND_LEN if hand else STATE_LEN, prev={k.lower(): hex(v) for k, v in prev.items()},
                          labels={k: hex(v) for k, v in labels.items()}, **(dict(hand=True, low=hex(low), low_bytes=len(low_code)) if hand else {}))
    if "DUP_GREEN" in defs:
        report["undo"]["dup_green"] = True
    return start + len(code)
