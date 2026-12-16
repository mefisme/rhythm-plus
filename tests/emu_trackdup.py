"""Unicorn test of duplicate track (trackdup.c, undo.c) through the controller's real button, pad, knob and light entries:
Duplicate held + track A, then track B twice = all of A on B, nothing else changed.

    python tests/emu_trackdup.py STOCK.bin BUILT.bin RAM.bin
"""
import random
import struct
import sys

import emu_undo as UN  # noqa: E402  (sets RH_BUILD from the arguments)
from emu_undo import CLEAR, CODES, DUP, GREEN, PAT_SZ, RED, SHIFT, SP0, STACK_LIMIT, ET, SM, T, C, b8, call, check, down, load, out2, pad, ptr, sel, set_shift, tick, u32, undo, unpad, up, view  # noqa: E402
from unicorn import UC_HOOK_BLOCK, UC_HOOK_CODE  # noqa: E402
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_SP  # noqa: E402

REP = ET.MAN["report"]
COPY = int(REP["trackdup"]["labels"]["c_td_copy"], 16)
KERNEL, GSTATE = REP["granular"]["arm_kernel"]["labels"], int(REP["granular"]["bridge"]["slot"], 16)
STORAGE, ST = int(REP["storageshadow"]["slot"], 16), REP["stretch"]["arm"]
GS_LEN, BUF, GET, SET, PLAYERS, VIEWS = 423, SM.FRAME + 0x400, 0x08046410, 0x08031A38, 0x200470D4, T.CONT + 0x1C4
# the settings block's rows: (offset, bytes a track); bits: (offset, one bit a track)
ROWS = ((8, 8), (80, 1), (88, 7), (144, 1), (152, 8), (224, 8), (288, 6), (336, 6), (385, 2), (406, 2))
BITS = (384, 401, 422)


def r0(uc, *a): call(uc, *a); return uc.reg_read(UC_ARM_REG_R0)
def tail(uc): return r0(uc, int(REP["rhrec"]["labels"]["c_rrt"], 16))
def samp(uc, t): return ptr(uc, u32(uc, PLAYERS + 0x190 * t + 0x60), 0)
def pats(uc, t): return u32(uc, u32(uc, 0x2003D380 + 4 * t) + 4)
def midi_ports(uc):
    """the MIDI Out jack and USB take every byte at once: the stock's two flush routines empty their queues"""
    def flush(q):
        def f(u, a, n, d):
            at = u32(u, u.reg_read(UC_ARM_REG_R0) + q); u.mem_write(at, bytes(4 if q == 16 else 2)); u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))
        return f
    for at, q in ((0x080402B4, 16), (0x080402FC, 16), (0x0802B498, 24)):
        uc.hook_add(UC_HOOK_CODE, flush(q), None, at, at + 1)


def ready(uc, on=True):
    """the Plus settings file's state: 2 = loaded"""
    uc.mem_write(0x1440, struct.pack("<4I", 0x31464F53, u32(uc, 0x2003C0CC), 0, 2 if on else 3)); uc.mem_write(STORAGE + 88, b"\1\0\0\0")


def gs(uc):
    uc.mem_write(BUF, bytes(GS_LEN))
    assert r0(uc, KERNEL["c_gr_runtime_settings_store"], GSTATE, BUF) == 1
    return bytes(uc.mem_read(BUF, GS_LEN))


def everything(uc, t):
    """all that a track has: (25 parameters, sample, pitch cache, knob stores, stretch, Grid FX send, patterns)"""
    tl, v = tail(uc), u32(uc, VIEWS + 4 * t)
    return dict(params=[r0(uc, GET, 16 + t, i) & 255 for i in range(25)], sample=b8(uc, samp(uc, t)),
                pitch=(b8(uc, v + 0x4E), b8(uc, u32(uc, v + 0x64))), knobs=[ET.kval(uc, t, k) for k in range(8)],
                stretch=bytes(uc.mem_read(tl + ST["blk_off"] + 4 + 3 * t, 3)), send=b8(uc, tl + 504 + 4 + t) & 127,
                scan=bytes(uc.mem_read(int(ST["slot"], 16) + 36 + 2 * t, 2)), prev=bytes(uc.mem_read(int(ST["slot"], 16) + 52 + 2 * t, 2)),
                patterns=bytes(uc.mem_read(pats(uc, t), 8 * PAT_SZ)))


def block_ok(uc):
    tl = tail(uc); a, b = bytes(uc.mem_read(tl + ST["blk_off"], 28)), bytes(uc.mem_read(tl + 504, 26))
    return a[:2] == b"ST" and a[2] == sum(a[4:]) & 255 ^ 0x5A, b[:2] == b"GX" and b[2] == sum(b[4:]) & 255 ^ 0x5C


def fill(uc, seed):
    """every track has its own sound, sample, Granular, stretch, send and patterns"""
    r = random.Random(seed); pn = [b8(uc, ptr(uc, u32(uc, UN.obj(uc, t) + 0x28), 0)) for t in range(8)]
    g = bytearray(GS_LEN); g[:4] = b"GS\x0c\x08"
    for i in (*range(8, 72), *range(80, 144), *range(336, 384), *range(385, 401), *range(406, 422)):
        g[i] = r.randrange(128)
    for t in range(8):
        g[72 + t] = r.choice((0, 1, 2 | 32)) | r.choice((0, 8)) | r.choice((0, 128)); g[144 + t] = r.randrange(5) << 1 | r.randrange(2) | r.choice((0, 16))
        g[152 + 8 * t:160 + 8 * t] = bytes(r.choice((0, d)) for d in r.sample(range(1, 32), 8))
        g[216 + t] = r.randrange(4); g[288 + 6 * t:294 + 6 * t] = bytes([*(r.randrange(128) for _ in range(5)), r.randrange(2)])
    g[224:288] = bytes(r.randrange(16) for _ in range(64)); g[384] = r.randrange(256); g[401] = r.randrange(256); g[422] = r.randrange(256)
    g[402:406] = bytes(r.randrange(256) for _ in range(4))
    uc.mem_write(BUF, bytes(g)); g[4:8] = struct.pack("<I", __import__("zlib").crc32(bytes(g[8:423])))
    uc.mem_write(BUF, bytes(g))
    assert r0(uc, KERNEL["c_gr_runtime_settings_valid"], BUF) == 1, "the fixture's settings block"
    assert r0(uc, KERNEL["c_gr_runtime_settings_load"], GSTATE, BUF) == 1
    ready(uc)
    s = bytearray(b"ST\0\1" + bytes(r.choice((0, 0x80, 0x83, 0x0B, 0xA8 | 2)) if i % 3 == 0 else r.randrange(256) for i in range(24))); s[2] = sum(s[4:]) & 255 ^ 0x5A
    x = bytearray(b"GX\0\3" + bytes(r.randrange(256) for _ in range(8)) + b"\xff" + bytes(r.randrange(128) for _ in range(13))); x[2] = sum(x[4:]) & 255 ^ 0x5C
    tl = tail(uc); uc.mem_write(tl + ST["blk_off"], bytes(s)); uc.mem_write(tl + 504, bytes(x))
    uc.mem_write(int(ST["slot"], 16) + 36, bytes(r.randrange(256) for _ in range(32)))
    for t in range(8):
        for i in range(1, 25):
            v = r.randrange(8) if i == 20 else r.randrange(2) if i < 6 else r.randrange(125) if i == 6 else r.randrange(128)
            call(uc, SET, 0x20010E10, 16 + t, i, v); call(uc, int(REP["pageclear"]["labels"]["c_pcsync"], 16), t, i, v)
        uc.mem_write(samp(uc, t), bytes([r.randrange(64)])); uc.mem_write(u32(uc, u32(uc, VIEWS + 4 * t) + 0x64), bytes([r.randrange(4)]))
        for p in range(8):
            uc.mem_write(ptr(uc, u32(uc, UN.obj(uc, t) + 0x28), 0), bytes([p])); UN.rich(uc, t, r.random(), r.random() * 0.4, r.randrange(4))
        uc.mem_write(ptr(uc, u32(uc, UN.obj(uc, t) + 0x28), 0), bytes([pn[t]])); call(uc, UN.RELOAD, UN.obj(uc, t))


def selected(uc): return b8(uc, ptr(uc, u32(uc, T.CONT + 0x25C), 0))
def tap(uc, i): down(uc, i); o = out2(uc); up(uc, i); tick(uc, 60); return o
def hold(uc): down(uc, DUP); out2(uc)
def let_go(uc): up(uc, DUP); out2(uc); tick(uc, 400)
def dup_green(uc): return UN.lamp(uc, 0x1E if UN.U.get("dup_green") else GREEN)
def hue(c): return "green" if c >> 8 & 255 > (c >> 16 & 255) else "red" if c >> 16 & 255 > (c >> 8 & 255) else "none"


def expected_gs(before, a, b):
    g = bytearray(before)
    for o, n in ROWS:
        g[o + b * n:o + (b + 1) * n] = g[o + a * n:o + (a + 1) * n]
    for o in BITS:
        g[o] = g[o] & ~(1 << b) | (g[o] >> a & 1) << b
    g[72 + b] = g[72 + a]; g[216 + b] = 0
    fine = lambda t: before[402 + t // 2] >> 4 * (t & 1) & 15  # noqa: E731
    g[402 + b // 2] = g[402 + b // 2] & ~(15 << 4 * (b & 1)) | fine(a) << 4 * (b & 1)
    g[4:8] = struct.pack("<I", __import__("zlib").crc32(bytes(g[8:423])))
    return bytes(g)


def main():
    fw, ram = open(sys.argv[2], "rb").read(), open(sys.argv[3], "rb").read()
    uc = ET.setup(fw, ram); midi_ports(uc); uc.mem_write(int(UN.U["state"], 16), b"\xa7" * UN.U["state_len"]); load(uc)
    uc.mem_write(T.CONT + 0x264, b"\x00"); sel(uc, 5); fill(uc, 1)
    low = [SP0]
    uc.hook_add(UC_HOOK_BLOCK, lambda u, a, n, d: low.__setitem__(0, min(low[0], u.reg_read(UC_ARM_REG_SP))))
    snapshot = lambda: ([everything(uc, t) for t in range(8)], gs(uc))  # noqa: E731

    for a, b, seed in ((2, 6, 1), (7, 0, 2), (0, 1, 3)):
        if seed > 1:
            uc.mem_write(GSTATE, bytes(0x1D5)); load(uc); fill(uc, seed)
        was, g0 = snapshot()
        check(f"track {a + 1} to {b + 1}: the two tracks differ in each part", all(was[a][k] != was[b][k] for k in ("params", "sample", "knobs", "send", "patterns")))
        hold(uc); o = tap(uc, a)
        check("the first track pulses green and is selected", hue(o[32 + a]) == "green" and selected(uc) == a, hex(o[32 + a]))
        o = tap(uc, b)
        check("the second track pulses red, the first stays green", hue(o[32 + b]) == "red" and hue(o[32 + a]) == "green" and selected(uc) == b, (hex(o[32 + a]), hex(o[32 + b])))
        check("nothing has changed yet", snapshot() == (was, g0))
        down(uc, b); seq = []
        for _ in range(7):
            seq.append(out2(uc)[32 + b]); tick(uc, 64)
        up(uc, b); now, g1 = snapshot()
        check("the second press: three green flashes", seq[:6] == [dup_green(uc), 0] * 3, [hex(x) for x in seq])
        bad = [k for k in was[a] if now[b][k] != was[a][k]]
        check("the 25 parameters, the sample, pitch, knobs, stretch, the Grid FX send and the 8 patterns with automation are the same", not bad, [(k, was[a][k], now[b][k]) for k in bad if k != "patterns"] or bad)
        check("Granular, Filter, Pitch, Extras and the lane choices are the same", g1 == expected_gs(g0, a, b), [i for i in range(GS_LEN) if g1[i] != expected_gs(g0, a, b)[i]])
        check("the other seven tracks did not change", all(now[t] == was[t] for t in range(8) if t != b), [t for t in range(8) if t != b and now[t] != was[t]])
        check("the saved blocks have good check bytes", block_ok(uc) == (True, True), block_ok(uc))
        check("the edit stores show the copied pattern", UN.raw(uc, b) == UN.raw(uc, a) or b8(uc, ptr(uc, u32(uc, UN.obj(uc, a) + 0x28), 0)) != b8(uc, ptr(uc, u32(uc, UN.obj(uc, b) + 0x28), 0)))
        let_go(uc)
        check("Duplicate let go: no green or red light stays", out2(uc)[32 + a] != dup_green(uc))
        p = b8(uc, ptr(uc, u32(uc, UN.obj(uc, b) + 0x28), 0)); undo(uc)
        back = UN.raw(uc, b) == was[b]["patterns"][p * PAT_SZ:(p + 1) * PAT_SZ]
        undo(uc, redo=True)
        check("undo brings back the shown pattern of the replaced track, redo the copy", back and UN.raw(uc, b) == was[a]["patterns"][p * PAT_SZ:(p + 1) * PAT_SZ], (back, UN.copies(uc)))

    # ---- the stock's dimmed lights
    if UN.U.get("dup_green"):
        dims = ptr(uc, u32(uc, C.CTRL + 0x88), 2); d0 = u32(uc, dims); got = []
        for d in (d0 & ~0x400, d0 | 0x400):
            uc.mem_write(dims, struct.pack("<I", d)); hold(uc); g = tap(uc, 2)[34]; r = tap(uc, 6)[38]
            down(uc, 6); f = out2(uc)[38]; up(uc, 6); let_go(uc); got.append((g, r, f))
        uc.mem_write(dims, struct.pack("<I", d0)); (g, r, f), (gd, rd, fd) = got
        check("pure green and red, and at the stock's dimmed level when the lights are dimmed",
              not g & 0xFF00FF and not r & 0xFFFF and f == 0xFF00 and fd == 0xFF * 141 // 256 << 8 and gd < g and rd < r and not gd & 0xFF00FF, [[hex(x) for x in y] for y in got])

    # ---- one source, more than one target; what ends the gesture
    a = 3
    hold(uc); tap(uc, a); tap(uc, 4); tap(uc, 4); tap(uc, 5); tap(uc, 5); let_go(uc)
    s = [everything(uc, t) for t in (3, 4, 5)]
    check("one hold: track 4 on tracks 5 and 6", s[0] == s[1] == s[2])
    was = snapshot()
    ends = dict(letting_go=lambda: (let_go(uc), hold(uc)), the_source_again=lambda: tap(uc, a), another_track=lambda: tap(uc, 7),
                a_pad=lambda: (pad(uc, 20), unpad(uc, 20)), a_knob=lambda: call(uc, T.KN_ENTRY, C.CTRL, 3, 0), another_button=lambda: (UN.btn(uc, 9), UN.rel(uc, 9), view(uc, T.CONT), uc.mem_write(T.CONT + 0x264, b"\0")))
    for name, f in ends.items():
        hold(uc); tap(uc, a); tap(uc, 1); f(); was = snapshot(); tap(uc, 1); let_go(uc)      # a sample pad also selects a sample
        now = snapshot()
        check(f"{name.replace('_', ' ')} between the two presses: track 2 is not replaced", now == was, [(t, k) for t in range(8) for k in now[0][t] if now[0][t][k] != was[0][t][k]] or "Granular")
        uc.mem_write(T.CONT + 0x264, b"\x00")
    was = snapshot()
    for name, btn in (("Clear", CLEAR), ("Shift", SHIFT)):
        hold(uc); tap(uc, a); tap(uc, 1)
        set_shift(uc, True) if btn == SHIFT else SM.held(uc, CLEAR, True)
        call(uc, UN.LB["c_un_btn"], C.CTRL, 1)
        set_shift(uc, False); SM.held(uc, CLEAR, False); let_go(uc)
        check(f"{name} held too: no copy", snapshot() == was)
    uc.mem_write(T.CONT + 0x264, b"\x08"); hold(uc); o = tap(uc, a); tap(uc, 1); tap(uc, 1); let_go(uc); uc.mem_write(T.CONT + 0x264, b"\x00")
    check("Side Chain: no track copy", snapshot() == was)

    # ---- the stock's step copy to another track
    for t in (0, 1):
        UN.put(uc, t, bytes([0, 6, 0, 0, 7, 255, 0, 0] * 2 + [60, 9, 1, 90, 5, 255, 0, 0] * (1 - t) + [0, 6, 0, 0, 7, 255, 0, 0] * (29 + t) + [15, 0, 3, 0] + [0] * 36 + [255] * (PAT_SZ - 0x128)))
    sel(uc, 0)
    one = UN.raw(uc, 0)[16:22]
    hold(uc); pad(uc, 2); unpad(uc, 2); tap(uc, 1); pad(uc, 9); unpad(uc, 9); tap(uc, 1); tap(uc, 1); let_go(uc)
    z = UN.raw(uc, 1)
    check("a step chosen first: Duplicate copies that step to another track, and no track", one[2] and z[72:78] == one and not z[18], (one.hex(), z[72:78].hex()))

    # ---- refusals
    tl = tail(uc); x = bytearray(uc.mem_read(tl + 504, 26)); x[12] = 4; x[2] = sum(x[4:]) & 255 ^ 0x5C; uc.mem_write(tl + 504, bytes(x)); was = snapshot()
    hold(uc); tap(uc, 4); tap(uc, 6); tap(uc, 6); let_go(uc); hold(uc); tap(uc, 2); tap(uc, 4); tap(uc, 4); let_go(uc)
    check("the Grid FX track is not copied and not replaced", snapshot() == was)
    x[12] = 255; x[2] = sum(x[4:]) & 255 ^ 0x5C; uc.mem_write(tl + 504, bytes(x)); was = snapshot(); ready(uc, False)
    hold(uc); tap(uc, 2); tap(uc, 6); down(uc, 6); lit = out2(uc)[38]; up(uc, 6); let_go(uc); ready(uc)
    check("the Plus settings are not loaded yet: a red flash, nothing changed", lit == UN.lamp(uc, RED) and snapshot() == was, hex(lit))

    # ---- the cost, also with all 8 replaced patterns full
    n = [0]
    for name in ("as here", "the replaced patterns full"):
        load(uc); fill(uc, 9)
        if name != "as here":
            uc.mem_write(pats(uc, 5), bytes(random.Random(p_).randrange(64) for p_ in range(8 * PAT_SZ)))
        n[0] = 0; h = uc.hook_add(UC_HOOK_CODE, lambda u, a_, size, d: n.__setitem__(0, n[0] + 1)); ok = r0(uc, COPY, 2, 5); uc.hook_del(h)
        print(f"     a copy, {name}: {n[0]} instructions, undo copies kept: {len(UN.copies(uc))}")
    print(f"     stack {SP0 - low[0]} B")
    check("the stack stays under its limit", ok == 1 and SP0 - low[0] <= STACK_LIMIT, SP0 - low[0])
    print("ALL PASS" if not ET.FAILS else f"{len(ET.FAILS)} FAILED")


if __name__ == "__main__":
    main()
    sys.exit(bool(ET.FAILS))
