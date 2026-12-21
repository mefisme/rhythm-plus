"""Unicorn test of Step Mutate notes in the project scale (--mutkey): with a scale each mutated note is a scale note inside the
Range and Direction; Chromatic mutates as the stock.

    python tests/emu_mutkey.py STOCK.bin BUILT.bin RAM.bin
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import emu_stepmut as S  # noqa: E402
from emu_stepmut import ET, NOTE, check, only  # noqa: E402

SC_OFF = ET.MAN["report"]["scales"]["blk_off"]
MASK = {0x0: 0x5AD, 0x9: 0x4A9}             # natural minor, minor pentatonic
ANY_BOTH, UP12, DOWN3, UP3 = 0x00 | 0x00 << 2 | 0x02 << 4, 0x00 | 0x01 << 2 | 0x00 << 4, 0x00 | 0x03 << 2 | 0x01 << 4, 0x00 | 0x03 << 2 | 0x00 << 4


def scale(uc, v): uc.mem_write(S.tail(uc) + SC_OFF, bytes([ord("S"), ord("C"), v, v ^ 0x5A]) if v is not None else b"\xff" * 4)
def in_key(n, v): return MASK[v >> 4] >> ((n - (v & 15)) % 12) & 1


def main():
    uc = ET.setup(open(sys.argv[2], "rb").read(), open(sys.argv[3], "rb").read())
    S.sel(uc, 0)
    rng = range(3, 13)

    def run(v, note, n=3):
        scale(uc, v)
        S.set_rec(uc, 0, only(NOTE, note=note))
        out, inside = [], True
        for _ in range(n):
            p = S.fill(uc, start=3, end=12)
            b0 = S.steps(uc, p)
            S.tap(uc)
            a0 = S.steps(uc, p)
            out += [a0[s][0] for s in rng]
            inside &= all(a0[s] == b0[s] for s in range(32) if s not in rng)
        return out, inside

    notes, inside = run(0x02, ANY_BOTH)
    check("D minor, Any, Both: every note in D minor, low and high", inside and all(in_key(x, 0x02) for x in notes)
          and min(notes) < 40 and max(notes) > 84, sorted(notes))
    notes, _ = run(0x02, UP12)
    check("D minor, 12 up: scale notes 0x31-0x3C, more than one", all(in_key(x, 0x02) and 0x31 <= x <= 0x3C for x in notes)
          and len(set(notes)) > 1, sorted(set(notes)))
    notes, _ = run(0x02, DOWN3)
    check("D minor, 3 down: 0x2D-0x2E only (0x2F is not in the scale)", set(notes) <= {0x2D, 0x2E} and len(set(notes)) == 2, sorted(set(notes)))
    notes, _ = run(0x90, UP3)
    check("C minor pentatonic, 3 up: always Eb (0x33)", set(notes) == {0x33}, sorted(set(notes)))
    notes, _ = run(0x90, DOWN3)
    check("C minor pentatonic, 3 down: always Bb (0x2E)", set(notes) == {0x2E}, sorted(set(notes)))
    notes, _ = run(0xF2, DOWN3)
    check("Chromatic, 3 down: 0x2D-0x2F, as the stock", set(notes) == {0x2D, 0x2E, 0x2F}, sorted(set(notes)))
    notes, _ = run(None, DOWN3)
    check("a project with no scale, 3 down: 0x2D-0x2F", set(notes) == {0x2D, 0x2E, 0x2F}, sorted(set(notes)))
    print("ALL PASS" if not ET.FAILS else f"{len(ET.FAILS)} FAILED")


if __name__ == "__main__":
    main()
