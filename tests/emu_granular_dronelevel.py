"""A Textured drone's level when Play comes: python tests/emu_granular_dronelevel.py a375

The unit's frame or a step's note can come first (with an external clock the step does). The drone starts at 127 both ways, and its later
steps change only the pitch. With Retrigger on, and while stopped, a note keeps its own velocity.
"""
import struct
import sys
import emu_granular_modefade as M
from emu_granular_modefade import ACTIVE, CONTROL, E, F, IDLE_ACK, SNAPSHOT, STOP, TEXTURE, TRIGGERED, UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R4
import cthresh

T, FADE, FRAME, CLOCKS = 2, 74, 5, (0x20006F3C, 0x20000820)
NOTE_ON, NOTE_OFF, SENT = 0x08040778, 0x0804083C, 0x080406B6      # SENT: a message past Granular's filter, r4 = its two words


def first_notes(first, playing=1, retrigger=0):
    u = F.setup(); g = E.MAN["report"]["granular"]; K, b = g["arm_kernel"]["labels"], g["bridge"]; s = int(b["slot"], 16)
    snap, epoch, sent = {}, [40 + T], []
    now, on, end = 100000, True, None

    def ret(v=0): u.reg_write(UC_ARM_REG_R0, v); u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))
    def hook(at, fn): u.hook_add(UC_HOOK_CODE, lambda *_: fn(), None, at, at + 1)

    def write():
        if u.reg_read(UC_ARM_REG_R0) == CONTROL + 4 * T + 1:
            epoch[0] = u.reg_read(UC_ARM_REG_R1)
        ret()

    def message():
        nonlocal on, end
        word = struct.unpack("<I", u.mem_read(u.reg_read(UC_ARM_REG_R4), 4))[0]
        if word & 7 == T:
            sent.append((now, word >> 20))
            if word >> 20 == 9:
                on, end = True, None
            elif word >> 20 == 8:
                end = now + FADE

    def stop():
        nonlocal end
        end = now + FADE; ret()
    hook(K["c_gr_dsp_write"], write); hook(SENT, message); hook(STOP, stop)
    hook(K["c_gr_shared_read"], lambda: ret(snap.get(u.reg_read(UC_ARM_REG_R0), 0))); hook(K["c_gr_sample_read"], ret)
    for at, v in ((b["ready"], cthresh.READY), (b["wait"], 255), (b["upload"], 0)):
        u.mem_write(int(at, 16), bytes([v]))
    u.mem_write(s + 184, struct.pack("<I", E.u32(u, s + 184) | 3))
    u.mem_write(s + 12 * T, struct.pack("<IIBBBB", 40 + T, 0, TRIGGERED, TRIGGERED, 0, 1)); u.mem_write(s + 168 + T, bytes([TRIGGERED])); u.mem_write(s + 469, bytes(3))
    config = TEXTURE | 8 * retrigger
    u.mem_write(s + 12 * T, struct.pack("<IIBBBB", 40 + T, 0, TEXTURE, TEXTURE, 0, 1)); u.mem_write(s + 168 + T, bytes([config])); u.mem_write(s + 469, bytes(3))
    E.call(u, 0x0803FC58, 0x200122B0, 0); p0 = u.reg_read(UC_ARM_REG_R0); u.mem_write(p0, b"\0"); on = False; vel = []

    def level():
        word = struct.unpack("<I", u.mem_read(u.reg_read(UC_ARM_REG_R4), 4))[0]
        if word & 7 == T and word >> 20 in (9, 10):
            vel.append((word >> 20, word >> 8 & 127))
    hook(SENT, level)

    def frame():
        nonlocal now, on, end
        now += FRAME
        for at in CLOCKS:
            u.mem_write(at, struct.pack("<I", now))
        if end and now >= end:
            on, end = False, None
        snap.update({SNAPSHOT + 8 * T: ACTIVE if on else IDLE_ACK, SNAPSHOT + 8 * T + 1: epoch[0], SNAPSHOT + 8 * T + 2: now & 0xFFFF})
        E.call(u, K["c_gr_runtime_frame"], s, 1, 0)
    for _ in range(30):
        frame()
    u.mem_write(p0, bytes([playing])); vel.clear()
    if first == "frame":
        frame()
    for k in range(60):
        if k % 12 == 0:
            E.call(u, NOTE_ON, T, 60, 80)
        frame()
    return vel


def main():
    bad = 0

    def ok(cond, what):
        nonlocal bad
        print(("PASS " if cond else "FAIL ") + what); bad += not cond
    for first in ("frame", "step"):
        v = first_notes(first); ok(v and v[0][0] == 9 and all(x == 127 for c, x in v if c == 9) and all(c == 10 for c, _ in v[2:]), f"the {first} first: each start of the drone is at 127, then only pitch changes {v[:4]}")
    v = first_notes("step", retrigger=1); ok(any(c == 9 and x == 80 for c, x in v), f"Retrigger on: a step plays at its own velocity {v[:4]}")
    v = first_notes("step", playing=0); ok(v and all(x == 80 for _, x in v), f"stopped: a key plays at its own velocity {v[:3]}")
    print("ALL PASS" if not bad else f"{bad} FAILED")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
