"""Dotted Gater test (a build with dotgate.py): the Gater settings' second knob is straight / triplet / dotted; a pad's rate
byte 12-17 = 1 bar ... 1/32 dotted, sent to the DSP as a period 1.5 times the straight one; 0-11 stay the stock's. The beat
clock to the Gater restarts every 24 beats; the other two readers get the stock's clock.

    python tests/emu_dotgate.py STOCK.bin BUILT.bin RAM.bin
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE / "tests"), str(HERE / "modules"), str(HERE / "remix" / "tools")]
import emu_tmenu as ET  # noqa: E402
from unicorn import UC_HOOK_CODE  # noqa: E402
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2  # noqa: E402

GFX, TBL = 0x200438BC, 0x20043A84
LOAD, KNOB, SEND, WR16, GETP, COMMIT = 0x0804A170, 0x0804A038, 0x08030A10, 0x08031200, 0x08046410, 0x0803FBEC
CLOCK = 0x080408E0
PAIRS = [(12, 0), (8, 0), (6, 0), (4, 0), (3, 0), (2, 0), (3, 1), (1, 0), (3, 2), (1, 1), (3, 3), (1, 2)]   # the stock's (a, b)
SLOT = 6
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

    def load(rate):
        uc.mem_write(TBL + 7 * SLOT, bytes([2, rate, 0x40, 0, 0, 0, 0]))
        call(uc, LOAD, GFX, TBL + 7 * SLOT); call(uc, COMMIT, store())
        return item(7)[0], item(8)[0]

    load(7)
    ok(bytes(item(2)) == b"\x00\x02", f"the second knob goes 0-2: {bytes(item(2)).hex()}")
    ok(bytes(item(1)) == b"\x00\x05", f"the length knob stays 0-5: {bytes(item(1)).hex()}")
    ok(all(load(r) == (5 - r // 2, 1 - r % 2) for r in range(12)), "rates 0-11 show on the knobs as the stock's")
    ok([load(r) for r in range(12, 18)] == [(ln, 2) for ln in range(6)], "rates 12-17 show as 1 bar ... 1/32 with dotted")

    uc.mem_write(ET.ptr(uc, u32(uc, GFX + 0x14), 0), bytes([SLOT]))
    wr = []

    def w16(u, a, n, d):
        wr.append((u.reg_read(UC_ARM_REG_R1), u.reg_read(UC_ARM_REG_R2))); u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))
    uc.hook_add(UC_HOOK_CODE, w16, None, WR16, WR16 + 1)

    def turn(ln, kind):
        load(7)
        for half in (0xC, 0x10):
            uc.mem_write(u32(uc, store() + half) + 4 * 7, bytes([ln]))
        call(uc, KNOB, GFX, 1, kind)
        return uc.mem_read(TBL + 7 * SLOT + 1, 1)[0]
    got = {(ln, k): turn(ln, k) for ln in range(6) for k in range(3)}
    ok([got[(ln, 0)] for ln in range(6)] == [11, 9, 7, 5, 3, 1] and [got[(ln, 1)] for ln in range(6)] == [10, 8, 6, 4, 2, 0],
       f"straight and triplet give the stock's rates: {got}")
    ok([got[(ln, 2)] for ln in range(6)] == [12, 13, 14, 15, 16, 17], "dotted: 12-17")

    vals = {}

    def getp(u, a, n, d):
        u.reg_write(UC_ARM_REG_R0, vals.get(u.reg_read(UC_ARM_REG_R1), 0)); u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))
    uc.hook_add(UC_HOOK_CODE, getp, None, GETP, GETP + 1)

    def sent(rate):
        vals.update({0xF: 1, 0x10: rate}); wr.clear(); call(uc, SEND)
        r1, r2 = wr[-1]
        w = r1 >> 8
        return r2, w >> 12, w & 0xFFF
    ok([sent(r) for r in range(12)] == [(0x8116, a, b) for a, b in PAIRS], "rates 0-11 send the stock's words")
    period = lambda a, b: 2 ** b / a                                                                 # noqa: E731
    dotted = [sent(r) for r in range(12, 18)]
    straight = [PAIRS[11 - 2 * ln] for ln in range(6)]
    ok(all(d[0] == 0x8116 and abs(period(d[1], d[2]) / period(*s) / 1.5 - 1) < 3e-4 for d, s in zip(dotted, straight)),
       f"rates 12-17 send 1.5 times the straight period: {dotted}")

    def beat(reset=0):
        wr.clear(); call(uc, CLOCK, 40, reset)
        return {r2: r1 >> 8 for r1, r2 in wr}
    first = beat(1)
    ok(sorted(first) == [0x8113, 0x8114, 0x8115] and all(v & 0x800000 for v in first.values()), "a play start resets all three")
    marks = [beat() for _ in range(48)]
    gate = [i + 1 for i, m in enumerate(marks) if m[0x8115] & 0x800000]
    other = [i + 1 for i, m in enumerate(marks) if m[0x8113] & 0x800000 or m[0x8114] & 0x800000]
    ok(gate == [24, 48] and not other, f"the Gater's clock restarts at beats 24 and 48 only, the others never: {gate} {other}")
    ok(all(m[0x8113] == m[0x8114] == (m[0x8115] & 0x7FFFFF) == (40 * 0xBA6A + 0x80) >> 8 for m in marks), "the clock word is the stock's")

    print("ALL PASS" if not fails else f"{len(fails)} FAILED")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
