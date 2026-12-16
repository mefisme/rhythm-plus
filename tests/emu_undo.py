"""Unicorn test of undo (undo.c) through the controller's real button, pad, knob and light entries: Clear + Duplicate takes back
each Step Mutate, quantize, Clear, copy, pattern clear / paste and recording; Clear + Shift + Duplicate goes forward again.

    python tests/emu_undo.py STOCK.bin BUILT.bin RAM.bin
"""
import random
import struct
import sys

import emu_stepmut as SM  # noqa: E402  (sets RH_BUILD from the arguments)
from emu_stepmut import C, ET, PAT_SZ, T, b8, btn, check, held, obj, out, pad, pat, rel, sel, tick, u32, unpad, view  # noqa: E402
from emu_playfix import STACK  # noqa: E402
from emu_tmenu import call, ptr  # noqa: E402
from unicorn import UC_HOOK_BLOCK, UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE  # noqa: E402
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_SP  # noqa: E402

U = ET.MAN["report"]["undo"]
LB = {k: int(v, 16) for k, v in U["labels"].items()}
PREV = {k: int(v, 16) for k, v in U["prev"].items()}
GLB = {k: int(v, 16) for k, v in ET.MAN["report"]["gfxmix"]["labels"].items()}
STATE, BKP, BKP_END = int(U["state"], 16), 0x40024000, 0x40025000
HAND = U.get("hand", False)                           # changes by hand have their own undo
K_HAND = 8 if HAND else 0
RCC, PWR, CODES = 0x40023830, 0x40007000, 0x20003974
TRANSPORT, RELOAD, DISPATCH_END = 0x200122B0, 0x08048932, 0x0803686C
CLEAR, DUP, SHIFT, REC = 23, 24, 27, 16
GREEN, RED = 0x7D, 0x55
SP0, STACK_LIMIT = STACK + 0xF0000, 1280              # the UI task's stack is 2 048 B (emu_stackdepth.py)


def lamp(uc, code):
    """a flash: the palette colour, from A346 at the stock's dimmed level when the lights are dimmed"""
    v = u32(uc, CODES + 4 * code)
    if U.get("dup_green") and u32(uc, ptr(uc, u32(uc, C.CTRL + 0x88), 2)) & 0x400:
        v = sum((v >> s & 255) * 141 >> 8 << s for s in (0, 8, 16))
    return v


def used(uc): return u32(uc, STATE)
def copies(uc):
    """[(key, length)], oldest first"""
    r, o = [], BKP
    while o < used(uc):
        w = u32(uc, o)
        r.append((w >> 16 & 0xFF & ~K_HAND, w & 0xFFFF))
        assert w & 0xFFFF and not w & 3, hex(w)
        o += w & 0xFFFF
    assert o == used(uc) <= BKP_END, hex(o)
    return r


def raw(uc, t): return bytes(uc.mem_read(pat(uc, t), PAT_SZ))
def put(uc, t, data): uc.mem_write(pat(uc, t), data); call(uc, RELOAD, obj(uc, t))
def set_shift(uc, on): held(uc, SHIFT, on); uc.mem_write(ptr(uc, u32(uc, C.CTRL + 0xC), 0), bytes([on]))
def down(uc, i): btn(uc, i); held(uc, i, True)
def up(uc, i): held(uc, i, False); rel(uc, i)


def undo(uc, redo=False):
    """Clear held, (Shift,) Duplicate tapped, with light frames between"""
    down(uc, CLEAR); out2(uc)
    if redo:
        set_shift(uc, True); out2(uc)
    btn(uc, DUP); out2(uc); tick(uc, 60); rel(uc, DUP); out2(uc)
    if redo:
        set_shift(uc, False)
    up(uc, CLEAR); tick(uc, 400)


def out2(uc):
    """a light frame through every module's output stage"""
    uc.mem_write(SM.FRAME, bytes(140)); uc.mem_write(SM.OUT, bytes(69 * 4))
    call(uc, LB["c_us_out"], C.CTRL, SM.OUT, SM.FRAME)
    return struct.unpack("<69I", uc.mem_read(SM.OUT, 69 * 4))


def clear_steps(uc, pads):
    down(uc, CLEAR); out2(uc)
    for p in pads:
        pad(uc, p); out2(uc); unpad(uc, p)
    up(uc, CLEAR); tick(uc, 60)


def load(uc):
    """the stock's end of "apply the record": ours first, then what was there (not run here)"""
    h = uc.hook_add(UC_HOOK_CODE, lambda u, a, n, d: u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR)), None, PREV["load"], PREV["load"] + 1)
    call(uc, LB["c_us_load"], 1, 2, 3, 4)
    uc.hook_del(h)


def stock_call(uc, at, *regs):
    """the stock's call at `at` in the track engine's dispatcher, stopped where the dispatcher ends"""
    lr = []
    h1 = uc.hook_add(UC_HOOK_CODE, lambda u, a, n, d: lr.append(u.reg_read(UC_ARM_REG_LR)), None, at, at + 1)
    h2 = uc.hook_add(UC_HOOK_CODE, lambda u, a, n, d: u.reg_write(UC_ARM_REG_PC, lr[0]), None, DISPATCH_END, DISPATCH_END + 1)
    call(uc, at, *regs)
    uc.hook_del(h1); uc.hook_del(h2)


def rich(uc, t, seed, dense=0.3, lanes=4):
    """a pattern with notes, flips, rolls, chances, automation on some lanes and its own length, speed and order"""
    r = random.Random(seed)
    b = bytearray(bytes([0, 6, 0, 0, 7, 0xFF, 0, 0]) * 32 + b"\xff" * (PAT_SZ - 256))
    b[0x100:0x128] = bytes([31, 0, 3, 0]) + bytes(36)
    for s in range(32):
        if r.random() < dense:
            b[8 * s:8 * s + 6] = bytes([r.randrange(25, 109), r.randrange(1, 97), r.randrange(1, 64), r.randrange(1, 128), r.randrange(8), r.choice([0xFF, r.randrange(64)])])
    for ln in r.sample(range(12), lanes):
        for s in range(32):
            b[0x128 + 0xC0 * ln + 6 * s] = r.randrange(128)
    put(uc, t, bytes(b))
    return raw(uc, t)


def fx_test(fw, ram):
    """a Grid FX track: the steps' effects are outside the pattern, in a list of sets that other steps share"""
    import emu_gfxmix as GX
    uc = ET.setup(fw, ram); load(uc)
    t = 2
    view(uc, T.CONT); uc.mem_write(T.CONT + 0x264, b"\x09"); sel(uc, t)
    held(uc, CLEAR, True); pad(uc, 7); unpad(uc, 7); held(uc, CLEAR, False); pad(uc, 7); unpad(uc, 7)
    uc.mem_write(T.CONT + 0x264, b"\x00")
    pn = b8(uc, ptr(uc, u32(uc, obj(uc, t) + 0x28), 0)) & 7
    model = {((pn + 1 + k // 32) % 8, k % 32): 1 << 16 | k << 1 for k in range(44)}
    mine = {0: 1 << 3, 7: 1 << 5 | 1 << 9 | 3 << 16, 16: 1 << 9, 31: 1 << 4 | 1 << 8, 9: 1 << 2 | 1 << 7 | 1 << 16}
    model.update({(pn, s): v for s, v in mine.items()})
    p = SM.fill(uc, t, end=31)
    uc.mem_write(p + 0x128, b"\xff" * 0xC0 * 11)            # one automated knob: four copies fit
    pats = u32(uc, obj(uc, t) + 4)
    for n, st in model:
        if n != pn:
            uc.mem_write(pats + PAT_SZ * n + 8 * st + 2, b"\x01\x60")
    GX.pk_encode(uc, t, model)
    uc.mem_write(GX.TBL, bytes([0xFF]) * (7 * 16))
    for k in range(7):
        uc.mem_write(GX.TBL + 7 * k, bytes([k, 0x33, 0, 0, 0, 0, 0]))
    low = [SP0]
    # the stack pointer at each block: a write hook here breaks the emulator's conditional stores
    uc.hook_add(UC_HOOK_BLOCK, lambda u, a, n, d: low.__setitem__(0, min(low[0], u.reg_read(UC_ARM_REG_SP))))
    codes = lambda: [GX.pk_read(uc, pn, s) for s in range(32)]  # noqa: E731
    steps0, fx0 = raw(uc, t), codes()
    check("Grid FX track: the fixture's effects", fx0 == [mine.get(s, 0) for s in range(32)], fx0)
    SM.set_rec(uc, t, SM.only(SM.SAMPLE, SM.MOVE, sample=16))
    seen = [(steps0, fx0)]
    for _ in range(3):
        SM.tap(uc, t); out2(uc)
        seen.append((raw(uc, t), codes()))
    check("Grid FX track: each mutate changes effects", all(seen[i][1] != seen[i + 1][1] for i in range(3)))
    for i in (2, 1, 0):
        undo(uc); out2(uc)
        check(f"Grid FX track: undo {3 - i}: steps and effects, also after the next frames", (raw(uc, t), codes()) == seen[i],
              [(s, hex(a), hex(b)) for s, (a, b) in enumerate(zip(codes(), seen[i][1])) if a != b])
    for i in (1, 2, 3):
        undo(uc, redo=True); out2(uc)
        check(f"Grid FX track: redo {i}", (raw(uc, t), codes()) == seen[i])
    check("Grid FX track: the other patterns' effects stay", all(GX.pk_read(uc, n, s) == v for (n, s), v in model.items() if n != pn))
    check(f"the stack stays under {STACK_LIMIT} B", SP0 - low[0] <= STACK_LIMIT, SP0 - low[0])
    print(f"     deepest stack use: {SP0 - low[0]} B")


def hand_test(fw, ram):
    """changes by hand: a group with pauses under a second is one undo; pads and knobs that change nothing cost nothing"""
    uc = ET.setup(fw, ram); load(uc); sel(uc, 0); uc.mem_write(T.CONT + 0x264, b"\x00")
    uc.mem_write(ptr(uc, TRANSPORT, 0), b"\x00"); uc.mem_write(ptr(uc, TRANSPORT, 1), b"\x00")
    a = rich(uc, 0, 41, lanes=1)
    free = [s for s in range(16) if not a[8 * s + 2]]; on = [s for s in range(16) if a[8 * s + 2]]

    def tap(p, pause=200):
        pad(uc, p); out2(uc); unpad(uc, p); out2(uc); tick(uc, pause)

    def knob(k, n=1):
        for _ in range(n):
            call(uc, T.KN_ENTRY, C.CTRL, k, 1); out2(uc); tick(uc, 20)
    for p in free[:3]:
        tap(p)
    b = raw(uc, 0)
    check("by hand: three steps added quickly are one copy", len(copies(uc)) == 1 and all(b[8 * p + 2] for p in free[:3]), copies(uc))
    tick(uc, 1000); tap(on[0]); c = raw(uc, 0)
    check("by hand: a step removed after a pause is the next one", len(copies(uc)) == 2 and not c[8 * on[0] + 2], copies(uc))
    undo(uc); check("by hand: undo the removed step", raw(uc, 0) == b)
    undo(uc); check("by hand: undo the three added steps", raw(uc, 0) == a)
    undo(uc, redo=True); check("by hand: redo the three steps", raw(uc, 0) == b)
    undo(uc, redo=True); check("by hand: redo the removed step", raw(uc, 0) == c)

    # ---- pads that change nothing
    undo(uc); tick(uc, 1000); n = len(copies(uc))
    for _ in range(4):
        tap(20, 1100)                                                       # Sample View: a sample pad, no step held
    same = raw(uc, 0) == b
    check("by hand: pads that change nothing take one copy at most", same and len(copies(uc)) <= n + 1, (same, n, len(copies(uc))))
    undo(uc, redo=True); check("by hand: they do not end the redo", raw(uc, 0) == c)
    undo(uc); tick(uc, 1000); tap(free[4], 1100); d = raw(uc, 0)
    undo(uc, redo=True); check("by hand: a real change ends the redo", d != b and raw(uc, 0) == d)
    undo(uc); check("by hand: and has its undo", raw(uc, 0) == b)
    undo(uc); check("by hand: the older undo is still there", raw(uc, 0) == a)
    load(uc); tick(uc, 1000); tap(20)
    down(uc, CLEAR); lit = out2(uc)[56]; n = len(copies(uc)); up(uc, CLEAR)
    check("by hand: nothing changed, so Clear does not light Duplicate green", n == 0 and lit != u32(uc, CODES + 4 * GREEN) >> 2 & 0x3F3F3F, (n, hex(lit)))

    # ---- the step views: a value for a step, with the stock's own pads
    for mode, name, byte, tgt in ((1, "velocity", 3, 18), (2, "gate", 1, 18), (3, "microsteps", 2, 18), (4, "Pattern Settings", None, 18)):
        load(uc); tick(uc, 1000); a = rich(uc, 0, 43, lanes=0); uc.mem_write(T.CONT + 0x264, bytes([mode])); hit = []
        for q in (on[1], *(q for q in range(16, 32) if (mode, q) != (4, 24))):     # pad 25 there is quantize, with its own copy
            x = raw(uc, 0)
            tap(q, 100)
            if raw(uc, 0) != x:
                hit.append(q)
        z = raw(uc, 0)
        if z == a:
            print(f"     {name}: these pads change nothing in this setup"); continue
        where = {i % 8 if i < 256 else hex(i) for i in range(PAT_SZ) if z[i] != a[i]}
        undo(uc); check(f"by hand: undo {name} (pads {hit[0] + 1}-{hit[-1] + 1} change {sorted(map(str, where))})", raw(uc, 0) == a)
        undo(uc, redo=True); check(f"by hand: redo {name}", raw(uc, 0) == z)
    uc.mem_write(T.CONT + 0x264, b"\x00")

    # ---- any change after a pad press or a knob turn, byte by byte of the steps and settings
    load(uc); a = rich(uc, 0, 44, lanes=2); bad = []
    for i in [8 * 5 + k for k in range(6)] + [0x100, 0x101, 0x102, 0x103, 0x128, 0x128 + 0xC0 * 7 + 6]:
        tick(uc, 1000); knob(3); p = pat(uc, 0) + i; uc.mem_write(p, bytes([b8(uc, p) ^ 1])); z = raw(uc, 0)
        knob(3, 5)
        undo(uc); ok = raw(uc, 0) == a; undo(uc, redo=True); ok &= raw(uc, 0) == z; undo(uc)
        if not ok or raw(uc, 0) != a:
            bad.append(hex(i))
    check("by hand: each step value, setting and lane comes back", not bad, bad)

    # ---- Step Mutate's settings page: its pads take no copy; Clear + a target does
    load(uc); tick(uc, 1000); a = raw(uc, 0); rec0 = bytes(uc.mem_read(SM.blk(uc), 128))
    uc.mem_write(SM.SLOT, bytes([b8(uc, SM.SLOT) | 1]))
    for q in (0, 1, 2, 8, 16, 21, 22, 23, 29):
        tap(q, 1100)
    check("Step Mutate's settings: no copy, the pattern stays", copies(uc) == [] and raw(uc, 0) == a, copies(uc))
    rec1 = bytes(uc.mem_read(SM.blk(uc), 128)); check("the pads changed settings", rec0 != rec1)
    down(uc, CLEAR); pad(uc, 8); unpad(uc, 8); up(uc, CLEAR); z = raw(uc, 0)
    check("Clear + Velocity on that page changes the pattern", z != a)
    undo(uc); check("undo it: the pattern back, the settings stay", raw(uc, 0) == a and bytes(uc.mem_read(SM.blk(uc), 128)) == rec1)
    uc.mem_write(SM.SLOT, bytes([b8(uc, SM.SLOT) & ~1]))

    # ---- by hand straight after a mutate, and a mutate straight after by hand
    load(uc); tick(uc, 1000); SM.set_rec(uc, 0, SM.only(SM.VEL)); a = raw(uc, 0)
    free = [s for s in range(16) if not a[8 * s + 2]]
    tap(free[0], 50); b = raw(uc, 0); SM.tap(uc); m = raw(uc, 0); tap(free[1], 50); z = raw(uc, 0)
    for want, name in ((m, "the step after the mutate"), (b, "the mutate"), (a, "the step before it")):
        undo(uc); check(f"by hand, within a second of a mutate: undo {name}", raw(uc, 0) == want)
    for want in (b, m, z):
        undo(uc, redo=True); check("and forward", raw(uc, 0) == want)

    # ---- while a recording plays, pads do not cut it up; Play with Record on starts a new copy
    load(uc); tick(uc, 1000); a = raw(uc, 0)
    h = uc.hook_add(UC_HOOK_CODE, lambda u, a_, n_, d: u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR)), None, PREV["btn"], PREV["btn"] + 1)
    btn(uc, REC); uc.mem_write(ptr(uc, TRANSPORT, 1), b"\x01"); rel(uc, REC); out2(uc); uc.hook_del(h)
    tick(uc, 1000); tap(free[2], 1100); b = raw(uc, 0)
    h = uc.hook_add(UC_HOOK_CODE, lambda u, a_, n_, d: u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR)), None, PREV["btn"], PREV["btn"] + 1)
    btn(uc, 17); uc.mem_write(ptr(uc, TRANSPORT, 0), b"\x01"); rel(uc, 17); uc.hook_del(h); out2(uc); n = len(copies(uc))
    for k in range(4):
        tap(24 + k, 1100); uc.mem_write(pat(uc, 0) + 8 * k, bytes([50 + k, 6, 1, 99, 7, 0xFF, 0, 0]))
    check("a recording with pads is one copy", len(copies(uc)) == n, (n, copies(uc)))
    uc.mem_write(ptr(uc, TRANSPORT, 0), b"\x00"); uc.mem_write(ptr(uc, TRANSPORT, 1), b"\x00"); out2(uc)
    undo(uc); check("undo the recording, the step set before Play stays", raw(uc, 0) == b and b != a)
    undo(uc); check("undo that step", raw(uc, 0) == a)

    # ---- the cost of the first press of a group
    full = rich(uc, 0, 45, dense=1.0, lanes=12); load(uc); tick(uc, 1000); cnt = [0]
    h = uc.hook_add(UC_HOOK_CODE, lambda u, a_, n_, d: cnt.__setitem__(0, cnt[0] + 1))
    call(uc, LB["c_un_edit"]); first = cnt[0]; cnt[0] = 0; tick(uc, 1000)
    uc.mem_write(pat(uc, 0), b"\x33"); call(uc, LB["c_un_edit"]); second = cnt[0]; cnt[0] = 0
    call(uc, LB["c_un_edit"]); more = cnt[0]; uc.hook_del(h)
    load(uc); put(uc, 0, bytes([48, 6, 1, 96, 7, 0xFF, 0, 0] + [0, 6, 0, 0, 7, 0xFF, 0, 0] * 3) * 8 + bytes([15, 0, 3, 0]) + bytes(36) + b"\xff" * 2304)
    for k in range(60):                                                     # small copies, then a full pattern: many go at once
        uc.mem_write(pat(uc, 0) + 3, bytes([k + 1])); tick(uc, 1000); call(uc, LB["c_un_edit"])
    many = len(copies(uc)); put(uc, 0, full); tick(uc, 1000); cnt[0] = 0
    h = uc.hook_add(UC_HOOK_CODE, lambda u, a_, n_, d: cnt.__setitem__(0, cnt[0] + 1)); call(uc, LB["c_un_edit"]); uc.hook_del(h); worst = cnt[0]
    print(f"     the memory full of {many} small copies, {many + 1 - len(copies(uc))} go for a full one: {worst} instructions")
    print(f"     a full pattern: {first} instructions at the first press, {second} with an older copy, {more} inside a group")
    check("the first press of a group stays under 300,000 instructions, the next ones under 500", second < 300_000 and more < 500, (second, more))


def main():
    fw, ram = open(sys.argv[2], "rb").read(), open(sys.argv[3], "rb").read()
    uc = ET.setup(fw, ram)
    r = random.Random(343)
    uc.mem_write(BKP, bytes(r.randrange(256) for _ in range(4096)))          # power-on: random memory, the clock off
    uc.mem_write(STATE, bytes(r.randrange(256) for _ in range(U["state_len"])))
    uc.mem_write(RCC, bytes(4)); uc.mem_write(PWR, bytes(4))
    bad = []

    def guard(u, kind, a, n, v, d):
        if not (u32(u, RCC) >> 18 & 1 and u32(u, PWR) >> 8 & 1) or (n > 1 and a % n):
            bad.append((hex(a), n))
    uc.hook_add(UC_HOOK_MEM_READ | UC_HOOK_MEM_WRITE, guard, None, BKP, BKP_END - 1)
    regs = []
    h = uc.hook_add(UC_HOOK_CODE, lambda u, a, n, d: regs.append([u.reg_read(66 + i) for i in range(4)]), None, PREV["load"], PREV["load"] + 1)
    load(uc); uc.hook_del(h)
    check("a project load: clock on, write access on, no copies, the stock's arguments kept",
          u32(uc, RCC) >> 18 & 1 and u32(uc, PWR) >> 8 & 1 and used(uc) == BKP and regs == [[1, 2, 3, 4]], (hex(used(uc)), regs))
    sel(uc, 0); uc.mem_write(T.CONT + 0x264, b"\x00")

    # ---- nothing to undo
    a = rich(uc, 0, 1)
    down(uc, CLEAR); o0 = out2(uc)[56]; btn(uc, DUP)
    seq = []
    for _ in range(7):
        seq.append(out2(uc)[56]); tick(uc, 64)
    rel(uc, DUP); up(uc, CLEAR)
    check("nothing to undo: three red flashes, the pattern stays", seq[:6] == [lamp(uc, RED), 0] * 3 and seq[6] == o0 and raw(uc, 0) == a, [hex(x) for x in seq])

    # ---- Clear + step, through the stock
    on = [s for s in range(16) if a[8 * s + 2]]
    clear_steps(uc, on[:2])
    b = raw(uc, 0)
    check("the stock's Clear + step cleared two steps", all(not b[8 * s + 2] for s in on[:2]) and b != a)
    check("one hold of Clear is one copy", len(copies(uc)) == 1, copies(uc))
    reloads = []
    h = uc.hook_add(UC_HOOK_CODE, lambda u, a_, n, d: reloads.append(u.reg_read(66)), None, RELOAD, RELOAD + 1)
    down(uc, CLEAR); lit = out2(uc)[56]
    check("Clear held with a copy there: Duplicate dim green", lit == u32(uc, CODES + 4 * GREEN) >> 2 & 0x3F3F3F, hex(lit))
    prev = []
    h2 = uc.hook_add(UC_HOOK_CODE, lambda u, a_, n, d: prev.append(a_), None, PREV["btn"], PREV["btn"] + 1)
    h3 = uc.hook_add(UC_HOOK_CODE, lambda u, a_, n, d: prev.append(a_), None, PREV["rel"], PREV["rel"] + 1)
    btn(uc, DUP); f = out2(uc)[56]; rel(uc, DUP)
    check("undo: both steps back, the whole pattern as it was, loaded by the stock", raw(uc, 0) == a and reloads == [obj(uc, 0)], len(reloads))
    check("undo flashes green; the stock does not get the press or the release", f == lamp(uc, GREEN) and not prev, hex(f))
    up(uc, CLEAR); tick(uc, 400); uc.hook_del(h); uc.hook_del(h2); uc.hook_del(h3)
    undo(uc, redo=True)
    check("redo: the steps cleared again", raw(uc, 0) == b)
    undo(uc, redo=True)
    check("no more redo: the pattern stays", raw(uc, 0) == b)
    undo(uc)
    check("undo after redo", raw(uc, 0) == a)

    # ---- Step Mutate with every target on, many times
    rec = bytearray(SM.only(*range(10), len=0x0A)); SM.set_rec(uc, 0, bytes(rec))
    seen = [raw(uc, 0)]
    for _ in range(5):
        SM.tap(uc); seen.append(raw(uc, 0))
    check("five mutates of all ten targets change the pattern each time", all(x != y for x, y in zip(seen, seen[1:])))
    diff = {i for x, y in zip(seen, seen[1:]) for i in range(PAT_SZ) if x[i] != y[i]}
    check("they change notes, gates, hits, velocities, chances, flips, the length, speed, order and the automation",
          all(any(i < 256 and i % 8 == k for i in diff) for k in range(6)) and {0x100, 0x101, 0x102, 0x103} <= diff and any(i >= 0x128 for i in diff), [hex(i) for i in sorted(diff) if 0x100 <= i < 0x128])
    for i in (4, 3, 2, 1, 0):
        undo(uc)
        check(f"undo mutate {i + 1}", raw(uc, 0) == seen[i])
    for i in range(1, 6):
        undo(uc, redo=True)
        check(f"redo mutate {i}", raw(uc, 0) == seen[i])
    undo(uc); undo(uc); SM.tap(uc)
    now = raw(uc, 0)
    undo(uc, redo=True)
    check("a new mutate ends the redo", raw(uc, 0) == now)
    undo(uc)
    check("and its undo is the pattern before it", raw(uc, 0) == seen[3])

    # ---- a step added by hand after the mutate goes too, and comes back with redo
    SM.tap(uc); m = raw(uc, 0)
    free = next(s for s in range(16) if not m[8 * s + 2])
    pad(uc, free); unpad(uc, free); byhand = raw(uc, 0)
    check("a step added by hand", byhand != m and byhand[8 * free + 2])
    if HAND:
        undo(uc); check("undo: only the step by hand goes", raw(uc, 0) == m)
    undo(uc); check("undo: the pattern before the mutate", raw(uc, 0) == seen[3])
    if HAND:
        undo(uc, redo=True); check("redo: the mutate", raw(uc, 0) == m)
    undo(uc, redo=True); check("redo: the mutate and the step by hand", raw(uc, 0) == byhand)

    if HAND:
        undo(uc)                                            # the step by hand off again: the next undo is the mutate

    # ---- another track and another pattern have their own undo
    sel(uc, 3); c3 = rich(uc, 3, 9); SM.set_rec(uc, 3, bytes(rec)); SM.tap(uc, 3); m3 = raw(uc, 3)
    sel(uc, 0); undo(uc)
    check("track 1's undo leaves track 4 alone", raw(uc, 0) == seen[3] and raw(uc, 3) == m3)
    sel(uc, 3); undo(uc)
    check("track 4's undo", raw(uc, 3) == c3 and raw(uc, 0) == seen[3])
    sel(uc, 0)
    pnp = ptr(uc, u32(uc, obj(uc, 0) + 0x28), 0); pn = b8(uc, pnp)
    SM.tap(uc); mine = raw(uc, 0)
    uc.mem_write(pnp, bytes([(pn + 1) & 7])); other = rich(uc, 0, 12); undo(uc)
    check("another pattern: nothing to undo there", raw(uc, 0) == other)
    uc.mem_write(pnp, bytes([pn])); check("the first pattern did not change", raw(uc, 0) == mine)
    undo(uc); check("its undo is still there", raw(uc, 0) == seen[3])

    # ---- quantize on Pattern Settings, through the controller
    if ET.MAN["report"]["stepmut"].get("quantize"):
        uc.mem_write(T.CONT + 0x264, b"\x04")
        load(uc); q0 = bytearray(rich(uc, 0, 5, lanes=1)); q0[8:16] = bytes([60, 6, 16, 90, 7, 0xFF, 0, 0]); q0 = bytes(q0); put(uc, 0, q0); pad(uc, 24); unpad(uc, 24); q1 = raw(uc, 0)
        check("quantize changes the pattern", q0 != q1)
        undo(uc); check("undo quantize, on Pattern Settings", raw(uc, 0) == q0)
        uc.mem_write(T.CONT + 0x264, b"\x00")

    # ---- the stock's pattern clear and paste (the Patterns View), also for a pattern that is not shown
    p5 = u32(uc, obj(uc, 5) + 4) + PAT_SZ * 6
    sel(uc, 5); n5 = ptr(uc, u32(uc, obj(uc, 5) + 0x28), 0); uc.mem_write(n5, b"\x06"); x5 = rich(uc, 5, 21)
    uc.mem_write(n5, b"\x02"); call(uc, RELOAD, obj(uc, 5))
    stock_call(uc, 0x08036402, obj(uc, 5), 6)
    cleared = bytes(uc.mem_read(p5, PAT_SZ))
    check("the stock cleared track 6's pattern 7", cleared != x5 and not any(cleared[8 * s + 2] for s in range(32)))
    src = rich(uc, 5, 22); uc.mem_write(n5, b"\x02")
    stock_call(uc, 0x080363F2, obj(uc, 5), u32(uc, obj(uc, 5) + 4) + PAT_SZ * 2, 6)
    pasted = bytes(uc.mem_read(p5, PAT_SZ))
    check("the stock pasted pattern 3 there", pasted[:256] == src[:256])
    uc.mem_write(n5, b"\x06"); call(uc, RELOAD, obj(uc, 5))
    undo(uc); check("undo the paste", raw(uc, 5) == cleared)
    undo(uc); check("undo the pattern clear", raw(uc, 5) == x5)
    undo(uc, redo=True); undo(uc, redo=True); check("and forward again", raw(uc, 5) == pasted)

    # ---- a recording: one copy at its start
    load(uc); sel(uc, 0); r0 = rich(uc, 0, 31, lanes=1); n = len(copies(uc))
    recp = ptr(uc, TRANSPORT, 1)
    h = uc.hook_add(UC_HOOK_CODE, lambda u, a_, n_, d: u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR)), None, PREV["btn"], PREV["btn"] + 1)
    btn(uc, REC); uc.mem_write(recp, b"\x01"); rel(uc, REC); uc.hook_del(h)
    for s in range(4):
        out2(uc); uc.mem_write(pat(uc, 0) + 8 * s, bytes([48, 6, 1, 99, 7, 0xFF, 0, 0]))
    check("a recording is one copy", len(copies(uc)) == n + 1, copies(uc))
    uc.mem_write(recp, b"\x00")
    undo(uc); check("undo the whole recording", raw(uc, 0) == r0)

    # ---- Clear + knob and Duplicate + pad
    on = [s for s in range(16) if r0[8 * s + 2]]; free = next(s for s in range(16) if not r0[8 * s + 2])
    load(uc); before = raw(uc, 0); n = 0
    down(uc, CLEAR); out2(uc); call(uc, T.KN_ENTRY, C.CTRL, 2, 1); call(uc, T.KN_ENTRY, C.CTRL, 2, 1); up(uc, CLEAR)
    check("Clear + knob takes one copy", len(copies(uc)) == n + 1, copies(uc))
    down(uc, DUP); out2(uc); pad(uc, on[0]); unpad(uc, on[0]); pad(uc, free); unpad(uc, free); up(uc, DUP)
    pasted = raw(uc, 0)
    check("Duplicate + two pads: the stock copied the step", pasted != before)
    undo(uc); check("undo the step copy", raw(uc, 0) == before)
    n = len(copies(uc)); down(uc, CLEAR); call(uc, T.KN_ENTRY, C.CTRL, 2, 1); up(uc, CLEAR); call(uc, T.KN_ENTRY, C.CTRL, 2, 1)
    check("a knob with no button held takes none", len(copies(uc)) <= n + 1)

    # ---- other views keep their Clear + Duplicate; Duplicate alone and Shift + Duplicate stay the stock's
    got = []
    h = uc.hook_add(UC_HOOK_CODE, lambda u, a_, n_, d: got.append(a_), None, PREV["btn"], PREV["btn"] + 1)
    view(uc, 0x2003F000); down(uc, CLEAR); got.clear(); btn(uc, DUP); up(uc, DUP); up(uc, CLEAR)
    check("off the track views Clear + Duplicate goes on to the next module", len(got) == 1)
    view(uc, T.CONT); uc.mem_write(T.CONT + 0x264, b"\x08"); down(uc, CLEAR); got.clear(); btn(uc, DUP); up(uc, DUP); up(uc, CLEAR)
    check("also on Side Chain", len(got) == 1)
    uc.mem_write(T.CONT + 0x264, b"\x00"); got.clear(); btn(uc, DUP); rel(uc, DUP)
    check("Duplicate alone goes on", len(got) == 1)
    uc.hook_del(h)

    # ---- the memory full: the oldest copies go, the newest undo stays right
    load(uc); check("a project load drops the copies", copies(uc) == [])
    keep = raw(uc, 0); undo(uc); check("no undo across a project load", raw(uc, 0) == keep)
    SM.set_rec(uc, 0, SM.only(SM.NOTE, SM.VEL, SM.GATE, SM.MOVE))
    hist = [rich(uc, 0, 77, dense=1.0)]
    for _ in range(40):
        SM.tap(uc); hist.append(raw(uc, 0))
    k = len(copies(uc)); print(f"     a busy pattern (32 notes, 4 automated knobs): {k} copies of about {copies(uc)[-1][1]} bytes")
    check("the memory holds at least five copies of a busy pattern", k >= 5, copies(uc))
    for i in range(k):
        undo(uc)
        if raw(uc, 0) != hist[39 - i]:
            break
    check("every one that fits beside the redo copies is right", i >= k // 2, i)

    load(uc); noise = random.Random(5)
    full = bytearray(noise.randrange(256) for _ in range(PAT_SZ)); full[0x100:0x104] = bytes([31, 0, 3, 0])
    uc.mem_write(pat(uc, 0), bytes(full)); call(uc, LB["c_un_snap"], 0, pn); uc.mem_write(pat(uc, 0) + 8, b"\x01\x02\x03")
    check("the fullest pattern fits", len(copies(uc)) == 1 and copies(uc)[0][1] < 3000, copies(uc))
    undo(uc); check("and comes back", raw(uc, 0) == bytes(full))
    load(uc); put(uc, 0, bytes([48, 6, 1, 96, 7, 0xFF, 0, 0] + [0, 6, 0, 0, 7, 0xFF, 0, 0] * 3) * 8 + bytes([15, 0, 3, 0]) + bytes(36) + b"\xff" * 2304)
    call(uc, LB["c_un_snap"], 0, pn)
    check("a simple pattern (8 notes) is a small copy", copies(uc)[0][1] <= 100, copies(uc))
    check("the copies' memory: only with its clock on, aligned", not bad, bad[:4])
    check("nothing past its end", u32(uc, BKP_END) == 0)

    if HAND:
        hand_test(fw, ram)
    fx_test(fw, ram)
    print("ALL PASS" if not ET.FAILS else f"{len(ET.FAILS)} FAILED")


if __name__ == "__main__":
    main()
