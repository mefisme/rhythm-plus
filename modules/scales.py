"""Note scales (MIT): one root and scale for the project, chosen on a page that Shift + Note opens in the expanded Note View (scales.c).
Install after loopers.py: its pad and light entries come in front of the looper's; its button entry heads the chain.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / d) for d in ("modules", "builds", "tests", "remix/tools")]
from stepmut import compile_c  # noqa: E402

BLK_OFF, BLK_LEN = 354, 4                   # rhrec's tail: after the looper's block, before Sample Mode's switches
STATE, STATE_LEN = 0x39A0, 8                # ITCM, after the looper's state: the rebuild marker, the open flag
CONT_VT = 0x080678DC                        # the track view's pad press
BUILD_CALL, CHROMATIC, REBUILD = 0x08055FAC, 0x08055E8C, 0x08055F8C   # the keyboard rebuild's call of the stock piano
TMOUT_CALL = 10                             # the output stage's call in tmenu's c_tmout
LABELS = ("c_sc_build", "c_sc_pad", "c_sc_out", "c_sc_btn")


def install(img, report, base_addr):
    import countin as C
    import loopers
    import rhbuild
    import tmenu as T
    from thumb import b_w, bl
    lab = lambda k, n: int(report[k]["labels"][n], 16)  # noqa: E731
    L = loopers
    assert L.BLK_OFF + L.BLK_LEN <= BLK_OFF and BLK_OFF + BLK_LEN <= 384
    assert STATE >= L.STATE + L.STATE_LEN + L.OVER_LEN + L.BARS_LEN + L.GUARD_LEN + L.BEATS_LEN + L.PUNCH_LEN + L.KEEP_LEN and STATE + STATE_LEN <= 0x3ADF
    out_call = lab("tmenu", "c_tmout") + TMOUT_CALL
    o = CONT_VT - rhbuild.BASE
    prev = dict(NEXT_PAD=int.from_bytes(img[o:o + 4], "little") & ~1, NEXT_OUT=rhbuild.bl_target(img, out_call),
                NEXT_BTN=rhbuild.bw_target(img, C.BTN_ENTRY))
    code_at = dict(GET=0x0803FC58, CHROMATIC=CHROMATIC, REBUILD=REBUILD, RRT=lab("rhrec", "c_rrt"), CIOK=lab("countin", "c_ciok"),
                   SCL=lab("tmenu", "c_tmscl"), **prev)
    base_addr = (base_addr + 3) & ~3
    arp = os.environ.get("RH_ARP") == "1"
    key = "c_sm_key" in report["stepmut"]["labels"]
    defs = dict(BLK_OFF=BLK_OFF, STATE=STATE, TPE_OPEN=int(report["tmenu"]["slot"], 16) + T.O_OPEN, **({"KEY": 1} if key else {}), **({"ARP": 1} if arp else {}))
    code, labels = compile_c(base_addr, defs, src=ROOT / "modules" / "scales.c", name="scales", prefix="c_sc_",
                             need=LABELS + (("c_sc_key",) if key else ()) + (("c_sc_lamp",) if arp else ()), code_at=code_at)
    assert base_addr >= rhbuild.BASE + len(img)
    img += b"\xff" * (base_addr - rhbuild.BASE - len(img)) + code
    img += b"\xff" * (-len(img) % 4)
    rhbuild.patch(img, BUILD_CALL, f"bl #{CHROMATIC:#x}", bl(BUILD_CALL, labels["c_sc_build"]))
    img[o:o + 4] = (labels["c_sc_pad"] | 1).to_bytes(4, "little")
    rhbuild.patch(img, out_call, f"bl #{prev['NEXT_OUT']:#x}", bl(out_call, labels["c_sc_out"]))
    rhbuild.patch(img, C.BTN_ENTRY, f"b.w #{prev['NEXT_BTN']:#x}", b_w(C.BTN_ENTRY, labels["c_sc_btn"]))
    if key:                                 # Step Mutate's stub: notes land in the scale
        at = int(report["stepmut"]["labels"]["c_sm_key"], 16)
        rhbuild.patch(img, at, "bx lr|nop", b_w(at, labels["c_sc_key"]))
    report["scales"] = dict(base=hex(base_addr), code=len(code), **({"mutkey": True} if key else {}), blk_off=BLK_OFF, blk_len=BLK_LEN, state=hex(STATE),
                            prev={k: hex(v) for k, v in prev.items()}, labels={k: hex(v) for k, v in labels.items()})
    return base_addr + len(code)
