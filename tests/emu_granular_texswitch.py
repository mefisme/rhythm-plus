"""Triggered to Textured while a note comes every 60 ms, as from the arpeggiator: python tests/emu_granular_texswitch.py a369

The chip here starts its 74 ms fade again at each stop it gets, the worst case. The track must reach Textured, and notes must play after.
"""
import struct
import sys
import emu_granular_modefade as M
from emu_granular_modefade import ACTIVE, CONTROL, E, F, IDLE_ACK, SNAPSHOT, STOP, TEXTURE, TRIGGERED, UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R4
import cthresh

T, FADE, FRAME, CLOCKS = 2, 74, 5, (0x20006F3C, 0x20000820)
NOTE_ON, NOTE_OFF, SENT = 0x08040778, 0x0804083C, 0x080406B6      # SENT: a message past Granular's filter, r4 = its two words


def main():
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
    switched = reached = None
    for k in range(400):
        now += FRAME
        for at in CLOCKS:
            u.mem_write(at, struct.pack("<I", now))
        if end and now >= end:
            on, end = False, None
        snap.update({SNAPSHOT + 8 * T: ACTIVE if on else IDLE_ACK, SNAPSHOT + 8 * T + 1: epoch[0], SNAPSHOT + 8 * T + 2: now & 0xFFFF})
        if k == 20:
            u.mem_write(s + 168 + T, bytes([TEXTURE])); switched = now
        if k % 12 == 0:
            E.call(u, NOTE_ON, T, 60 + k // 12 * 5 % 36, 100)
        if k % 12 == 6:
            E.call(u, NOTE_OFF, T, 60 + k // 12 * 5 % 36, 0, 0)
        E.call(u, K["c_gr_runtime_frame"], s, 1, 0)
        mode, _, phase = struct.unpack("<BBB", u.mem_read(s + 12 * T + 8, 3))
        if switched and not reached and (mode, phase) == (TEXTURE, 0):
            reached = now
    assert reached, "the track never gets to Textured while notes keep coming"
    assert reached - switched <= 200, reached - switched
    print(f"PASS Textured {reached - switched} ms after the tap, with a note every 60 ms")
    notes = [t for t, c in sent if c in (9, 10) and t > reached]
    assert len(notes) > 20, len(notes)
    print(f"PASS {len(notes)} notes reach the chip after it")
    print("ALL PASS")


if __name__ == "__main__":
    main()
