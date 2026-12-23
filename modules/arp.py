"""Arpeggiator (MIT): the keys held in a track's Note View play one after the other on the clock (arp.c). Shift + Note after the scale page
opens its page: K1 speed, K2 mode, K3 straight / triplet / dotted, K4 octaves, K5 note length, K6 latch.
Install last, after dsppack.install_late: the pieces go in the gaps that the packing leaves.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / d) for d in ("modules", "builds", "tests", "remix/tools")]
from stepmut import compile_c  # noqa: E402

BLK_OFF, BLK_LEN = 780, 4 + 8 * 6           # rhrec's tail: "ARP1", 6 settings a track
RESTART = os.environ.get("RH_ARPSTART") == "1"   # Play starts each chord over; its own tempo while the clock is stopped
MUTES = os.environ.get("RH_ARPMUTE") == "1"      # a muted track's latched arp is silent and keeps its place
RUNONLY = os.environ.get("RH_ARPRUN") == "1"      # it plays only while the playhead runs; latched chords stay through Stop
ONESENDER = os.environ.get("RH_ARPSENDER") == "1"  # only the clock starts and ends notes; the knobs and keys change the chord
STATE, STATE_LEN = 0x39B0, 16 + 8 * 28 + 4 * RESTART      # ITCM, after the Gater's beat count
VT_PRESS, PRESS = 0x08067248, 0x0805D7A0    # the Note views' key press and release
VT_RELEASE, RELEASE = 0x0806724C, 0x0805D988
PULSE, PULSE_HEAD = 0x08033366, "push {r4, lr}|mov r4, r0"
LOAD_TAIL, TMOUT_CALL = 0x080379AE, 10
TICK = 0x0803242C                           # the clock timer's callback, a jump
PIECES = (                                  # part -> its functions; each needs only what the pieces around it define
    (1, ("c_ar_held", "c_ar_end", "c_ar_fire", "c_ar_pulse") + (("c_ar_off",) if RESTART else ()) + (("c_ar_step",) if RESTART and not RUNONLY else ())),
    (2, ("c_ar_get", "c_ar_put", "c_ar_press", "c_ar_release", "c_ar_load", "c_ar_wipe", "c_ar_dup")),
    (3, ("c_ar_knob", "c_ar_out")),
) + (((4, ("c_ar_tick",) + (("c_ar_muted",) if MUTES else ())),) if RESTART else ())


def install(img, report):
    import countin as C
    import dotgate
    import gfxmix
    import rhbuild
    import rhrec
    import tmenu as T
    from thumb import b_w, bl
    lab = lambda k, n: int(report[k]["labels"][n], 16)  # noqa: E731
    assert BLK_OFF >= gfxmix.PK_OFF + gfxmix.PK_LEN and BLK_OFF + BLK_LEN <= rhrec.FREE_LEN
    assert STATE >= dotgate.STATE + 4 and STATE + STATE_LEN <= 0x3ADF
    out_call = lab("tmenu", "c_tmout") + TMOUT_CALL
    wipe = lab("trackreset", "c_trreset_pages_call")
    td, lp_dup = int(report["trackdup"]["base"], 16), lab("looper", "c_lp_dup")
    dup = [a for a in range(td, td + report["trackdup"]["code"] - 2, 2)
           if img[a - rhbuild.BASE + 1] & 0xF8 == 0xF0 and img[a - rhbuild.BASE + 3] & 0xD0 == 0xD0 and rhbuild.bl_target(img, a) == lp_dup]
    assert len(dup) == 1, "trackdup calls the looper's copy once"
    prev = dict(NEXT_KNOB=rhbuild.bw_target(img, T.KN_ENTRY), NEXT_OUT=rhbuild.bl_target(img, out_call), NEXT_LOAD=rhbuild.bw_target(img, LOAD_TAIL),
                NEXT_WIPE=rhbuild.bl_target(img, wipe), NEXT_DUP=lp_dup)
    if RESTART:
        prev["NEXT_TICK"] = rhbuild.bw_target(img, TICK)
    code_at = dict(prev, GET=0x0803FC58, CIOK=lab("countin", "c_ciok"), RRT=lab("rhrec", "c_rrt"), LAMP=lab("scales", "c_sc_lamp"), KEY_ON=0x0805DE98,
                   KEY_OFF=0x0805DF0C, KEY_IDX=0x0805DFEA, PRESS=PRESS, RELEASE=RELEASE, PULSE_REST=PULSE + 4)
    defs = dict(BLK_OFF=BLK_OFF, STATE=STATE, TRANSPORT=C.TRANSPORT, PAGE=int(report["scales"]["state"], 16) + 4,
                TPE_OPEN=int(report["tmenu"]["slot"], 16) + T.O_OPEN)
    if RESTART:
        defs.update(RESTART=1, TEMPO=C.TEMPO)
    if MUTES:
        assert RESTART
        defs["MUTES"] = 1
    if RUNONLY:
        assert RESTART
        defs["RUNONLY"] = 1
    if ONESENDER:
        assert RUNONLY
        defs["ONESENDER"] = 1
    make = lambda part, need, at, others: compile_c(at, dict(defs, PART=part), src=ROOT / "modules" / "arp.c", name="arp", prefix="c_ar_",  # noqa: E731
                                                    need=need, code_at=dict(code_at, **others))
    names = [n for _, need in PIECES for n in need]
    # the sizes first, then a gap for each piece, then the pieces with each other's addresses
    holes = report["dsppack"]["holes"]
    at, sizes = {}, {}
    draft = {n: 0x08060000 for n in names}
    for part, need in PIECES:
        sizes[part] = len(make(part, need, 0x08060000, {n: a for n, a in draft.items() if n not in need})[0]) + 8
    for part in sorted(sizes, key=sizes.get, reverse=True):
        h = min((h for h in holes if int(h[1], 16) - (int(h[0], 16) + 3 & ~3) >= sizes[part]), key=lambda h: h[2])
        at[part] = int(h[0], 16) + 3 & ~3
        h[0] = hex(at[part] + sizes[part])
        h[2] = int(h[1], 16) - int(h[0], 16)
    labels = {}
    for _ in range(4):                      # the addresses settle once every piece knows the others'
        before = dict(labels)
        codes = {}
        for part, need in PIECES:
            codes[part], got = make(part, need, at[part], {n: labels.get(n, 0x08060000) for n in names if n not in need})
            labels.update({n: got[n] for n in need})
        if labels == before:
            break
    assert labels == before
    for part, code in codes.items():
        o = at[part] - rhbuild.BASE
        assert len(code) <= sizes[part] and all(x == 0xFF for x in img[o:o + sizes[part]]), f"piece {part}'s gap"
        img[o:o + len(code)] = code
    report["dsppack"]["hole_bytes"] -= sum(sizes.values())
    for vt, was, to in ((VT_PRESS, PRESS, "c_ar_press"), (VT_RELEASE, RELEASE, "c_ar_release")):
        o = vt - rhbuild.BASE
        assert int.from_bytes(img[o:o + 4], "little") == was | 1
        img[o:o + 4] = (labels[to] | 1).to_bytes(4, "little")
    rhbuild.patch(img, PULSE, PULSE_HEAD, b_w(PULSE, labels["c_ar_pulse"]))
    for site, key, to in ((T.KN_ENTRY, "NEXT_KNOB", "c_ar_knob"), (LOAD_TAIL, "NEXT_LOAD", "c_ar_load"), *(((TICK, "NEXT_TICK", "c_ar_tick"),) if RESTART else ())):
        rhbuild.patch(img, site, f"b.w #{prev[key]:#x}", b_w(site, labels[to]))
    for site, key, to in ((out_call, "NEXT_OUT", "c_ar_out"), (wipe, "NEXT_WIPE", "c_ar_wipe"), (dup[0], "NEXT_DUP", "c_ar_dup")):
        rhbuild.patch(img, site, f"bl #{prev[key]:#x}", bl(site, labels[to]))
    report["arp"] = dict(code=sum(len(c) for c in codes.values()), pieces={str(p): [hex(at[p]), len(c)] for p, c in codes.items()}, blk_off=BLK_OFF, blk_len=BLK_LEN,
                         state=hex(STATE), state_len=STATE_LEN, mutes=MUTES, run_only=RUNONLY, **({"one_sender": True} if ONESENDER else {}), prev={k: hex(v) for k, v in prev.items()}, labels={k: hex(v) for k, v in labels.items()})
