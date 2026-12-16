"""The stock's block of zeros becomes free flash (MIT; Rhythm Plus). One constructor copies it over its buffers with three calls of the
stock's memory copy; a small fill writes the same zeros instead."""
import struct

import core0
import rhbuild
from thumb import bl, h

ZEROS = (0x0805FB00, 0x08061430)
PTR = 0x0803B7E8                                            # the constructor's literal, the only pointer into the block
MEMCPY = 0x08022CF0
CALLS = (0x0803B6D2, 0x0803B6E2, 0x0803B6F4)                # (to, from, bytes)
FILL = h(0x2300) + h(0x3A01) + h(0x5483) + h(0xD1FC) + h(0x4770)        # movs r3, #0; 1: subs r2, #1; strb r3, [r0, r2]; bne 1b; bx lr


def free(b):
    """-> (start, end) of the free flash"""
    lo, hi = ZEROS
    o, e = lo - rhbuild.BASE, hi - rhbuild.BASE
    assert not any(b.img[o:e]) and struct.unpack_from("<I", b.img, PTR - rhbuild.BASE)[0] == lo
    dsp = range(core0.BLK0 - rhbuild.BASE, core0.BLK0 - rhbuild.BASE + 6 + 3 * core0.N0)       # core 0's program: no addresses
    users = [i for i in range(0, len(b.stock) - 3, 4) if i not in dsp and lo <= struct.unpack_from("<I", b.stock, i)[0] < hi]
    assert users == [PTR - rhbuild.BASE], [hex(rhbuild.BASE + i) for i in users]
    b.img[o:e] = FILL + bytes([0xFF]) * (hi - lo - len(FILL))
    b.patched.append((o, hi - lo))
    for at in CALLS:
        b.hook(at, f"bl #{MEMCPY:#x}", bl(at, lo))
    at = (lo + len(FILL) + 3) & ~3
    b.report["zeros"] = dict(start=hex(at), end=hex(hi), fill=hex(lo), freed=hi - at)
    return at, hi
