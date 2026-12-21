"""Looper test (a build with loopers.py, RH_BUILD): the switch and lengths, a take on the bar for 1-8 bars that plays on the pulse it ends,
switching, cancelling, Clear, MIDI keys, Stop, project load, wipe and duplicate. Real playback: each clock tick goes through the firmware.

    python tests/emu_looper.py STOCK.bin BUILT.bin RAM.bin
"""
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE / "tests")]
from emu_trackdup import *  # noqa: E402,F403
from unicorn.arm_const import *  # noqa: E402,F403

LP = REP["looper"]
ENG, DRV, CLK, TICKS = 0x2003C380, 0x2003C200, 0x200126E8, 0x20000820
SAMPLER, SAMPLES, FULL, WRITER, FIXED, REC_SLOT = 0x200484F0, 0x20043DC0, 0x20043DF0, 0x20010B78, 0x20048538, 0x20043D88
CONT, RED, GREEN_, RELOAD = T.CONT, 0x55, 0x1E, UN.RELOAD
THRESH, MONITOR, MON_ON = 0x371E9, 0x307B0, 0x1FFFFF00     # the recorder's threshold, the input monitor's level and what the stock sends for it here
BEATS = {0: 1, 1: 2, 2: 4, 3: 8}


def load(uc):
    """a project loads: undo's, the looper's, then what was there (not run here)"""
    at = int(LP["prev"]["load"], 16)
    h = uc.hook_add(UC_HOOK_CODE, lambda u, a, n, d: u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR)), None, at, at + 1)
    call(uc, int(REP["undo"]["labels"]["c_us_load"], 16), 1, 2, 3, 4)
    uc.hook_del(h)


class Unit:
    """the emulated unit with its clock, recorder and note log"""
    def __init__(self, fw, ram, tempo=240):
        self.uc = uc = ET.setup(fw, ram)
        midi_ports(uc); load(uc)
        self.log, self.dsp, self.pulse, self.card = [], [], 0, []
        ret = lambda u: u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))  # noqa: E731
        hook = lambda at, f: uc.hook_add(UC_HOOK_CODE, f, None, at, at + 1)  # noqa: E731

        def count(u, a, n, d): self.pulse += 1
        def packet(u, a, n, d):
            w = u32(u, u.reg_read(UC_ARM_REG_R0)) >> 16
            if w & 0xF0 == 0x90:
                self.pitch = u32(u, u.reg_read(UC_ARM_REG_R0) + 4)
                self.log.append((self.pulse, w & 15, "note", self.step))
            ret(u)
        def write(u, a, n, d):
            at, v = u.reg_read(UC_ARM_REG_R2), u.reg_read(UC_ARM_REG_R1)
            self.dsp.append((self.pulse, at, v))
            if at == 0x307C8:
                self.step = v >> 8
            if at == 0x371D5:
                self.od.append((self.pulse, at, v >> 8))
            if at == 0x372F9:
                self.log.append((self.pulse, v >> 24, "arm" if v & 0xFFFFFF == 0x300 else "stop"))
                self.rec = v >> 24 if v & 0xFFFFFF == 0x300 else 0x7F0000
            ret(u)
        # the sound chip's words the looper reads: the recorder's slot, its source, the free pages, a peak, a sample's length
        self.rec, self.source, self.free, self.peak, self.length = 0x7F0000, 0, 2000, 0x100000, 48000
        def read(u, a, n, d):
            at = u.reg_read(UC_ARM_REG_R1)
            v = {0x371D5: self.rec, 0x371E8: self.source, 0x371D1: self.free}.get(at, self.peak if 0x371F2 <= at < 0x37272 else self.length if 0x30000 <= at < 0x30200 else 0)
            u.reg_write(UC_ARM_REG_R0, v << 8 & 0xFFFFFFFF); ret(u)
        def delete(u, a, n, d): self.card.append(u32(u, u.reg_read(UC_ARM_REG_R0) + 4)); u.reg_write(UC_ARM_REG_R0, 0); ret(u)
        self.step, self.playing = None, True
        hook(0x08033366, count); hook(0x080406A8, packet); hook(0x08031228, write); hook(0x080314D6, read)
        hook(0x08046098, delete)
        self.lv = []                                        # the same for the other tracks' mix and the level step
        self.od = []                                        # overdub's words to core 0 and the recorder's slot: (pulse, word, value)
        def core0(u, a, n, d):
            at, v = u.reg_read(UC_ARM_REG_R2), u.reg_read(UC_ARM_REG_R1)
            if at & 0x8000 and 0x16C0 <= at & 0x7FFF < 0x16D0:
                (self.od if at & 0x7FFF < 0x16C8 else self.lv).append((self.pulse, at & 0x7FFF, v >> 8)); ret(u)
        hook(0x08031200, core0)
        uc.mem_write(ptr(uc, C.TEMPO, 0), struct.pack("<I", tempo))
        sel(uc, 0)

    def go(self, on=True):
        """Play; Stop = the stock's transport store says stopped, and no more clock ticks"""
        uc = self.uc; self.playing = on
        if on:
            uc.mem_write(ptr(uc, C.TRANSPORT, 0), b"\0"); uc.mem_write(ptr(uc, ENG + 0xE4, 0), b"\1"); uc.mem_write(ptr(uc, C.TRANSPORT, 3), b"\0")
            call(uc, 0x08033D32, ENG, 1)
        else:
            uc.mem_write(r0(uc, 0x0803FD26, C.TRANSPORT, 0), b"\0"); call(uc, 0x0803FBEC, C.TRANSPORT)
            uc.mem_write(DRV + 0x10, b"\0\0")               # the transport driver at rest: Play then sets the beat count to 0

    def state(self): return b8(self.uc, ptr(self.uc, u32(self.uc, SAMPLER + 0x14), 0))
    def full(self, s): return u32(self.uc, ptr(self.uc, FULL, s >> 5)) >> (s & 31) & 1
    def pos(self, t=0): s = u32(self.uc, ENG + 0x30 + 4 * t); return tuple(u32(self.uc, ptr(self.uc, s, i)) & 255 for i in range(3))
    def chain(self, t=0): return u32(self.uc, ptr(self.uc, u32(self.uc, ENG + 0x9C), t)) & 0xFFFF
    def bar(self): return b8(self.uc, u32(self.uc, DRV + 8) + 0x20)
    def st(self): return dict(zip("tag phase t p left slot fixed bad d0 d1 d2 d3 len src round end".split(), struct.unpack("<16I", self.uc.mem_read(int(LP["state"], 16), 64) if LP.get("over") else bytes(self.uc.mem_read(int(LP["state"], 16), 32)) + bytes(32))))
    def blk(self): return bytes(self.uc.mem_read(tail(self.uc) + LP["blk_off"], LP["blk_len"]))

    def ms(self, n=1, until=None):
        uc = self.uc
        for k in range(n):
            for x in (TICKS, C.HAL_TICK):
                uc.mem_write(x, struct.pack("<I", u32(uc, x) + 1))
            if self.playing:
                call(uc, 0x0803242C, 0, CLK)
            if self.state() == 2:
                call(uc, 0x0803CC78, SAMPLER)               # the DSP runs: the stock's callback
            if k % 16 == 0:
                out2(uc)
            if until and until():
                return k
        return None
    def pulses(self, n): end = self.pulse + n; self.ms(100000, lambda: self.pulse >= end)

    def over(self): self.pad(24 + (self.chain() & 7) if TAP else 20)
    def pad(self, p, again=False):
        """again: also a length that is lit, which switches the set length off"""
        if BARS and 16 <= p < 20 and self.blk()[2] & ~16 == 1 | (p - 16) << 1 and not again:
            return
        pad(self.uc, p); out2(self.uc); unpad(self.uc, p)
    def clear(self, p): down(self.uc, CLEAR); out2(self.uc); self.pad(p); up(self.uc, CLEAR)
    def mode(self, m): self.uc.mem_write(CONT + 0x264, bytes([m]))
    def switch(self): self.mode(9); self.pad(29); o = out2(self.uc); self.mode(0); return o
    def key(self, t, note, vel=100): call(self.uc, u32(self.uc, 0x080665E4) & ~1, u32(self.uc, u32(self.uc, 0x20006EEC)), 16 + t, note, vel)
    def lights(self):
        """pads 17-32 from a real frame of the stock's lights"""
        uc = self.uc
        ET.led(uc, ET.PREV_LED); frame = bytes(uc.mem_read(ET.FRAME, 138))
        uc.mem_write(SM.FRAME, frame); uc.mem_write(SM.OUT, bytes(276))
        call(uc, int(REP["undo"]["labels"]["c_us_out"], 16), C.CTRL, SM.OUT, SM.FRAME)
        return struct.unpack("<69I", uc.mem_read(SM.OUT, 276))[16:32]
    def saved(self):
        """the card has the last take, and a delete is done: the stock's callback"""
        self.uc.mem_write(WRITER + 0x10, b"\xff" * 8); self.uc.mem_write(WRITER + 0x18, b"\xff")
        if u32(self.uc, ptr(self.uc, u32(self.uc, SAMPLES + 0x20), 1)) & 255:
            call(self.uc, 0x0803A07A, SAMPLES + 0xC)


def hits(uc, t, p):
    d = bytes(uc.mem_read(pats(uc, t) + p * PAT_SZ, 256))
    return [i for i in range(32) if d[8 * i + 2]]
def settings(uc, t, p): return tuple(uc.mem_read(pats(uc, t) + p * PAT_SZ + 0x100, 4))
def empty(uc, t, ps=range(8)):
    for p in ps:
        call(uc, 0x08047AD8, u32(uc, 0x2003D380 + 4 * t), p)
    call(uc, RELOAD, u32(uc, 0x2003D380 + 4 * t))
def own_speed(uc, U, t, p):
    """the note went out with no pitch change, and its step has the note of one the stock places with a tap"""
    return U.pitch & 0xFFFFFF == 0 and b8(uc, pats(uc, t) + p * PAT_SZ) == U.tapped
def red(uc): return UN.lamp(uc, RED)
BARS, TAP, BEATS_, PUNCH, KEEP = LP.get("bars"), LP.get("tap"), LP.get("beats"), LP.get("punch"), LP.get("keep")     # TAP: the loop that plays overdubs with its own pad or key; 2: also the one that plays next
NEXT = TAP == 2
def unlit(uc, v):
    """an empty loop's light: off, or very dim red"""
    return 0 < (v >> 16) <= 16 and not v & 0xFFFF if BARS else not v


def save(uc):
    """the stock's save of a project: our hook, then its first instructions; True when the rest gets the registers of the stock"""
    item, got = 0x20007F00, []
    def rest(u, a, n, d):
        sp = u.reg_read(UC_ARM_REG_SP); w = struct.unpack("<6I", u.mem_read(sp, 24))
        got.extend([u.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4)])
        u.reg_write(UC_ARM_REG_R4, w[3]); u.reg_write(UC_ARM_REG_SP, sp + 24); u.reg_write(UC_ARM_REG_PC, w[5])
    keep = bytes(uc.mem_read(item, 16)); uc.mem_write(item, struct.pack("<4I", 2, 0, 0, 0)); h = uc.hook_add(UC_HOOK_CODE, rest, None, 0x080472E6, 0x080472E7)
    call(uc, 0x080472E2, 0x11, item, 0x33, 0x44); uc.hook_del(h); uc.mem_write(item, keep)
    return got == [0x11, item, 0x33, 0x44, item]


def guard(fw, ram):
    """what another page, undo, Save and a pattern's own last steps do to a loop"""
    def fresh(length=0):
        U = Unit(fw, ram); empty(U.uc, 0); U.switch(); U.saved(); U.pad(16 + length); U.go(); U.pulses(5); return U
    def take(U, p=2):
        U.saved(); U.pad(24 + p); U.ms(20000, lambda: U.state() == 3); s = U.st()["slot"]; U.ms(90000, lambda: U.state() != 3); U.saved(); U.pulses(2); U.card.clear(); return s
    def over(U, p=2): U.pad(24 + p); U.ms(90000, lambda: U.st()["phase"] == 4); return U.st()["slot"]
    def done(U): U.ms(90000, lambda: U.st()["phase"] == 0); [(U.ms(60), U.saved()) for _ in range(3)]
    def plays(U, n=300): U.log.clear(); U.pulses(n); return {x[3] for x in U.log if x[2] == "note" and x[1] == 0}
    q = lambda U, step, p=2: b8(U.uc, pats(U.uc, 0) + p * PAT_SZ + 8 * step + 5)  # noqa: E731

    U = fresh(); s = take(U); U.switch()
    check("looper off: its loop still plays", not U.blk()[2] & 1 and plays(U) == {s} and not U.card)
    U = fresh(); U.pad(26); U.ms(20000, lambda: U.state() == 3); s = U.st()["slot"]; U.card.clear(); U.pulses(40); U.switch(); done(U)
    check("looper off while a loop records: the take ends with its bar and plays", plays(U) == {s} and U.full(s) and not U.card, (s, U.card))
    U = fresh(); take(U); n = over(U); U.pulses(120); U.switch(); done(U)
    check("looper off while it overdubs: the layers stay", plays(U) == {n} and U.full(n) and not U.card, (n, U.card))

    U = fresh(); a = take(U); n = over(U); U.pulses(120); uc = U.uc
    down(uc, CLEAR); down(uc, DUP); out2(uc); up(uc, DUP); up(uc, CLEAR); U.ms(40)
    check("undo while it overdubs: the overdub ends, the old loop plays", U.st()["phase"] in (0, 5) and q(U, 0) == a, U.st()); done(U)
    down(uc, SHIFT); down(uc, CLEAR); down(uc, DUP); out2(uc); up(uc, DUP); up(uc, CLEAR); up(uc, SHIFT); U.ms(40)
    check("... and redo brings the layers", q(U, 0) == n and U.full(n) and U.full(a) and not U.card, (q(U, 0), n))
    U = fresh(); take(U); over(U); U.pulses(20); call(U.uc, 0x08047AD8, u32(U.uc, 0x2003D380), 2); call(U.uc, RELOAD, u32(U.uc, 0x2003D380)); U.ms(40)
    check("the pattern is cleared on another page: the overdub ends", U.st()["phase"] == 0 and not hits(U.uc, 0, 2), U.st())

    U = fresh(3); a = take(U); at = pats(U.uc, 0) + 2 * PAT_SZ
    for k, v in ((30, 10), (31, 11)): U.uc.mem_write(at + 8 * k, bytes([72, 6, 1, 100, 7, v, 0, 0]))
    U.od.clear(); n = over(U); check("an 8-bar loop with steps of its own on 31 and 32: overdub takes the loop", (0x16C1, a) in [x[1:] for x in U.od], U.od)
    U.pulses(100); U.pad(26); done(U); check("... and leaves the two steps alone", (q(U, 0), q(U, 30), q(U, 31)) == (n, 10, 11), (q(U, 0), q(U, 30), q(U, 31)))
    U.card.clear(); U.clear(26); done(U); check("... and Clear + the loop deletes its sample", n in U.card and not {10, 11} & set(U.card), U.card)

    U = fresh(); s = take(U); call(U.uc, 0x0803A10E, SAMPLES, s); U.saved(); U.ms(60); gone = not U.full(s); n = take(U, 4)
    check("a loop's sample was deleted on another page: a new take does not go into its slot", gone and n != s, (s, n))

    for saves in (False, True):
        U = fresh(); a = take(U); ok = save(U.uc) if saves else True; made = []
        for _ in range(3): made.append(over(U)); U.pulses(100); U.pad(26); done(U)
        check("three overdubs after Save: the saved project's loop stays" if saves else "three overdubs, not saved: all but the last two samples go",
              ok and (a in U.card) != saves and made[0] in U.card and U.full(made[1]) and U.full(made[2]) and not U.full(made[0]), (a, made, U.card, ok))


PM, PK = 0x20042FF8, 0x20043D2C                 # the stock's project and pack managers, as their events get them
TAG_ = 0x4C4F4F50
def fresh_bits(uc): return struct.unpack("<4I", uc.mem_read(int(LP["state"], 16) + 84, 16))
def event(uc, pack, refused=False):
    """the stock fires a project or pack load; True when the stock's own handler got the same registers and fifth argument"""
    recv, at = (PK, 0x08039BB4) if pack else (PM, 0x080385C8)
    o = recv - (8 if pack else 4)
    sig, store = u32(uc, o + (0x34 if pack else 0x38)), u32(uc, o + (0x24 if pack else 0x48))
    seen = []
    def entry(u, a, n, d): seen.append([u.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)] + [u32(u, u.reg_read(UC_ARM_REG_SP))])
    def stock(u, a, n, d): entry(u, a, n, d); u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))
    lab = int(LP["labels"]["c_lp_pk" if pack else "c_lp_pm"], 16)
    h = [uc.hook_add(UC_HOOK_CODE, entry, None, lab, lab + 1), uc.hook_add(UC_HOOK_CODE, stock, None, at, at + 1)]
    busy = ptr(uc, store, 1); was = b8(uc, busy)
    if refused:
        uc.mem_write(busy, b"\2")
    vt = u32(uc, recv); assert u32(uc, vt) & ~1 == lab, hex(u32(uc, vt))
    call(uc, lab, recv, sig, 0x33, 0x44)
    uc.mem_write(busy, bytes([was]))
    for x in h:
        uc.hook_del(x)
    return len(seen) == 2 and seen[0] == seen[1]


def safe(fw, ram):
    """a project or pack load on its way: the looper stops first and waits for it; Save during a take"""
    def fresh(length=0):
        U = Unit(fw, ram); empty(U.uc, 0); U.switch(); U.saved(); U.pad(16 + length); U.go(); U.pulses(5); return U
    def rec(U, p=2): U.saved(); U.pad(24 + p); U.ms(20000, lambda: U.state() == 3); U.pulses(30); U.card.clear(); return U.st()["slot"]
    def take(U, p=2):
        U.saved(); U.pad(24 + p); U.ms(20000, lambda: U.state() == 3); s = U.st()["slot"]; U.ms(90000, lambda: U.state() != 3); U.saved(); U.pulses(2); U.card.clear(); return s
    def over(U, p=2): U.pad(24 + p); U.ms(90000, lambda: U.st()["phase"] == 4); return U.st()["slot"]
    HELD = 0x484F4C44

    U = fresh(); s = rec(U); ok = event(U.uc, False); st = U.st()
    check("a project load while a loop records: the take stops before the load, the stock gets the same call", ok and st["phase"] == 0 and st["tag"] == HELD and U.state() < 2, (ok, st))
    U.pad(27); U.key(0, 64); out2(U.uc)
    check("... and loop pads and keys do nothing until the project is loaded", U.st()["phase"] == 0 and U.st()["tag"] == HELD, U.st())
    U.saved(); load(U.uc); U.ms(60); U.saved(); U.ms(60)
    check("... then the looper works again, and the take's sample is deleted", U.st()["tag"] == TAG_ and s in U.card, (U.st(), U.card))
    U.pad(27); U.ms(20000, lambda: U.st()["phase"] == 2)
    check("... and a new take records", U.st()["phase"] == 2, U.st())

    U = fresh(); s = rec(U); ok = event(U.uc, True); U.saved(); U.ms(60)
    check("a pack load while a loop records: the take stops, and nothing is deleted from the next pack", ok and U.st()["phase"] == 0 and not U.card and not any(U.st()[k] for k in ("d0", "d1", "d2", "d3")), (U.st(), U.card))
    load(U.uc); U.saved(); U.ms(60)
    check("... nor after it loads", not U.card and U.st()["tag"] == TAG_, (U.card, U.st()))

    U = fresh(); a = take(U); U.od.clear(); n = over(U); U.pulses(20); ok = event(U.uc, True)
    check("a pack load while it overdubs: overdub stops at once", ok and U.st()["phase"] == 0 and (0x16C0, 0) in [x[1:] for x in U.od], (U.st(), U.od[-4:]))

    U = fresh(); s = rec(U); event(U.uc, False, refused=True)
    check("the stock refuses the load: the take goes on", U.st()["phase"] == 2 and U.st()["tag"] == TAG_, U.st())
    event(U.uc, False); U.ms(5100); U.pad(27); out2(U.uc)
    check("no load comes after all: after 5 s the loops work again", U.st()["tag"] == TAG_ and U.st()["phase"] in (1, 2), U.st())

    U = fresh(); a = take(U); n = over(U); U.pulses(10); saved_ok = save(U.uc); bits = fresh_bits(U.uc)
    check("Save in the first round of an overdub: the new sample is not in the file, so it can still be deleted", saved_ok and bits[n >> 5] >> (n & 31) & 1, (n, [hex(b) for b in bits]))
    U = fresh(); s = rec(U); save(U.uc); bits = fresh_bits(U.uc)
    check("Save while a loop records: the same for its sample, and the take goes on", bits[s >> 5] >> (s & 31) & 1 and U.st()["phase"] == 2, (s, [hex(b) for b in bits], U.st()))


def main():
    fw, ram = open(sys.argv[2], "rb").read(), open(sys.argv[3], "rb").read()
    U = Unit(fw, ram); uc = U.uc
    check("a project without a looper: no block, the Sample view as the stock", U.blk() == bytes(26) and U.st()["tag"] == 0x4C4F4F50, (U.blk(), U.st()))
    empty(uc, 0); U.pad(4); U.tapped = b8(uc, pats(uc, 0) + 8 * 4); assert hits(uc, 0, 0) == [4]
    empty(uc, 0)
    before = U.lights()
    s0 = b8(uc, samp(uc, 0)); U.pad(18); s1 = b8(uc, samp(uc, 0)); U.pad(16 + s0 % 16)
    check("looper off: pads 17-32 choose the sample", s1 != s0 or s0 % 16 == 2, (s0, s1))
    o = U.switch()
    check("Sample Mode pad 30 turns the looper on, green", U.blk()[:3] == b"LP\1" and o[29] == UN.lamp(uc, GREEN_), (U.blk(), hex(o[29])))
    L = U.lights()
    check("the lights: 1 bar chosen, no loops", L[0] > L[1] == L[2] == L[3] > 0 and not any(L[5 if LP.get("dubs") else 4:8]) and (not LP.get("dubs") or 0 < L[4] < red(uc)) and all(unlit(uc, v) for v in L[8:]) and L != before, [hex(x) for x in L])
    for k in (3, 2, 1, 0):
        U.pad(16 + k); L = U.lights()
        assert [x == max(L[:4]) for x in L[:4]] == [i == k for i in range(4)] and b8(uc, tail(uc) + LP["blk_off"] + 2) == 1 | k << 1, (k, L)
    check("pads 17-20 set the length", True)

    # ---- a take for each length
    U.go(); U.pulses(30)
    uc.mem_write(ptr(uc, FIXED, 0), b"\2")
    for k, bars in BEATS.items():
        U.saved(); U.pad(16 + k); U.log.clear(); U.dsp.clear(); U.pad(24 + k)
        w = U.lights()[8 + k]
        assert U.st()["phase"] == 1 and w and not w & 0xFFFF, (U.st(), hex(w))
        U.ms(4000, lambda: U.state() == 3)
        start = [x for x in U.log if x[2] == "arm"]
        assert len(start) == 1 and U.lights()[8 + k] == red(uc), (U.log, [hex(x) for x in U.lights()])
        slot, at = start[0][1], start[0][0]
        assert U.full(slot) and b8(uc, ptr(uc, REC_SLOT, 0)) == slot and b8(uc, ptr(uc, FIXED, 0)) == 0xFF
        assert [(p, v) for p, a, v in U.dsp if a == THRESH] == [(at, 0)] and U.bar() == 0, (U.bar(), U.dsp)
        assert MONITOR not in [a for p, a, v in U.dsp], U.dsp
        U.pulses(8); U.pad(16 + (k + 1) % 4)                # the next loop's length, chosen while this one records
        U.ms(60000, lambda: U.state() != 3)
        stop = [x for x in U.log if x[2] == "stop"][0][0]
        note = [x for x in U.log if x[2] == "note" and x[1] == 0 and x[0] >= stop]
        assert stop - at == 96 * bars, (k, stop, at)
        assert note and note[0][0] == stop and note[0][3] == slot, (stop, note, slot)
        assert U.pos()[:2] == (k, 0) and U.chain() == k * 0x101 and b8(uc, ptr(uc, FIXED, 0)) == 2, (U.pos(), hex(U.chain()))
        assert len([v for p, a, v in U.dsp if p == stop and a == THRESH and v]) == 1 and all(v == MON_ON for p, a, v in U.dsp if a == MONITOR) and (stop, 0x371F2 + slot, 0x7FFFFF00) in U.dsp, U.dsp
        assert U.lights()[8 + k] == UN.lamp(uc, 0x43) and hits(uc, 0, k) == [0], (hex(U.lights()[8 + k]), hits(uc, 0, k))
        U.pulses(96 * bars * 2 + 2)
        n = [x[0] - stop for x in U.log if x[2] == "note" and x[1] == 0 and x[0] >= stop]
        assert n == [0, 96 * bars, 192 * bars], (k, n)
        assert own_speed(uc, U, 0, k), (hex(U.pitch), bytes(uc.mem_read(pats(uc, 0) + k * PAT_SZ, 8)))
        assert settings(uc, 0, k) == ((31, 0, 7, 0) if k == 3 else (15, 0, 3 + 2 * k, 0)), settings(uc, 0, k)
        print("      ", bars, "bars: recorded", stop - at, "pulses in slot", slot, "- plays at", n, "settings", settings(uc, 0, k), flush=True)
    check("a take starts on the bar, lasts 1, 2, 4 and 8 bars, plays on the pulse it ends at its own speed and then repeats", True)

    # ---- switching
    b = U.pos()[0]; U.pad(24)
    L = U.lights()
    assert U.chain() == 0 and U.pos()[0] == b and L[8] and L[8 + b], (b, U.pos(), hex(U.chain()), [hex(x) for x in L], [hits(uc, 0, i) for i in range(8)])
    at = U.pulse; U.ms(60000, lambda: U.pos()[0] == 0)
    check("a full loop plays after the pattern that plays ends", U.pos()[0] == 0 and U.pulse - at <= 96 * 8 and U.pos()[1] == 0, (U.pos(), U.pulse - at))

    # ---- cancel
    U.saved()
    U.pad(28); assert U.st()["phase"] == 1; U.pad(28)
    check("a second tap takes a waiting take away", U.st()["phase"] == 0 and unlit(uc, U.lights()[12]))
    stop = lambda p: (U.clear if BARS else U.pad)(p)  # noqa: E731  a take is thrown away
    U.pad(16 if not BARS else 17); U.pad(28); U.ms(4000, lambda: U.state() == 3); slot = U.st()["slot"]; U.pulses(20); U.card.clear()
    uc.mem_write(WRITER + 0x14, b"\0\0\0\0"); stop(28); U.ms(60)
    check("no delete while the card is written", U.state() != 3 and not U.card); uc.mem_write(WRITER + 0x14, b"\xff" * 4); U.ms(60)
    check("Clear + the loop that records stops it and deletes the piece" if BARS else "a tap on the loop that records stops it and deletes the piece", U.state() != 3 and U.card == [slot] and not hits(uc, 0, 4), (U.state(), U.card, slot))
    U.saved(); check("its slot is free", not U.full(slot))
    if BARS: U.pad(16)
    U.pad(28); uc.mem_write(WRITER + 0x14, b"\0\0\0\0"); U.pulses(200)
    check("no take while the card is written", U.st()["phase"] == 1)
    uc.mem_write(WRITER + 0x14, b"\xff\xff\xff\xff"); U.ms(8000, lambda: U.state() == 3); check("it starts at the next bar after that", U.state() == 3)
    U.pad(29); check("another empty loop is refused while one records", U.st()["phase"] == 2 and U.st()["bad"] != 0 and U.lights()[13] == red(uc), U.st())
    U.ms(20000, lambda: U.state() != 3)

    # ---- MIDI
    U.key(0, 62); check("key D4 plays loop 2", U.chain() == 0x101)
    U.key(0, 69); check("key A4 records loop 6", U.st()["phase"] == 1 and U.st()["p"] == 5); U.key(0, 69); check("the key again takes it away", U.st()["phase"] == 0)
    U.log.clear(); U.key(0, 61); U.key(1, 60)
    check("other keys and other tracks play notes", U.st()["phase"] == 0 and [x[1] for x in U.log if x[2] == "note"] == [0, 1], U.log)

    # ---- Clear
    for k in (0, 1):
        s = b8(uc, pats(uc, 0) + k * PAT_SZ + 5); U.card.clear(); U.clear(24 + k); U.ms(40); n = list(U.card); U.saved()
        check(f"Clear + loop {k + 1}: one press, the loop and its sample go", n == [s] and not hits(uc, 0, k) and not U.full(s) and unlit(uc, U.lights()[8 + k]), (n, s))
    s = b8(uc, pats(uc, 0) + 2 * PAT_SZ + 5); U.card.clear()
    uc.mem_write(pats(uc, 3) + 5 * PAT_SZ + 8 * 7, bytes([72, 6, 1, 100, 7, s, 0, 0])); U.clear(26); U.ms(40)
    check("a sample that another pattern plays stays", not U.card and U.full(s) and not hits(uc, 0, 2))
    call(uc, 0x08047AD8, u32(uc, 0x2003D380 + 12), 5)
    s = 1; uc.mem_write(pats(uc, 0) + 6 * PAT_SZ, bytes([72, 6, 1, 100, 7, s, 0, 0])); U.clear(30); U.ms(40)
    check("a sample that was not recorded here stays", not U.card and U.full(s) and not hits(uc, 0, 6))
    U.pad(16); U.pad(31); U.ms(4000, lambda: U.state() == 3); slot = U.st()["slot"]; U.clear(31); U.ms(40)
    check("Clear + the loop that records", U.state() != 3 and U.card == [slot] and U.st()["phase"] == 0); U.saved()

    if LP.get("mark"):
        def take(p):
            U.saved(); U.pad(16); U.pad(24 + p); U.ms(9000, lambda: U.state() == 3); s = U.st()["slot"]; U.ms(60000, lambda: U.state() != 3); U.saved(); U.card.clear(); return s
        def gone(p, s): U.clear(24 + p); U.ms(60); r = U.card == [s]; U.saved(); return r and not U.full(s) and not hits(uc, 0, p)
        def shown(): U.ms(60000, lambda: U.pos()[0] == 6); out2(uc)
        s = take(6); shown(); U.pad(0); U.pad(0); out2(uc)     # the stock places the step on release: the next frame
        at6 = pats(uc, 0) + 6 * PAT_SZ
        if KEEP:
            check("a step turned on in a loop plays the loop's sample at its own speed", hits(uc, 0, 6) == [0] and (b8(uc, at6), b8(uc, at6 + 5)) == (72, s), (hits(uc, 0, 6), b8(uc, at6), b8(uc, at6 + 5), s))
        else:
            assert hits(uc, 0, 6) == [0] and b8(uc, at6 + 5) == 255
        check("Clear + a loop with a new first step: its sample goes", gone(6, s), (U.card, s))
        s = take(6); shown(); U.pad(0); assert not hits(uc, 0, 6)
        if KEEP:
            L = U.lights()
            check("a loop with its step off keeps its pad lit", L[14] and L[14] != L[15] and L[14] != red(uc), [hex(x) for x in L[8:]])
            uc.mem_write(at6 + 8 * 4, bytes([60, 6, 1, 100, 7, 255, 0, 0])); out2(uc)
            check("... a step put on another place plays the loop too", (b8(uc, at6 + 32), b8(uc, at6 + 37)) == (72, s), (b8(uc, at6 + 32), b8(uc, at6 + 37)))
            uc.mem_write(at6 + 8 * 4, bytes(8)); out2(uc)
        check("Clear + a loop with its step off: its sample goes", gone(6, s), (U.card, s))
        s, was = take(6), b8(uc, samp(uc, 0)); uc.mem_write(samp(uc, 0), bytes([s]))
        check("Clear + a loop that its track has selected: its sample goes", gone(6, s), (U.card, s)); uc.mem_write(samp(uc, 0), bytes([was]))
        s, was = take(6), b8(uc, samp(uc, 3)); uc.mem_write(samp(uc, 3), bytes([s])); U.clear(30); U.ms(60)
        check("a sample that another track has selected stays", not U.card and U.full(s)); uc.mem_write(samp(uc, 3), bytes([was]))
        if KEEP:
            s = take(6); shown(); U.pad(0); U.saved(); U.card.clear(); U.pad(30); U.ms(60)
            check("a tap on a loop with its step off gives its step back and records nothing", hits(uc, 0, 6) == [0] and b8(uc, at6 + 5) == s and U.state() != 3 and U.st()["phase"] == 0 and U.full(s) and not U.card, (hits(uc, 0, 6), b8(uc, at6 + 5), s, U.st(), U.card))
            gone(6, s)
        else:
            s = take(6); shown(); U.pad(0); U.saved(); s2 = take(6); U.ms(60); U.saved()
            check("a new take in a loop with its step off: the old sample goes", s2 != s and not U.full(s) and U.full(s2), (s, s2)); gone(6, s2)

    if LP.get("over"):
        MODE, SRC, NEW, REC5, END = 0x16C0, 0x16C1, 0x16C2, 0x371D5, 0x800000
        q = lambda p, o: b8(uc, pats(uc, 0) + p * PAT_SZ + o)  # noqa: E731
        MARK, OLD = 8 * 31 + 5, 8 * 30 + 5
        phase = lambda: U.st()["phase"]  # noqa: E731
        def start(p):
            """overdub armed on loop p, which plays: to its first round"""
            U.saved(); U.od.clear(); U.log.clear(); U.card.clear(); U.over(); assert phase() == 3, U.st()
            U.ms(60000, lambda: phase() == 4); assert phase() == 4, U.st()
            return U.pulse, U.st()["slot"]
        a = take(5); U.pad(17)                              # 1 bar
        dark = [U.lights()[4]]; b = 96; lit = lambda: U.lights()[13 if TAP else 4]  # noqa: E731
        at, n = start(5)
        check("pad 21: overdub starts with the loop, in a new slot, with the old one as its source",
              U.bar() == 0 and n != a and U.od == [(at, SRC, a), (at, NEW, n), (at, MODE, 1)] and (not BARS or U.lv[-1] == (at, 0x16C8, 0)) and [x[1:] for x in U.log if x[2] == "arm"] == [(n, "arm")]
              and (dark == [0] or LP.get("dubs") and 0 < dark[0] < red(uc) or not TAP and lit() == red(uc) and 0 < dark[0] < red(uc)) and q(5, 5) == a, (U.od, U.log, a, n, hex(lit()), dark))
        U.pad(26); check("another loop does not record meanwhile", phase() == 4 and U.st()["bad"] != 0, U.st())
        U.log.clear(); U.pulses(b + 1)
        notes = [x for x in U.log if x[2] == "note"]
        check("the next round: the loop plays the new sample", notes == [(at + b, 0, "note", n)] and q(5, 5) == n and q(5, MARK) == n and q(5, OLD) == a and U.od[-1] == (at + b, MODE, 2), (notes, U.od, at))
        U.pulses(b); check("each round has its own number", U.od[-1] == (at + 2 * b, MODE, 3) and not [x for x in U.log if x[2] == "stop"], U.od)
        U.over(); L = lit(); assert phase() == 4 and U.state() == 3 and L & 0xFFFFFF, (U.st(), hex(L))
        U.pulses(b); U.ms(60)
        stop = [x for x in U.log if x[2] == "stop"]
        check("pad 21 again: the round ends, then the sample is saved", U.od[-3:] == [(at + 3 * b, MODE, END), (stop[0][0], MODE, 0), (stop[0][0], REC5, n)]
              and len(stop) == 1 and phase() == 0 and U.state() != 3 and not U.card and U.full(a) and U.full(n), (U.od, stop, U.st(), at))
        if LP.get("odpeak"):
            w = [i for i, (_, at_, v) in enumerate(U.dsp) if at_ == 0x371F2 + n and v == 0x7FFFFF00][-1:] + [i for i, (_, at_, v) in enumerate(U.dsp) if at_ == 0x372F9 and v & 0xFFFFFF != 0x300][-1:]
            check("... its peak word is full scale before the stop, so the stop does not make it louder", len(w) == 2 and w[0] < w[1], w)
        U.saved(); U.log.clear(); U.pulses(2 * b); check("it goes on from the new sample", [x[3] for x in U.log if x[2] == "note"] == [n, n], U.log)

        ud = lambda shift=False: (down(uc, SHIFT) if shift else None, down(uc, CLEAR), down(uc, DUP), out2(uc), up(uc, DUP), up(uc, CLEAR), up(uc, SHIFT) if shift else None, U.ms(17))  # noqa: E731
        ud(); check("undo brings the old loop back", q(5, 5) == a and q(5, MARK) == a and U.full(n) and not U.card, (q(5, 5), a, n))
        ud(True); check("redo brings the overdub back", q(5, 5) == n and q(5, MARK) == n, (q(5, 5), n))
        ud(); at, m = start(5); U.ms(60)
        check("overdub after an undo: the undone sample goes", m not in (a, n) and phase() == 4, (m, a, n)); U.pulses(b); U.over(); U.pulses(b); U.ms(100)
        check("... when the recorder is free", U.card == [n] and q(5, 5) == m and q(5, OLD) == a, (U.card, n)); U.saved(); assert not U.full(n)
        at, k = start(5); U.pulses(b); U.over(); U.pulses(b); U.ms(100)
        check("the next overdub: the sample before the last one goes", U.card == [a] and (q(5, 5), q(5, OLD)) == (k, m), (U.card, a, m, k)); U.saved()

        U.card.clear(); U.clear(29); U.ms(100); first = list(U.card); U.saved(); U.ms(60)
        check("Clear + an overdubbed loop: both its samples go", sorted(U.card) == sorted([k, m]) and not hits(uc, 0, 5) and first, (U.card, k, m)); U.saved()

        # the first round does not end: nothing is kept
        a = take(5); at, n = start(5); U.pulses(20); U.go(False); U.ms(60)
        check("Stop in the first round: the old loop stays, the piece goes", phase() == 0 and q(5, 5) == a and U.card == [n] and U.od[-1][1:] == (MODE, 0), (U.st(), U.od, U.card)); U.saved()
        U.go(); U.pulses(5); at, n = start(5); U.pulses(b + 20); U.go(False); U.ms(60)
        check("Stop later: the layers so far are saved", phase() == 0 and q(5, 5) == n and not U.card and [x[1:] for x in U.od[-3:]] == [(MODE, END), (MODE, 0), (REC5, n)], (U.st(), U.od, U.card)); U.saved()

        # armed, and away from it
        U.go(); U.pulses(5); U.over(); assert phase() == 3; U.over(); check("pad 21 two times before the start: nothing", phase() == 0)
        c = take(6); at, n2 = start(6); U.pulses(b + 4); U.pad(29); U.pulses(b); U.ms(60)
        check("another loop chosen: the overdub ends with the round", phase() == 0 and q(6, 5) == n2 and U.od[-1] [1:] == (REC5, n2) and U.chain() == 0x505, (U.st(), U.od)); U.saved()
        U.pad(30); U.pulses(200); U.over(); U.pad(29); U.ms(60000, lambda: phase() != 3); check("another loop chosen before the start: no overdub", phase() == 0); U.saved()

        # while a loop records
        for p in (5, 6): U.clear(24 + p); U.ms(100); U.saved(); U.ms(40); U.saved(); U.ms(40); U.saved()
        U.pad(29); U.ms(9000, lambda: U.state() == 3); s = U.st()["slot"]
        if not TAP: U.over(); assert phase() == 2
        uc.mem_write(WRITER + 0x14, b"\0\0\0\0"); U.ms(60000, lambda: U.state() != 3)
        if TAP: U.over()
        check("overdub on a loop that the card still saves: it waits" if TAP else "pad 21 while a loop records: it plays, overdub waits", phase() == 3 and q(5, 5) == s, U.st()); U.pulses(2 * b)
        check("... for the card", phase() == 3); U.saved(); U.ms(60000, lambda: phase() == 4); n = U.st()["slot"]; check("... and then starts", phase() == 4 and U.st()["p"] == 5)
        U.card.clear(); U.clear(29); U.ms(120); U.saved(); U.ms(60); U.saved()
        check("Clear + the loop in its first round: all goes", phase() == 0 and not hits(uc, 0, 5) and sorted(set(U.card)) == sorted([s, n]), (U.st(), U.card, s, n))
        a = take(5); at, n = start(5); U.pulses(b + 5); U.card.clear(); U.clear(29); U.ms(120); U.saved(); U.ms(60); U.saved(); U.ms(60); U.saved()
        check("Clear + the loop in a later round: all goes", phase() == 0 and not hits(uc, 0, 5) and sorted(set(U.card)) == sorted([a, n]), (U.st(), U.card, a, n))
        a = take(5); at, n = start(5); U.pulses(b + 5); load(uc); check("a project loads: the overdub ends and is saved", phase() == 0 and [x[1:] for x in U.od[-2:]] == [(MODE, 0), (REC5, n)], U.od); U.saved()
        for p in (5, 6, 7): call(uc, 0x08047AD8, u32(uc, 0x2003D380), p)

    if TAP:
        b = 96
        def colours(k, n=80):
            """a loop's light over n frames: the brightest of its red frames and of its track-colour frames"""
            got = [0, 0]
            for j in range(n):
                uc.mem_write(0x20003974 + 4 * 0x0A, struct.pack('<I', abs(j * 16 % 510 - 255)))
                v = U.lights()[8 + k]; i = int(v & 0xFFFF != 0); got[i] = max(got[i], v >> 16); U.ms(17)
            return got
        a = take(5); U.pad(16); steady = U.lights()[13]
        check("a loop that plays: its track's colour, pad 21 dark (or record then overdub off)", steady & 0xFFFF and (U.lights()[4] == 0 or LP.get("dubs") and 0 < U.lights()[4] < red(uc)), hex(steady))
        U.go(False); U.ms(60); U.pad(29); check("stopped: a tap on the chosen loop: overdub waits for Play", phase() == 3); c_ = colours(5)
        if NEXT: check("... it pulses red", c_[1] == 0 and c_[0] > .9 * (steady >> 16), c_)
        else: check("... it pulses in the track's colour, no red", c_[0] == 0 and c_[1] > .9 * (steady >> 16), c_)
        U.go(); U.ms(400, lambda: phase() == 4); check("... and starts with the first pulse", phase() == 4 and U.pulse % b <= 1 or U.bar() <= 1, (U.pulse, U.bar()))
        c_ = colours(5, 34); check("it overdubs: the track's colour and red in turn", min(c_) > .9 * (steady >> 16), c_)
        U.pad(29); assert U.st()["end"] == 1; c_ = colours(5, 34); check("the last round: the track's colour only", c_[0] == 0 and c_[1], c_)
        U.pad(29); check("one more tap: it goes on", U.st()["end"] == 0 and phase() == 4); U.pad(29)
        U.ms(60000, lambda: phase() == 0); U.ms(60); U.saved(); n = q(5, 5); check("the overdub is in the loop", n != a and q(5, OLD) == a and U.full(n), (n, a))
        # the key
        U.log.clear(); U.key(0, 69); U.ms(40); check("the loop's key: overdub waits", phase() == 3 and U.st()["p"] == 5); U.ms(60000, lambda: phase() == 4); U.key(0, 69); assert U.st()["end"] == 1
        U.ms(60000, lambda: phase() == 0); U.ms(60); m = q(5, 5); check("the key again: it ends", m != n and q(5, OLD) == n, (m, n)); U.saved()
        ud(); check("undo after the key's overdub", q(5, 5) == n, (q(5, 5), n)); U.saved()
        # other loops
        take(6)
        if NEXT:
            U.ms(60000, lambda: U.bar() == 20); U.pad(29); c_ = colours(5, 34); check("a loop that plays next: the track's colour", c_[0] == 0 and c_[1], c_); U.ms(60000, lambda: U.pos()[0] == 5)
            U.ms(60000, lambda: U.pos()[0] == 5 and U.bar() == 10); U.pad(30); U.pad(30); assert phase() == 3 and U.chain() == 0x606; c_ = colours(6, 34)
            check("tapped again: it pulses red", c_[1] == 0 and c_[0], c_); U.pad(30); check("a third tap: no overdub, it still plays next", phase() == 0 and U.chain() == 0x606)
            U.pad(30); U.od.clear(); U.log.clear(); s6 = q(6, 5); U.ms(60000, lambda: phase() == 4); at = U.pulse; U.pulses(3)
            check("... a fourth: it overdubs from its first pass", U.bar() == 3 and U.pos()[0] == 6 and [x for x in U.log if x[2] == "note"] == [(at, 0, "note", s6)] and (at, SRC, s6) in U.od, (at, U.log, U.od, U.pos()))
            U.pulses(b + 2); check("... and plays the layer in the next round", [x[3] for x in U.log if x[2] == "note"] == [s6, q(6, 5)] and q(6, 5) != s6, U.log); U.pad(30); U.ms(60000, lambda: phase() == 0); U.ms(60); U.saved()
            U.pad(29); U.ms(60000, lambda: U.pos()[0] == 5); U.pad(29); assert phase() == 3
        else:
            U.pad(29); U.pad(29); check("a loop that plays next, tapped again: no overdub", phase() == 0 and U.chain() == 0x505); U.ms(60000, lambda: U.pos()[0] == 5); U.pad(29); assert phase() == 3
        U.pad(30); check("another loop before the start: no overdub", phase() == 0 and U.chain() == 0x606)
        U.ms(60000, lambda: U.pos()[0] == 6); U.pad(30); U.ms(60000, lambda: phase() == 4); U.pad(29); U.pad(30); check("away and back in one round: the overdub goes on", U.chain() == 0x606 and U.st()["end"] == 0 and phase() == 4, U.st())
        U.pad(29); U.pad(29); check("the loop that plays next, tapped again: this one ends with its round", phase() == 4 and U.chain() == 0x505, U.st()); U.ms(60000, lambda: phase() == 0); U.ms(60); U.saved()
        call(uc, 0x08047AD8, u32(uc, 0x2003D380), 7); U.pad(31); U.ms(9000, lambda: U.state() == 3); U.pad(29); check("a loop records, a tap on another one: it plays next", U.chain() == 0x505 and phase() == 2 or U.st()["bad"] & 63 == 5, U.st()); U.clear(31); U.ms(60); U.saved()
        for p in (5, 6, 7): U.clear(24 + p); U.ms(100); U.saved(); U.ms(60); U.saved()
        for p in (5, 6, 7): call(uc, 0x08047AD8, u32(uc, 0x2003D380), p)

    if BARS:
        q = lambda p, o: b8(uc, pats(uc, 0) + p * PAT_SZ + o)  # noqa: E731
        ON_, TRK = 0x16C9, 0x16C8
        def rec(p, length=None):
            """a take on loop p, to its first pulse; length 0-3, None = open"""
            U.saved(); U.pad(16 + (length or 0))
            if length is None: U.pad(16, True)
            U.lv.clear(); U.dsp.clear(); U.log.clear(); U.card.clear(); U.pad(24 + p); U.ms(9000, lambda: U.state() == 3); return U.pulse, U.st()["slot"]
        def end(): U.ms(90000, lambda: U.state() != 3); return U.pulse
        wipe = lambda p: (U.clear(24 + p), U.ms(60), U.saved(), U.ms(60), U.saved())  # noqa: E731
        for p in (4, 5, 6): wipe(p)
        U.pad(18); on = U.lights()[:4]; U.pad(18, True); off = U.lights()[:4]; v = U.blk()[2]; U.pad(18)
        check("the lit length again: no set length, all four dim; once more: it is back", on[2] > on[0] and len(set(off)) == 1 and off[0] == on[0] and v == 13 and U.blk()[2] == 5, (on, off, v, U.blk()[2]))
        got = {}
        # a tap in beat 2 of the last bar: with beats the take ends with that beat while it is at most 16 beats, else with the bar
        size = {1: 48, 2: 144, 3: 240, 5: 480, 7: 672} if BEATS_ else {k: 96 * k for k in (1, 2, 3, 5, 7)}
        for bars in (1, 2, 3, 5, 7):
            at, slot = rec(5); U.pulses(96 * (bars - 1) + 40); steady = U.lights()[13] == red(uc); U.pad(29); L = U.lights()[13]
            stop_ = end(); got[bars] = stop_ - at, settings(uc, 0, 5), U.pos()[:1] if PUNCH else U.pos()[:2]
            plays = [q(5, 8 * i + 5) for i in hits(uc, 0, 5)]     # punched in: the loop's step is the beat it started on
            assert steady and (L & 0xFFFF != 0) == NEXT and plays == [slot] and U.full(slot), (bars, steady, hex(L), plays, slot)
            U.log.clear(); U.pulses(size[bars] * 2); n = [x[0] - stop_ for x in U.log if x[2] == "note" and x[1] == 0]
            assert [x for x in n if x] == [size[bars], 2 * size[bars]], (bars, n); wipe(5)
        want = {1: (15, 0, 3, 0), 2: (15, 0, 5, 0), 3: (11, 0, 7, 0), 5: (19, 0, 7, 0), 7: (27, 0, 7, 0)}
        if BEATS_:
            want.update({1: (7, 0, 3, 0), 2: (11, 0, 5, 0), 3: (19, 0, 5, 0)})
        check("tap again: the take ends with its beat (up to 16 beats) and plays: 2, 6 and 10 beats, then 5 and 7 bars" if BEATS_ else "tap again: the take ends with its bar and plays, for 1, 2, 3, 5 and 7 bars",
              all(got[k] == (size[k], want[k], (5,) if PUNCH else (5, 0)) for k in want), got)
        if BEATS_:
            got = {}
            for k, beats, sets in ((10, 1, (3, 0, 3, 0)), (53, 3, (11, 0, 3, 0)), (77, 4, (15, 0, 3, 0)), (100, 5, (9, 0, 5, 0)), (24 * 17 + 5, 20, (19, 0, 7, 0))):
                at, slot = rec(5); U.pulses(k); U.pad(29); stop_ = end()
                U.log.clear(); U.pulses(48 * beats + 2); n = [x[0] - stop_ for x in U.log if x[2] == "note" and x[1] == 0]
                got[beats] = (stop_ - at, settings(uc, 0, 5), n[:3])
                if beats != 20:
                    wipe(5)
            check("beats: a tap in beat 1, 3, 4 and 5 ends the take with that beat; in beat 18 with the bar", all(got[b] == (24 * b, st, [24 * b, 48 * b]) for b, st in ((1, (3, 0, 3, 0)), (3, (11, 0, 3, 0)), (4, (15, 0, 3, 0)), (5, (9, 0, 5, 0)), (20, (19, 0, 7, 0)))), got)
            wipe(5)
            # overdub on a loop of 3 beats: from its start, one round each 72 pulses
            at, a = rec(5); U.pulses(53); U.pad(29); stop_ = end(); U.saved(); U.pulses(10)
            U.od.clear(); U.log.clear(); U.over(); U.ms(60000, lambda: U.st()["phase"] == 4); o = U.pulse
            first = [x for x in U.log if x[2] == "note" and x[1] == 0 and x[0] == o]; n = U.st()["slot"]
            check("beats: overdub on a 3-beat loop starts with the loop", (o - stop_) % 72 == 0 and [x[3] for x in first] == [a] and U.od[:3] == [(o, 0x16C1, a), (o, 0x16C2, n), (o, 0x16C0, 1)], (o - stop_, first, U.od))
            U.log.clear(); U.pulses(73)
            check("beats: ... the next round 72 pulses later plays the new sample", U.od[-1] == (o + 72, 0x16C0, 2) and [x[:4] for x in U.log if x[2] == "note" and x[1] == 0] == [(o + 72, 0, "note", n)], (U.od, U.log))
            U.over(); U.pulses(80); U.ms(60)
            check("beats: ... a tap ends it with that round", U.od[-3][:3] == (o + 144, 0x16C0, 0x800000) and U.st()["phase"] == 0 and U.full(n), U.od[-3:]); U.saved()
            # a switch from the 3-beat loop to a 1-bar loop waits for the bar
            at, b1 = rec(6, 0); end(); U.saved(); U.pad(29); U.ms(60000, lambda: U.pos()[0] == 5); U.pulses(30)
            U.pad(30); L = U.lights()
            waits = U.st()["phase"] == 0 and U.chain() == 0x505 and L[14] & 0xFFFFFF and L[14] != L[13]
            U.log.clear(); U.ms(60000, lambda: any(x[2] == "note" and x[3] == b1 for x in U.log)); sw = [x[0] for x in U.log if x[2] == "note" and x[3] == b1][0]
            bar0 = U.pulse - U.bar()
            check("beats: another loop waits for the next bar, and starts on it", waits and (sw - bar0) % 96 == 0 and U.chain() == 0x606, (waits, sw - bar0, hex(U.chain()), [hex(x) for x in L[12:16]]))
            U.ms(60000, lambda: U.pos()[0] == 6); U.pad(29); U.ms(60000, lambda: U.pos()[0] == 5); U.pulses(30)
            U.pad(30); U.pad(29); U.log.clear(); U.pulses(200)
            check("beats: the playing loop tapped again: the switch is taken away", U.chain() == 0x505 and not [x for x in U.log if x[2] == "note" and x[3] == b1], (hex(U.chain()), U.log[:4]))
            U.pad(30); U.go(False); U.ms(40); U.go(); U.pulses(300)
            check("beats: Stop takes a waiting switch away", U.pos()[0] == 5, U.pos())
            U.pad(30); U.pad(30); U.log.clear(); U.ms(60000, lambda: U.st()["phase"] == 4); o = U.pulse
            check("beats: two taps on the waiting loop: it overdubs from the bar where it starts", (o - (U.pulse - U.bar())) % 96 == 0 and U.st()["p"] == 6 and [x[3] for x in U.log if x[2] == "note" and x[0] == o] == [b1], (U.st(), U.log[-3:], b1, q(5, 5), q(6, 5), q(6, 8 * 31 + 5)))
            U.pulses(96); U.over(); U.pulses(100); U.ms(60); U.saved()
            for p in (5, 6): wipe(p)
            U.source = 1; at, slot = rec(5); U.pulses(53); U.pad(29); x = end(); U.source = 0
            check("beats: a Resample take gets louder one pulse before it ends on a beat", x - at == 72 and U.lv[-1] == (x - 1, ON_, 1), (x - at, U.lv[-4:])); wipe(5)
        if PUNCH:
            def punch(p, pb, beats):
                """an open take on loop p, tapped after pulse pb of a bar, for that many beats: (where it started in the bar, its stop, slot)"""
                U.saved(); U.pad(16); U.pad(16, True); U.ms(60000, lambda: U.bar() == pb); U.pad(24 + p)
                U.ms(9000, lambda: U.state() == 3); where, at, slot = U.bar(), U.pulse, U.st()["slot"]
                U.pulses(24 * beats - 12); U.pad(24 + p); stop_ = end(); return where, at, stop_, slot
            def notes(slot, n): U.log.clear(); U.pulses(n); return [x[0] for x in U.log if x[2] == "note" and x[3] == slot]
            where, at, stop_, a = punch(5, 30, 4); bar0 = U.pulse - U.bar(); n = notes(a, 200)
            check("punch-in: no set length starts on the next beat", where == 48 and (at - bar0) % 96 == 48, (where, (at - bar0) % 96))
            check("punch-in: 4 beats from beat 3 make a 1-bar loop with its step on beat 3, on the bars",
                  hits(uc, 0, 5) == [8] and settings(uc, 0, 5) == (15, 0, 3, 0) and stop_ - at == 96 and [(x - bar0) % 96 for x in n] == [48, 48] and n[1] - n[0] == 96, (hits(uc, 0, 5), settings(uc, 0, 5), stop_ - at, [(x - bar0) % 96 for x in n]))
            U.od.clear(); U.log.clear(); U.over(); U.ms(60000, lambda: U.st()["phase"] == 4); o = U.pulse; m = U.st()["slot"]
            first = [x[3] for x in U.log if x[2] == "note" and x[0] == o]
            check("punch-in: its overdub starts when its step plays", (o - bar0) % 96 == 48 and first == [a] and U.od[:3] == [(o, 0x16C1, a), (o, 0x16C2, m), (o, 0x16C0, 1)], ((o - bar0) % 96, first, U.od[:3]))
            U.pulses(97); check("punch-in: ... and a round is one bar from there", U.od[-1] == (o + 96, 0x16C0, 2), U.od[-2:])
            U.over(); U.pulses(110); U.ms(60); U.saved(); check("punch-in: ... a tap ends it with that round", U.st()["phase"] == 0 and (o + 192, 0x16C0, 0x800000) in U.od, U.od[-3:])
            wipe(5)
            where, at, stop_, a = punch(5, 70, 8); bar0 = U.pulse - U.bar(); n = notes(a, 400)
            check("punch-in: 8 beats from beat 4 make 2 bars with the step on beat 4", where == 72 and hits(uc, 0, 5) == [6] and settings(uc, 0, 5) == (15, 0, 5, 0) and [(x - bar0) % 192 for x in n] == [n[0] - bar0 - (n[0] - bar0) // 192 * 192] * len(n) and (n[0] - bar0) % 96 == 72 and n[1] - n[0] == 192, (where, hits(uc, 0, 5), settings(uc, 0, 5), [(x - bar0) % 96 for x in n]))
            wipe(5)
            where, at, stop_, a = punch(5, 10, 3); n = notes(a, 160)
            check("punch-in: 3 beats from beat 2 are a loop of beats: its step is the first, it starts where the take ends", where == 24 and hits(uc, 0, 5) == [0] and n and n[0] == stop_ + 72 and n[1] - n[0] == 72, (where, hits(uc, 0, 5), n[:3], stop_))
            # a punched-in loop that waits for the bar, tapped two times: it overdubs from its step
            b6 = punch(6, 30, 4)[3]; U.saved(); U.pad(29); U.ms(60000, lambda: U.pos()[0] == 5); U.pulses(30)
            U.pad(30); U.pad(30); U.od.clear(); U.log.clear(); U.ms(60000, lambda: U.st()["phase"] == 4); o = U.pulse; bar0 = U.pulse - U.bar()
            check("punch-in: a punched-in loop after a loop of beats overdubs from its step, not from the bar", (o - bar0) % 96 == 48 and U.st()["p"] == 6 and [x[3] for x in U.log if x[2] == "note" and x[0] == o] == [b6], ((o - bar0) % 96, U.st(), U.log[-3:]))
            U.pulses(96); U.over(); U.pulses(110); U.ms(60); U.saved()
            for p in (5, 6): wipe(p)
            U.saved(); U.pad(16); U.ms(60000, lambda: U.bar() == 30); U.pad(29); U.ms(9000, lambda: U.state() == 3)
            check("punch-in: a set length still starts on the bar", U.bar() == 0, U.bar()); U.clear(29); U.ms(60); U.saved()
        if LP.get("dubs"):
            MODE, SRC, NEW, REC5, END = 0x16C0, 0x16C1, 0x16C2, 0x371D5, 0x800000
            U.saved(); off = U.lights()[4]; U.pad(20); on = U.lights()[4]; v = U.blk()[2]; U.pad(17); kept = U.blk()[2]; U.pad(20); back = U.blk()[2]
            check("pad 21: record then overdub on (green) and off (dim red); a length pad keeps it", v & 16 and on == UN.lamp(uc, 0x1E) and off != on and off != 0 and kept & 16 and kept & 6 == 2 and not back & 16, (hex(off), hex(on), v, kept, back))
            U.pad(20)
            at, a = rec(5, 0); U.od.clear(); U.pulses(97)
            st, nts = U.st(), [x for x in U.log if x[2] == "note" and x[1] == 0]
            check("on: a 1-bar take goes on as an overdub of its own slot from the loop's first pass, the recorder still on",
                  st["phase"] == 4 and st["slot"] == a and U.state() == 3 and not [x for x in U.log if x[2] == "stop"] and U.od[:3] == [(at + 96, SRC, a), (at + 96, NEW, a), (at + 96, MODE, 2)]
                  and [x[0] for x in nts] == [at + 96] and nts[0][3] == a, (st, U.state(), U.od, nts, at))
            U.pulses(96); check("... the next round is round 3, on the bar", U.od[-1] == (at + 192, MODE, 3), U.od[-3:])
            U.pad(29); U.pulses(100); U.ms(60); U.saved()
            w = [i for i, (_, at_, v_) in enumerate(U.dsp) if at_ == 0x371F2 + a and v_ == 0x7FFFFF00][-1:] + [i for i, (_, at_, v_) in enumerate(U.dsp) if at_ == 0x372F9 and v_ & 0xFFFFFF != 0x300][-1:]
            check("... a tap ends it with that round, then the take stops and is saved, full scale first",
                  (at + 288, MODE, END) in U.od and U.st()["phase"] == 0 and U.state() != 3 and U.full(a) and len(w) == 2 and w[0] < w[1] and q(5, 5) == a, (U.od[-4:], U.st(), w))
            U.log.clear(); U.pulses(200); check("... and the loop plays on", [x[3] for x in U.log if x[2] == "note" and x[1] == 0] == [a, a], U.log[-4:]); wipe(5)
            at, a = rec(5); U.pulses(53); U.pad(29); U.ms(9000, lambda: U.st()["phase"] == 4); o = U.pulse
            U.pulses(73); check("on, no set length: 3 beats go on as an overdub, a round each 3 beats", o - at == 72 and U.od[-1] == (o + 72, MODE, 3), (o - at, U.od[-3:]))
            U.pad(29); U.pulses(80); U.ms(60); U.saved(); check("... a tap ends it", U.st()["phase"] == 0 and U.full(a) and settings(uc, 0, 5)[:3] == (11, 0, 3), (U.st(), settings(uc, 0, 5))); wipe(5)
            U.pad(20); U.source = 1; at, a = rec(5, 0); U.pulses(95); U.ms(3); U.pad(20); U.pulses(5); U.source = 0
            check("Resample made louder, then pad 21 on in its last pulse: the take stops as before", U.st()["phase"] == 0 and U.full(a), U.st()); U.pad(20); wipe(5)
            U.saved(); U.pad(16); U.pad(16, True); U.ms(60000, lambda: U.bar() == 10); U.pad(29); U.ms(9000, lambda: U.state() == 3); a = U.st()["slot"]
            U.pulses(24 * 18 + 5); U.rec = 0x7F0000; end(); bar0 = U.pulse - U.bar(); n = notes(a, 800)
            check("punch-in: the pack gets full in beat 19: 4 bars stay, the step on beat 2, on the bars", hits(uc, 0, 5) == [1] and settings(uc, 0, 5) == (15, 0, 7, 0) and {(x - bar0) % 96 for x in n} == {24} and n[1] - n[0] == 384, (hits(uc, 0, 5), settings(uc, 0, 5), [(x - bar0) % 96 for x in n], [x - n[0] for x in n]))
            wipe(5)
        if NEXT:
            def twice(p):
                """two taps on loop p, which does not play: the overdub's first pulse and the notes on it; None = it still waits after 4 bars"""
                U.log.clear(); U.pad(24 + p); U.pad(24 + p); U.ms(8000 * (1 + (q(5, 5) < 128)), lambda: U.st()["phase"] == 4); at = U.pulse; U.pulses(1)
                return (at, [x[3] for x in U.log if x[:3] == (at, 0, "note")]) if U.st()["phase"] == 4 else None
            rec(6, 0); end(); U.saved(); s6 = q(6, 5); rec(5, 2); e = end(); U.saved(); U.pulses(30); x = twice(6)
            check("a 4-bar loop plays, another is tapped two times in bar 1: overdub starts at the switch, after bar 4", x and (x[0] - e) % 384 == 0 and x[1] == [s6], (x, e, s6)); U.pad(30); U.ms(60000, lambda: U.st()["phase"] == 0); U.ms(60); U.saved()
            s6 = q(6, 5); at = pats(uc, 0) + 7 * PAT_SZ; uc.mem_write(at, bytes([72, 6, 1, 100, 7, 1, 0, 0])); uc.mem_write(at + 0x100, bytes([13]))
            U.pad(31); U.ms(90000, lambda: U.pos()[0] == 7); U.pulses(5); x = twice(6)
            check("after a pattern of 14 steps: no overdub out of step with the loop", x is None and U.st()["phase"] == 3 or x and x[1] == [s6], (x, s6, U.st())); U.pad(30)
            U.clear(30); U.ms(120); U.saved(); U.ms(60); U.saved(); wipe(5); call(uc, 0x08047AD8, u32(uc, 0x2003D380), 7); call(uc, 0x08047AD8, u32(uc, 0x2003D380), 6)
        at, slot = rec(5); check("no tap: it ends after 8 bars", end() - at == 768 and settings(uc, 0, 5) == (31, 0, 7, 0), settings(uc, 0, 5)); wipe(5)
        at, slot = rec(5, 2); U.pulses(100); U.pad(29); U.pulses(20); U.pad(29); check("tapped two times more: the set length again", end() - at == 384); wipe(5)
        at, slot = rec(5, 2); U.pulses(95); U.pad(29); x = end() - at; check("a tap after the last pulse of a bar: the next bar ends it", x in (96, 192), x); wipe(5)
        # the unit's own sound
        check("the inputs: no gain", not [x for x in U.lv if x[1:] == (ON_, 1)])
        U.source = 1
        for peak, word in ((0x40000, 0x700000), (0x200000, 63 << 16), (0x7F0000, 32 << 15)):
            U.peak = peak; at, slot = rec(5, 0); x = end()
            pk = [(p, v >> 8) for p, a, v in U.dsp if a == 0x371F2 + slot]
            assert U.lv[-4:] == [(x - 1, ON_ + 1, slot), (x - 1, ON_ + 2, word), (x - 1, ON_ + 3, 0), (x - 1, ON_, 1)] and pk == ([(x - 1, 0x122000)] if peak < 0x122000 else []), (x, [tuple(map(hex, y)) for y in U.lv], pk)
            wipe(5)
        check("Resample: the gain goes out one pulse before the stop, and the peak word is not lowered", True)
        at, slot = rec(5, 0); U.ms(9000, lambda: (ON_, 1) in [x[1:] for x in U.lv]); U.clear(29); U.ms(60)
        check("... and is taken back when the take is thrown away", U.lv[-1][1:] == (ON_, 0) and U.card == [slot], (U.lv, U.card)); U.saved(); U.source = 0
        # the pack runs out of time
        at, slot = rec(5, 3); U.pulses(96 * 3 + 30); U.rec = 0x7F0000; x = end()
        check("the pack gets full in bar 4: the loop has 3 bars and plays", x - at == 384 and settings(uc, 0, 5) == (11, 0, 7, 0) and q(5, 5) == slot and U.full(slot) and U.st()["bad"] & 1, (x - at, settings(uc, 0, 5), U.st())); wipe(5)
        at, slot = rec(5, 3); U.pulses(30); U.rec = 0x7F0000; end(); U.ms(60)
        check("... in bar 1: nothing is kept", not hits(uc, 0, 5) and U.card == [slot] and U.st()["phase"] == 0, (U.card, slot)); U.saved()
        at, a = rec(5, 0); end(); U.saved(); U.ms(400); U.free = 12; U.over(); U.ms(9000, lambda: U.st()["phase"] != 3); L = U.lights()
        check("overdub with too little time left: refused, only its own loop flashes" if TAP else "overdub with too little time left: refused, pad 21 flashes and the loops do not", U.st()["phase"] == 0 and (L[13] == red(uc) and red(uc) not in L[8:13] + L[14:] if TAP else L[4] == red(uc) and red(uc) not in L[8:]) and q(5, 5) == a, ([hex(v) for v in L], U.st())); U.free = 13
        U.ms(500); U.over(); U.ms(9000, lambda: U.st()["phase"] != 3); check("... with just enough: it starts", U.st()["phase"] == 4, U.st()); U.free = 2000
        n = U.st()["slot"]; U.card.clear(); U.pulses(30); U.rec = 0x7F0000; U.pulses(96); U.ms(60)
        check("the pack gets full in the first round: the old loop stays", U.st()["phase"] == 0 and q(5, 5) == a and U.card == [n], (U.st(), U.card, n)); U.saved(); wipe(5)
        uc.mem_write(pats(uc, 0) + 6 * PAT_SZ + 16, bytes([72, 6, 1, 100, 7, 255, 0, 0])); U.pad(30); U.ms(60000, lambda: U.pos()[0] == 6); U.ms(500); U.over()
        check("a tap on a pattern of plain steps: nothing" if TAP else "pad 21 on a pattern without a loop: it flashes", (red(uc) not in U.lights()[8:] if TAP else U.lights()[4] == red(uc)) and U.st()["phase"] == 0); call(uc, 0x08047AD8, u32(uc, 0x2003D380), 6); call(uc, RELOAD, u32(uc, 0x2003D380)); U.pad(16)
        for p in (5, 6, 7): call(uc, 0x08047AD8, u32(uc, 0x2003D380), p)

    # ---- Record on, Undo, a page over the view
    uc.mem_write(r0(uc, 0x0803FD26, C.TRANSPORT, 1), b"\1"); call(uc, 0x0803FBEC, C.TRANSPORT)
    raw_ = lambda: bytes(uc.mem_read(pats(uc, 0), 8 * PAT_SZ)); d = raw_(); smp = b8(uc, samp(uc, 0))  # noqa: E731
    for p in (24, 27, 16, 20, 20) + ((24,) if NEXT else (27, 24)):     # NEXT: a second tap on the full loop is an overdub
        pad(uc, p); U.ms(30); unpad(uc, p); U.ms(30)
    check("Record on: the looper's pads write no steps and change no sample", raw_() == d and b8(uc, samp(uc, 0)) == smp and U.st()["phase"] == 0, U.st())
    uc.mem_write(r0(uc, 0x0803FD26, C.TRANSPORT, 1), b"\0"); call(uc, 0x0803FBEC, C.TRANSPORT)
    U.pad(29); U.pad(29)
    uc.mem_write(pats(uc, 0) + 6 * PAT_SZ + 16, bytes([72, 6, 1, 100, 7, 255, 0, 0])); d = raw_(); U.pad(30); U.ms(60000, lambda: U.pos()[0] == 6); out2(uc)
    U.clear(30); assert not hits(uc, 0, 6); UN.undo(uc); check("Undo brings a cleared pattern of steps back", raw_() == d, hits(uc, 0, 6))
    U.clear(30); on = tail(uc) + LP["blk_off"] + 2
    page = ET.SLOT + T.O_OPEN; was = b8(uc, page); uc.mem_write(page, b"\1"); a = U.lights(); v = b8(uc, on); uc.mem_write(on, b"\0"); b_ = U.lights(); uc.mem_write(on, bytes([v]))
    U.pad(30); U.pad(17)
    check("the Track Parameter Editor over the looper: its own lights and pads", a == b_ and any(a) and U.st()["phase"] == 0 and b8(uc, on) == v, ([hex(x) for x in a], [hex(x) for x in b_]))
    uc.mem_write(page, bytes([was]))

    # ---- Stop
    U.pad(31); U.ms(4000, lambda: U.state() == 3); slot = U.st()["slot"]; U.card.clear(); U.go(False); U.ms(40)
    check("Stop ends a take and deletes it", U.state() != 3 and U.card == [slot] and U.st()["phase"] == 0, (U.state(), U.card, slot, U.st())); U.saved()
    U.pad(27); check("stopped: a full loop is chosen at once", U.chain() == 0x303 and U.pos()[0] == 3, (hex(U.chain()), U.pos()))
    U.pad(24); U.ms(300); check("stopped: an empty loop waits for Play", U.st()["phase"] == 1 and U.state() != 3)
    U.log.clear(); p0 = U.pulse; U.go(); U.ms(200, lambda: U.state() == 3)
    a = [x for x in U.log if x[2] == "arm"]; check("it records from the first pulse of Play", a and a[0][0] - p0 <= 1, (a, p0))
    U.ms(20000, lambda: U.state() != 3); check("and plays", hits(uc, 0, 0) == [0] and U.pos()[:2] == (0, 0))

    # ---- no room
    for i in range(4): uc.mem_write(ptr(uc, FULL, i), b"\xff" * 4)
    U.pad(29); check("no empty sample slot: refused", U.st()["phase"] == 0 and U.lights()[13] == red(uc))

    # ---- wipe, duplicate, load, the FX track
    U.go(False); ready(uc); U.pad(18); want = U.blk()[2]
    r = r0(uc, int(REP["trackdup"]["labels"]["c_td_copy"], 16), 0, 2); check("Duplicate track copies the switch and length", r == 1 and U.blk()[4] == want == 5, (r, U.blk()))
    call(uc, int(LP["labels"]["c_lp_wipe"], 16), 2); check("Clear + track: off", U.blk()[4] == 0 and U.blk()[2] == want)
    fx = r0(uc, int(REP["gfxmix"]["labels"]["c_gx_autofx"], 16))
    if fx < 8:
        sel(uc, fx); o = U.switch(); check("the Grid FX track has no looper", U.blk()[2 + fx] == 0 and not o[29]); sel(uc, 0)
    load(uc); check("a project load keeps the block", U.blk()[2] == want and U.st()["phase"] == 0)
    uc.mem_write(tail(uc) + LP["blk_off"], bytes(range(50, 76))); load(uc); check("another program's bytes there: none of ours", U.blk() == bytes(26))
    o = U.switch(); U.switch(); L = U.lights(); check("the looper off again: the Sample view as before", not U.blk()[2] & 1 and L[4:8] != (0,) * 4, [hex(x) for x in L])
    if LP.get("guard"): guard(fw, ram)
    if LP.get("safe"): safe(fw, ram)
    print("FAILED" if ET.FAILS else "ALL PASS", ET.FAILS or "")
    return bool(ET.FAILS)


if __name__ == "__main__":
    sys.exit(main())
