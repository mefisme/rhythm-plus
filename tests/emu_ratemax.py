"""Rate limits test (a build with --ratemax): a Grid FX pad's rate goes through the stock's FX setter, which cuts it at the
setting's limit; the dotted rates (Beat Repeat 9-11, Gater 12-17) must come through, and one past them is still cut.

    python tests/emu_ratemax.py STOCK.bin BUILT.bin RAM.bin
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE / "tests"), str(HERE / "modules"), str(HERE / "remix" / "tools")]
import emu_tmenu as ET  # noqa: E402
from unicorn import UC_HOOK_CODE  # noqa: E402
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2  # noqa: E402

SETTER, SET_OBJ, GETP = 0x08031A38, 0x20010E10, 0x08046410
BR_ON, BR_RATE, GATER_ON, GATER_RATE = 0xA, 0xB, 0xF, 0x10
BR_SEND, GATER_SEND, WR16 = 0x08030988, 0x08030A10, 0x08031200
fails = []


def ok(cond, what):
    print(("PASS " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


def main():
    uc = ET.setup(*(open(a, "rb").read() for a in sys.argv[2:4]))

    def through(item, v):
        ET.call(uc, SETTER, SET_OBJ, 0x20, item, v)
        ET.call(uc, GETP, 0x20, item)
        return uc.reg_read(UC_ARM_REG_R0)
    br = [through(BR_RATE, v) for v in range(13)]
    ok(br[:12] == list(range(12)), f"Beat Repeat rates 0-11 come through: {br[:12]}")
    ok(br[12] == 11, "Beat Repeat 12 is cut to 11")
    gate = [through(GATER_RATE, v) for v in range(19)]
    ok(gate[:18] == list(range(18)), f"Gater rates 0-17 come through: {gate[:18]}")
    ok(gate[18] == 17, "Gater 18 is cut to 17")

    wr = []

    def w16(u, a, n, d):
        wr.append((u.reg_read(UC_ARM_REG_R1) >> 8, u.reg_read(UC_ARM_REG_R2))); u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))
    uc.hook_add(UC_HOOK_CODE, w16, None, WR16, WR16 + 1)

    def sent(on, item, v, send):
        through(on, 1); through(item, v); wr.clear(); ET.call(uc, send)
        return wr[-1]
    w, at = sent(GATER_ON, GATER_RATE, 14, GATER_SEND)
    ok(at == 0x8116 and (w >> 12, w & 0xFFF) == (1365, 11), f"Gater 1/4D reaches the DSP as (1365, 11): {w >> 12}, {w & 0xFFF}")
    w, at = sent(BR_ON, BR_RATE, 11, BR_SEND)
    ok(at == 0xD4 and (w & 0xFF) == 12, f"Beat Repeat 1/8D reaches the DSP as sync index 11 (36 ticks): {(w & 0xFF) - 1}")
    print("ALL PASS" if not fails else f"{len(fails)} FAILED")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
