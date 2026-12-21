"""Dotted Beat Repeat test (a build with dotrep.py): the Beat Repeat settings' second knob is straight / triplet / dotted; a pad's
rate byte 9-11 = 1/32D, 1/16D, 1/8D, sent to the DSP as the sync table's 9, 18 and 36 ticks; 0-8 stay the stock's.

    python tests/emu_dotrep.py STOCK.bin BUILT.bin RAM.bin
"""
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE / "tests"), str(HERE / "modules"), str(HERE / "remix" / "tools")]
import emu_tmenu as ET  # noqa: E402
from unicorn import UC_HOOK_CODE  # noqa: E402
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2  # noqa: E402

GFX = 0x200438BC                            # the Grid FX settings' owner: [+0x2C] its knob store, [+0x14] the pad
TBL = 0x20043A84                            # the 16 Grid FX pads, 7 B each: type, rate, ...
LOAD, KNOB, SEND, WR16, GETP, COMMIT = 0x0804A170, 0x08049FCC, 0x08030988, 0x08031200, 0x08046410, 0x0803FBEC
SYNC = 0x0806744C                           # the DSP's sync lengths in ticks (48 = 1/4)
SLOT = 5
fails = []


def ok(cond, what):
    print(("PASS " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


def main():
    fw, ram = (open(a, "rb").read() for a in sys.argv[2:4])
    uc = ET.setup(fw, ram)
    call, u32 = ET.call, ET.u32
    store = lambda: u32(uc, GFX + 0x2C)                                       # noqa: E731
    item = lambda i: uc.mem_read(ET.ptr(uc, store(), i), 2)                    # noqa: E731
    ticks = lambda idx: struct.unpack("<H", uc.mem_read(SYNC + 2 * idx, 2))[0]  # noqa: E731

    def load(rate):
        uc.mem_write(TBL + 7 * SLOT, bytes([0, rate, 0x40, 0, 0, 0, 0]))
        call(uc, LOAD, GFX, TBL + 7 * SLOT); call(uc, COMMIT, store())
        return item(7)[0], item(8)[0]

    load(7)
    ok(bytes(item(2)) == b"\x00\x02", f"the second knob goes 0-2: {bytes(item(2)).hex()}")
    ok(bytes(item(1)) == b"\x00\x03", "the length knob stays 0-3")
    stock = {0: (3, 1), 1: (3, 0), 2: (2, 1), 3: (2, 0), 4: (1, 1), 5: (1, 0), 6: (0, 1), 7: (0, 0)}
    ok(all(load(r) == k for r, k in stock.items()), "rates 0-7 show on the knobs as the stock's")
    ok(load(9) == (2, 2) and load(10) == (1, 2) and load(11) == (0, 2), "rates 9-11 show as 1/32, 1/16, 1/8 with dotted")

    uc.mem_write(ET.ptr(uc, u32(uc, GFX + 0x14), 0), bytes([SLOT]))
    wr = []

    def w16(u, a, n, d):
        wr.append((u.reg_read(UC_ARM_REG_R1), u.reg_read(UC_ARM_REG_R2))); u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))
    uc.hook_add(UC_HOOK_CODE, w16, None, WR16, WR16 + 1)

    def turn(ln, kind):
        load(7)
        for half in (0xC, 0x10):                                            # the store's two copies
            uc.mem_write(u32(uc, store() + half) + 4 * 7, bytes([ln]))
        call(uc, KNOB, GFX, 1, kind)
        return uc.mem_read(TBL + 7 * SLOT + 1, 1)[0]
    got = {(ln, k): turn(ln, k) for ln in range(4) for k in range(3)}
    ok([got[(ln, 0)] for ln in range(4)] == [7, 5, 3, 1] and [got[(ln, 1)] for ln in range(4)] == [6, 4, 2, 0],
       f"straight and triplet give the stock's rates: {got}")
    ok([got[(ln, 2)] for ln in range(4)] == [11, 10, 9, 1], "dotted: 1/8D, 1/16D, 1/32D; 1/64 keeps 1/64")

    vals = {}

    def getp(u, a, n, d):
        u.reg_write(UC_ARM_REG_R0, vals.get(u.reg_read(UC_ARM_REG_R1), 0)); u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))
    uc.hook_add(UC_HOOK_CODE, getp, None, GETP, GETP + 1)

    def sent(rate):
        vals.update({0xA: 1, 0xB: rate, 0xC: 0}); wr.clear(); call(uc, SEND)
        r1, r2 = wr[-1]
        return r2, ticks((r1 >> 8 & 0xFF) - 1)
    ok([sent(r) for r in range(9)] == [(0xD4, t) for t in (2, 3, 4, 6, 8, 12, 16, 24, 48)], "rates 0-8 send the stock's lengths")
    ok([sent(r)[1] for r in (9, 10, 11)] == [9, 18, 36], "rates 9-11 send 9, 18, 36 ticks: 1/32D, 1/16D, 1/8D")

    print("ALL PASS" if not fails else f"{len(fails)} FAILED")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
