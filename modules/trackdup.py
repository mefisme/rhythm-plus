"""Duplicate track (MIT): Duplicate held + track A, then track B twice = B becomes a copy of A: sound, sample, mixer, sends, side chain,
Granular and stretch settings, and the 8 patterns with their automation (trackdup.c). undo.c has the buttons and lights.
The gesture: Circuit Remix by Ghillermo (MIT), which copies the knobs and the sample. Install before undo.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / d) for d in ("modules", "builds", "tests", "remix/tools")]
from stepmut import compile_c  # noqa: E402


def install(img, report, base_addr, end=None):
    import rhbuild
    lab = lambda k, n: int(report[k]["labels"][n], 16)  # noqa: E731
    arm = report["stretch"]["arm"]
    base_addr = (base_addr + 3) & ~3
    defs = dict(C_PCSYNC=lab("pageclear", "c_pcsync"), C_RRT=lab("rhrec", "c_rrt"), C_SENDDUP=lab("gfxmix", "c_gx_senddup"),
                C_GRDUP=report["granular"]["arm_kernel"]["labels"]["c_gr_runtime_track_copy"], C_SNAP=lab("stepmut", "c_sm_undosnap"),
                GSTATE=int(report["granular"]["bridge"]["slot"], 16), ST_SLOT=int(arm["slot"], 16), ST_BLK=arm["blk_off"])
    if "looper" in report:
        defs["C_LPDUP"] = lab("looper", "c_lp_dup")
    code, labels = compile_c(base_addr, defs, src=ROOT / "modules" / "trackdup.c", name="trackdup", prefix="c_td_", need=("c_td_copy",))
    if end is None:
        img += bytes([0xFF]) * (base_addr - rhbuild.BASE - len(img)) + code
        while len(img) % 4:
            img.append(0xFF)
    else:
        o = base_addr - rhbuild.BASE
        assert base_addr + len(code) <= end and all(b == 0xFF for b in img[o:o + len(code)]), "trackdup does not fit its gap"
        img[o:o + len(code)] = code
    report["trackdup"] = dict(base=hex(base_addr), code=len(code), labels={k: hex(v) for k, v in labels.items()})
