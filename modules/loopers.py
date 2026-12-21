"""Looper (MIT): Sample Mode's pad 30 makes a track a looper. Its Sample view then has loop lengths on pads 17-20 (1, 2, 4, 8 bars) and 8
loops on pads 25-32, the track's patterns 1-8 (loopers.c). An empty loop records from the next bar for that length and plays at once.
A full one plays after the pattern ends. Clear + a loop deletes it and its sample. MIDI keys C4 D4 E4 F4 G4 A4 B4 C5 = loops 1-8.
Install before trackdup (which copies the switch and length) and undo (whose load stub goes in front of this one's).
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / d) for d in ("modules", "builds", "tests", "remix/tools")]
import tmenu as T  # noqa: E402
from stepmut import compile_c  # noqa: E402

BLK_OFF, BLK_LEN = 328, 26                  # rhrec's tail
HELP = ("c_lh_used", "c_lh_unit", "c_lh_lamp", "c_lh_fill")     # in a second piece with keep
STATE, STATE_LEN = 0x3924, 52               # ITCM, after undo's
OVER_LEN, BARS_LEN, GUARD_LEN, BEATS_LEN, PUNCH_LEN, KEEP_LEN = 20, 12, 16, 12, 8, 4     # more for overdub, bars, guard, beats, punch-in
VT_PAD, PAD = 0x080678DC, 0x0804D7A0        # the track view's pad press
VT_NOTE, NOTE = 0x080665E4, 0x0803F5A8      # MIDI In's note-on
BEAT, LOAD_TAIL = 0x080333AA, 0x080379AE
SAVE = 0x080472E2                           # the stock's save: its first two instructions are c_lp_save's last
VT_PM, PM_EVENT = 0x08066F80, 0x080385C8    # the project manager's events (load, save)
VT_PK, PK_EVENT = 0x08068434, 0x08039BB4    # the pack manager's events (load)
STOCK_OUT, TMOUT_CALL = 0x0803E8E6, 10  # the output stage and its call in tmenu's c_tmout
LABELS = tuple("c_lp_" + n for n in ("pad", "note", "beat", "load", "wipe", "dup", "out"))


STOCK = dict(GET=0x0803FC58, PUT=0x0803FD26, COMMIT=0x0803FBEC, DSP_WRITE=0x08031228, RELOAD=0x08048932, CLEAR_PAT=0x08047AD8, LENGTH=0x08034268,
             LOCATE=0x080342E0, ARM=0x0803CCB2, STOP=0x0803CCE4, RECWORDS=0x08030D84, DELETE=0x0803A10E, SM_TRACK=0x0805800E, STOCK_PAD=PAD,
             STOCK_NOTE=NOTE, STOCK_OUT=STOCK_OUT)


def install(img, report, base_addr, step_note=72, thresh=(0x371E9, 0), mark=True, over=False, end=None, bars=False, tap=False, guard=False, safe=False, beats=False, punch=False, odpeak=False, dubs=False, keep=False, help_at=None):
    """step_note: the loop's step; 72 plays the sample at its own speed, as a step the stock places. thresh: the recorder's threshold word
    and its off value (A347 has note 60 and 0x307B0, which is the input monitor's level)"""
    import gfxmix
    import rhbuild
    import stretch_arm
    import overdub_dsp
    import undo
    from thumb import b_w, bl
    lab = lambda k, n: int(report[k]["labels"][n], 16)  # noqa: E731
    taken = ((192, 84), (276, 20), (stretch_arm.BLK_OFF, stretch_arm.BLK_LEN), (384, 20), (404, 100), (gfxmix.CUE_OFF, gfxmix.CUE_LEN))
    assert all(BLK_OFF + BLK_LEN <= o or o + n <= BLK_OFF for o, n in taken)
    assert STATE >= undo.STATE + undo.DUP_LEN and STATE + STATE_LEN + (OVER_LEN if over else 0) + (BARS_LEN if bars else 0) + (GUARD_LEN if guard else 0) + (BEATS_LEN if beats else 0) + (PUNCH_LEN if punch else 0) + (KEEP_LEN if keep else 0) <= 0x3ADF
    out_call = lab("tmenu", "c_tmout") + TMOUT_CALL
    wipe = lab("trackreset", "c_trreset_pages_call")
    prev = dict(BEAT=rhbuild.bw_target(img, BEAT), LOAD=rhbuild.bw_target(img, LOAD_TAIL), WIPE=rhbuild.bl_target(img, wipe))
    code_at = dict(STOCK, **(dict(CORE0_WRITE=0x08031200) if over else {}), **(dict(DSP_READ=0x080314D6) if bars else {}), **(dict(SAVE_REST=SAVE + 4) if guard else {}), **(dict(PM_EVENT=PM_EVENT, PK_EVENT=PK_EVENT) if safe else {}), RRT=lab("rhrec", "c_rrt"), CIOK=lab("countin", "c_ciok"), SCL=lab("tmenu", "c_tmscl"), SNAP=lab("stepmut", "c_sm_undosnap"),
                   FXTRK=lab("gfxmix", "c_gx_autofx"), **{"NEXT_" + k: v for k, v in prev.items()})
    base_addr = (base_addr + 3) & ~3
    help_code = None
    if help_at:                             # four helpers at the image end: the zeros block is full
        help_at = (help_at + 3) & ~3
        help_code, help_labels = compile_c(help_at, dict(SPLIT=2, STATE=STATE, STEP_NOTE=step_note, THRESH_AT=thresh[0], THRESH_V=thresh[1], MARK=int(mark), **(dict(OVER=1, OD_MODE=overdub_dsp.HOST | overdub_dsp.MODE, OD_RECSLOT=overdub_dsp.REC_SLOT) if over else dict(OVER=0)), **(dict(BARS=1, OD_TRACK=overdub_dsp.HOST | overdub_dsp.TRK, OD_LEVEL=overdub_dsp.HOST | overdub_dsp.LV_ON) if bars else dict(BARS=0)), TAP=int(tap), GUARD=int(guard), SAFE=int(safe), BEATS=int(beats), PUNCH=int(punch), ODPEAK=int(odpeak), DUBS=int(dubs), KEEP=int(keep), BLK_OFF=BLK_OFF, TPE_OPEN=int(report["tmenu"]["slot"], 16) + T.O_OPEN), src=ROOT / "modules" / "loopers.c", name="looper2", prefix="c_lh_",
                                           need=HELP, code_at=code_at)
        code_at.update({k: help_labels[k] for k in HELP})
    code, labels = compile_c(base_addr, dict(SPLIT=1 if help_at else 0, STATE=STATE, STEP_NOTE=step_note, THRESH_AT=thresh[0], THRESH_V=thresh[1], MARK=int(mark), **(dict(OVER=1, OD_MODE=overdub_dsp.HOST | overdub_dsp.MODE, OD_RECSLOT=overdub_dsp.REC_SLOT) if over else dict(OVER=0)), **(dict(BARS=1, OD_TRACK=overdub_dsp.HOST | overdub_dsp.TRK, OD_LEVEL=overdub_dsp.HOST | overdub_dsp.LV_ON) if bars else dict(BARS=0)), TAP=int(tap), GUARD=int(guard), SAFE=int(safe), BEATS=int(beats), PUNCH=int(punch), ODPEAK=int(odpeak), DUBS=int(dubs), KEEP=int(keep), BLK_OFF=BLK_OFF, TPE_OPEN=int(report["tmenu"]["slot"], 16) + T.O_OPEN), src=ROOT / "modules" / "loopers.c", name="looper", prefix="c_lp_",
                             need=LABELS + (("c_lp_save",) if guard else ()) + (("c_lp_pm", "c_lp_pk") if safe else ()), code_at=code_at)
    if help_code:
        assert help_at >= rhbuild.BASE + len(img), "the helpers go at the image end"
        img += bytes([0xFF]) * (help_at - rhbuild.BASE - len(img)) + help_code
        while len(img) % 4:
            img.append(0xFF)
    if end is None:
        img += bytes([0xFF]) * (base_addr - rhbuild.BASE - len(img)) + code
        while len(img) % 4:
            img.append(0xFF)
    else:
        o = base_addr - rhbuild.BASE
        assert base_addr + len(code) <= end and all(b == 0xFF for b in img[o:o + len(code)]), f"the looper does not fit its gap: {len(code)} B for {end - base_addr}"
        img[o:o + len(code)] = code
    for at, was, to in ((VT_PAD, PAD, "c_lp_pad"), (VT_NOTE, NOTE, "c_lp_note")) + (((VT_PM, PM_EVENT, "c_lp_pm"), (VT_PK, PK_EVENT, "c_lp_pk")) if safe else ()):
        o = at - rhbuild.BASE
        assert int.from_bytes(img[o:o + 4], "little") == was | 1, hex(at)
        img[o:o + 4] = (labels[to] | 1).to_bytes(4, "little")
    rhbuild.patch(img, BEAT, f"b.w #{prev['BEAT']:#x}", b_w(BEAT, labels["c_lp_beat"]))
    if guard:
        rhbuild.patch(img, SAVE, "push {r1, r2, r3, r4, r5, lr}|mov r4, r1", b_w(SAVE, labels["c_lp_save"]))
    rhbuild.patch(img, LOAD_TAIL, f"b.w #{prev['LOAD']:#x}", b_w(LOAD_TAIL, labels["c_lp_load"]))
    rhbuild.patch(img, wipe, f"bl #{prev['WIPE']:#x}", bl(wipe, labels["c_lp_wipe"]))
    rhbuild.patch(img, out_call, f"bl #{STOCK_OUT:#x}", bl(out_call, labels["c_lp_out"]))
    report["looper"] = dict(base=hex(base_addr), code=len(code), blk_off=BLK_OFF, blk_len=BLK_LEN, state=hex(STATE), state_len=STATE_LEN + (OVER_LEN if over else 0) + (BARS_LEN if bars else 0) + (GUARD_LEN if guard else 0) + (BEATS_LEN if beats else 0) + (PUNCH_LEN if punch else 0) + (KEEP_LEN if keep else 0), prev={k.lower(): hex(v) for k, v in prev.items()},
                            out_call=hex(out_call), **(dict(mark=True) if mark else {}), **(dict(over=True) if over else {}), **(dict(bars=True) if bars else {}), **(dict(tap=2 if tap > 1 else True) if tap else {}), **(dict(guard=True) if guard else {}), **(dict(safe=True) if safe else {}), **(dict(beats=True) if beats else {}), **(dict(punch=True) if punch else {}), **(dict(odpeak=True) if odpeak else {}), **(dict(dubs=True) if dubs else {}), **(dict(keep=True, help=hex(help_at), help_code=len(help_code)) if keep else {}), labels={k: hex(v) for k, v in labels.items()})
