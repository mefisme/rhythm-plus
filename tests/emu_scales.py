"""Note scales test (a build with scales.py): Shift + Note in the expanded Note View opens the page: the root (pads 1-16), the scale (pads 17-32);
the keyboards are rebuilt: one octave a row, root pads lit as the stock lights its Cs; Chromatic is the stock's piano.

    python tests/emu_scales.py STOCK.bin BUILT.bin RAM.bin
"""
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE / "tests")]
from emu_looper import *  # noqa: E402,F403

SC = REP["scales"]
NV0, KB0, KB_SZ, NV_SZ = 0x2004A604, 0x200497C4, 0x1C8, 0x1B4
MINOR = (0, 2, 3, 5, 7, 8, 10, 12)
PENT = (0, 3, 5, 7, 10, 12)
fails = []


def ok(cond, what):
    print(("PASS " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


def kb(uc, t=0): return KB0 + KB_SZ * t
def tab(uc, t=0): return bytes(uc.mem_read(kb(uc, t) + 8, 128))
def links(uc, t=0): return bytes(uc.mem_read(kb(uc, t) + 0x114, 128))
def rows(uc, t=0): return b8(uc, kb(uc, t) + 0x19C)
def blk(uc): return bytes(uc.mem_read(tail(uc) + SC["blk_off"], 4))
def colours(uc, t=0): v = NV0 + NV_SZ * t; return struct.unpack("<128H", uc.mem_read(u32(uc, u32(uc, v + 4)), 256))


OPEN, NOTE, HELD = int(SC["state"], 16) + 4, 9, C.CTRL + 0xA0


def shift_note(U):
    uc = U.uc
    set_shift(uc, 1); out2(uc); call(uc, C.BTN_ENTRY, C.CTRL, NOTE); out2(uc)
    call(uc, C.BTN_RELEASE, C.CTRL, NOTE); set_shift(uc, 0); out2(uc)


def page_pad(U, p): U.pad(p); out2(U.uc)
def is_open(uc): return b8(uc, OPEN) == 1


def row_notes(root, steps, r): return [72 + root + 12 * (5 - r) + i for i in steps] + [0] * (8 - len(steps))


def main():
    fw, ram = (open(a, "rb").read() for a in sys.argv[2:4])
    U = Unit(fw, ram); uc = U.uc
    piano = tab(uc)
    out2(uc)
    ok(tab(uc) == piano and rows(uc) == 2, "no block: every keyboard keeps the stock piano")
    ok(piano[56:64] == bytes([72, 74, 76, 77, 79, 81, 83, 84]), "the stock piano's default bottom row starts on note 72")

    U.mode(1); out2(uc)
    set_shift(uc, 1); U.pad(9); out2(uc); set_shift(uc, 0); out2(uc)
    ok(blk(uc)[2:] in (b"\xff\xff", b"\x00\x00") and not is_open(uc), f"Shift + a pad in the Note View: no page: {blk(uc).hex()}")
    shift_note(U)
    ok(not is_open(uc), "Shift + Note in the Note View: no page")
    U.mode(7); out2(uc)
    shift_note(U)
    ok(is_open(uc) and b8(uc, CONT + 0x264) == 7, "Shift + Note in the expanded Note View opens the page, the view stays")
    ok(not u32(uc, HELD) >> NOTE & 1, "Note is not held after its release")
    page_pad(U, 9)                          # D
    ok(blk(uc) == bytes([ord("S"), ord("C"), 0xF2, 0xF2 ^ 0x5A]), f"pad 10 = root D, Chromatic kept: {blk(uc).hex()}")
    ok(tab(uc) == piano, "Chromatic keeps the stock piano whatever the root")
    page_pad(U, 16)                         # natural minor
    ok(blk(uc)[2] == 0x02, "pad 17 = natural minor, root D kept")
    t = tab(uc)
    ok(rows(uc) == 1 and all(list(t[8 * r:8 * r + 8]) == [n if 25 <= n <= 108 else 0 for n in row_notes(2, MINOR, r)] for r in range(16)),
       "minor: each row one octave, D at row 5's first pad")
    ln = links(uc)
    ok(ln[8 * 5 + 7] == 8 * 4 and ln[8 * 4] == 8 * 5 + 7 and ln[8 * 5 + 1] == 0xFF, "the octave root is linked with the root of the row above")
    ok(all(ln[i] != 0xFF for r in range(16) for i in (8 * r, 8 * r + 7) if t[i]), "every root pad is linked")
    c = colours(uc)
    ok(c[40] != c[41] and c[40] == c[47] and c[41] == c[42], f"root pads light as the stock's Cs: {c[40]:#x} {c[41]:#x}")
    plain = [vt for vt in range(8) if not b8(uc, ptr(uc, u32(uc, kb(uc, vt) + 0x198), 12))]
    ok(len(plain) > 1 and all(tab(uc, vt) == t for vt in plain), f"every track not in Slice mode is rebuilt: {plain}")

    o = out2(uc)
    ok(o[9] != 0 and o[9] == max(o[:16]) and o[0] == 0 and o[16] != o[17] and o[16] == max(o[16:32]),
       "the open page: the root and the scale light brightest, pad 1 is dark")
    ok(o[10] > o[1] and o[11] > o[4] and o[8] == o[10], "keys in the scale (E, F, C) light brighter than keys not in it (C#, F#)")
    shift_note(U)
    if REP.get("arp"):                      # the arpeggiator's page comes next
        ok(b8(uc, OPEN) == 2, "Shift + Note again: the arpeggiator's page"); shift_note(U)
    o2 = out2(uc)
    ok(not is_open(uc) and (o2[9] != o[9] or o2[16] != o[16]), "Shift + Note again closes the page")
    ok(o[32 + NOTE] != o2[32 + NOTE] and o[32 + NOTE] >> 16 > o[32 + NOTE] >> 8 & 255, f"the Note button is pink on the page: {o[32 + NOTE]:#x}")

    U.mode(1); out2(uc)
    U.log.clear(); U.pad(24); unpad(uc, 24)
    ok(getattr(U, "pitch", None) == (74 - 72) << 16, f"pad 25 plays D: {getattr(U, 'pitch', 0):#x}")
    U.pad(31); unpad(uc, 31)
    ok(U.pitch == (86 - 72) << 16, "pad 32 plays the octave's D")
    ok(blk(uc)[2] == 0x02, "the closed page: pads play, the scale stays")

    U.mode(7); out2(uc); shift_note(U)
    page_pad(U, 25)                         # minor pentatonic
    ok(all(list(tab(uc)[8 * r:8 * r + 8]) == [n if 25 <= n <= 108 else 0 for n in row_notes(2, PENT, r)] for r in range(16)),
       "minor pentatonic: 6 pads a row, the last 2 empty")
    ok(links(uc)[8 * 5 + 5] == 8 * 4, "pentatonic: the octave root is pad 6")

    page_pad(U, 31)
    ok(blk(uc)[2] == 0xF2 and rows(uc) == 2, "pad 32 = Chromatic")
    page_pad(U, 8)
    ok(tab(uc) == piano, "Chromatic on C = the stock piano")
    U.mode(1); out2(uc)
    ok(not is_open(uc), "the page closes when the expanded Note View closes")
    U.mode(7); out2(uc)
    ok(not is_open(uc), "and stays closed when it comes back")

    U.mode(0); out2(uc)
    shift_note(U)
    ok(not is_open(uc), "Shift + Note in another view: no page")
    set_shift(uc, 1); U.pad(16); out2(uc); set_shift(uc, 0); out2(uc)
    ok(blk(uc)[2] == 0xF0, "Shift + pad in another view: no change")

    U.mode(1); out2(uc)
    uc.mem_write(tail(uc) + SC["blk_off"], bytes([ord("S"), ord("C"), 0x05, 0x05 ^ 0x5A])); out2(uc)
    ok(tab(uc)[40:48] == bytes([77, 79, 80, 82, 84, 85, 87, 89]), "a project's block (minor on F) rebuilds the keyboards on the next frame")
    uc.mem_write(tail(uc) + SC["blk_off"], b"\xff\xff\xff\xff"); out2(uc)
    ok(tab(uc) == piano, "a project with no block: the stock piano")

    print("ALL PASS" if not fails else f"{len(fails)} FAILED")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
