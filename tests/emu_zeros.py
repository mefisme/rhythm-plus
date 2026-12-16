"""zeros.py: the constructor that copied the stock's block of zeros, run from its first copy to after its last one, stock and built, on a
buffer full of 0xA5: the same memory and registers.

    python tests/emu_zeros.py BUILD
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / d) for d in ("modules", "builds", "tests", "remix/tools")]
from emu_playfix import machine  # noqa: E402
from unicorn.arm_const import UC_ARM_REG_PC, UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6  # noqa: E402

FIRST, AFTER, OBJ, N = 0x0803B6C4, 0x0803B6F8, 0x2004D000, 0x2400


def run(image):
    uc = machine(image, (ROOT / "remix/stock/rhythm-ram-frd1-synced.bin").read_bytes())
    uc.mem_write(OBJ, b"\xA5" * N)
    uc.reg_write(UC_ARM_REG_R4, OBJ)
    uc.reg_write(UC_ARM_REG_R5, 0x0805FB00)
    uc.emu_start(FIRST | 1, AFTER, count=200000)
    return bytes(uc.mem_read(OBJ, N)), [uc.reg_read(r) for r in (UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_PC)]


b = sys.argv[1]
old = run((ROOT / "remix/stock/circuitrhythm-firmware-5706-STOCK.bin").read_bytes())
new = run((ROOT / f"firmware/{b}/rhythmplus-{b.upper()}.bin").read_bytes())
ok = old == new and old[0].count(0) == 6448
print("zeros: ALL PASS" if ok else f"FAILED {old[1]} {new[1]} {old[0].count(0)} {new[0].count(0)}")
sys.exit(not ok)
