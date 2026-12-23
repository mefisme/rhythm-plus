"""Arpeggiator test (a build with arp.py): the page behind the scale page, its knobs, and what the keys then play, on the real firmware's clock.

    python tests/emu_arp.py STOCK.bin BUILT.bin RAM.bin

ARP_PART=2/4 runs every fourth section from the second, so four runs side by side make one whole.
"""
import os
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE / "tests")]
from emu_looper import *  # noqa: E402,F403
import clkci as K  # noqa: E402
import countin  # noqa: E402
import rhbuild  # noqa: E402

AR = REP.get("arp")
NV0, NV_SZ, KEY_ON, KEY_OFF, STOCK_PRESS = 0x2004A604, 0x1B4, 0x0805DE98, 0x0805DF0C, 0x0805D7A0
PAGE = int(REP["scales"]["state"], 16) + 4
NOTE_ID, WHITE_, YELLOW = 9, 1, 0x2F
SPEED, MODE, KIND, OCT, LENGTH, LATCH = range(6)
PLAY_ID, STEP = 17, int((AR or {}).get("labels", {}).get("c_ar_step", "0"), 16)
PULSES = {(1, 0): 24, (2, 0): 12, (3, 0): 6, (4, 0): 3, (1, 1): 16, (2, 1): 8, (3, 1): 4, (4, 1): 2, (1, 2): 36, (2, 2): 18, (3, 2): 9}
FW = bytearray(open(sys.argv[2], "rb").read()) if len(sys.argv) > 2 else b""
fails = []
RUN = bool((AR or {}).get("run_only") or os.environ.get("ARP_RUN"))      # it plays only while the playhead runs
PART, PARTS = (int(x) for x in os.environ.get("ARP_PART", "1/1").split("/"))
sections = [0]


def section():
    """whether this run does the next section"""
    sections[0] += 1
    return sections[0] % PARTS == PART % PARTS


def amid(uc, fn, args, at, mid):
    """call fn; before its instruction number `at` another task runs mid(). -> False when fn has no more instructions"""
    n, hit = [0], []

    def count(u, a, size, _):
        n[0] += 1
        if n[0] == at + 1 and not hit:
            hit.append(a); u.emu_stop()
    h = uc.hook_add(UC_HOOK_CODE, count, None, 1, 0); end, sp = 0x08000100, uc.reg_read(UC_ARM_REG_SP)
    for r, v in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2), args):
        uc.reg_write(r, v)
    uc.reg_write(UC_ARM_REG_LR, end | 1); uc.emu_start(fn | 1, end); uc.hook_del(h)
    if not hit:
        return False
    regs, pc, stack = uc.context_save(), uc.reg_read(UC_ARM_REG_PC), bytes(uc.mem_read(sp - 0x2000, 0x2000))
    mid(); uc.context_restore(regs); uc.mem_write(sp - 0x2000, stack); uc.emu_start(pc | 1, end)
    return True


def ok(cond, what):
    print(("PASS " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


def press(uc, p, vel=100): ET.pad(uc, p, vel)
def let(uc, p): ET.unpad(uc, p)
def btn(uc, i, shift=0):
    set_shift(uc, shift); out2(uc); call(uc, C.BTN_ENTRY, C.CTRL, i); out2(uc); call(uc, C.BTN_RELEASE, C.CTRL, i); set_shift(uc, 0); return out2(uc)
def block(uc): return bytes(uc.mem_read(tail(uc) + AR["blk_off"], AR["blk_len"]))
def lanes(uc, t=0): return [ET.kval(uc, t, k) for k in range(8)]


def load(uc):
    """a project loads: from the first hook down to what was there before ours (not run here)"""
    at = int(LP["prev"]["load"], 16)
    h = uc.hook_add(UC_HOOK_CODE, lambda u, a, n, d: u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR)), None, at, at + 1)
    call(uc, rhbuild.bw_target(FW, 0x080379AE), 1, 2, 3, 4)
    uc.hook_del(h)


class Arp(Unit):
    """the unit with its keys' notes logged: (pulse, track, note or 0 = the end, velocity)"""
    def __init__(self, *a, mode=7, go=True, **k):
        super().__init__(*a, tempo=120, **k)
        load(self.uc)
        self.keys = []
        self.uc.mem_write(ptr(self.uc, u32(self.uc, C.CTRL + 0x14), 0), b"\1")          # a track view, not the dump's own
        self.uc.hook_add(UC_HOOK_CODE, self.listener, None, 0x0803FC16, 0x0803FC17)
        if STEP:                            # the arp's own pulses while the clock is stopped
            self.uc.hook_add(UC_HOOK_CODE, lambda u, *_: setattr(self, "pulse", self.pulse + (b8(u, K.CLOCK + K.O_STATE) != 3)), None, STEP, STEP + 1)
        track = lambda u: (u.reg_read(UC_ARM_REG_R0) - NV0) // NV_SZ  # noqa: E731
        self.uc.hook_add(UC_HOOK_CODE, lambda u, *_: self.keys.append((self.pulse, track(u), u.reg_read(UC_ARM_REG_R1), u.reg_read(UC_ARM_REG_R2))), None, KEY_ON, KEY_ON + 1)
        self.uc.hook_add(UC_HOOK_CODE, lambda u, *_: self.keys.append((self.pulse, track(u), 0, u.reg_read(UC_ARM_REG_R1))), None, KEY_OFF, KEY_OFF + 1)
        for t in (0, 2):
            empty(self.uc, t)
        super().go(False)                  # the dump plays: the transport and its driver at rest
        self.clock_from(external=False)
        self.time_ms(900)                   # until the dump's external clock counts as lost
        self.mode(mode); out2(self.uc)
        if go:
            self.go(); self.pulses(1)

    def listener(self, u, *_):
        """the dump has one listener whose code is not in this image: skipped"""
        f = u32(u, u32(u, u32(u, u.reg_read(UC_ARM_REG_R1) + u.reg_read(UC_ARM_REG_R7)))) & ~1
        if f == 0x08067DF0:
            u.reg_write(UC_ARM_REG_PC, 0x0803FC22 | 1)
    def go(self, on=True):
        """the Play button, when it changes something; Stop leaves the clock stopped, as on the unit"""
        self.playing = True
        if on != b8(self.uc, call(self.uc, 0x0803FC6C, C.TRANSPORT, 0) or self.uc.reg_read(UC_ARM_REG_R0)):
            call(self.uc, C.BTN_ENTRY, C.CTRL, PLAY_ID); call(self.uc, C.BTN_RELEASE, C.CTRL, PLAY_ID)
        elif not on:
            call(self.uc, 0x08032A06, K.CLOCK)
    def clock_from(self, external):
        """the clock's source, the unit stopped (the dump followed an external clock)"""
        at = K.CLOCK + K.O_EXT; v = b8(self.uc, at)
        self.uc.mem_write(at, bytes([v | 2 if external else v & ~2])); self.go(False)
    def time_ms(self, n):
        self.playing = True; self.ms(n)
    def steps(self):
        d = bytes(self.uc.mem_read(pats(self.uc, 0) + (self.chain() & 7) * PAT_SZ, 256)); return {i: d[8 * i] for i in range(32) if d[8 * i + 2]}
    def set(self, t=0, **kw):
        for k, v in kw.items():
            call(self.uc, int(AR["labels"]["c_ar_put"], 16), t, globals()[k], v)
    def time(self, n):
        """the clock goes on, also when stopped"""
        was, self.playing = self.playing, True; self.pulses(n); self.playing = was
    def place(self): return b8(self.uc, u32(self.uc, DRV + 8) + 0x20)
    def ons(self, t=0): return [(p, n) for p, tt, n, v in self.keys if n and tt == t]
    def notes(self, t=0): return [n for _, n in self.ons(t)]
    def run(self, pads, n, t=0):
        self.keys.clear()
        for p in pads:
            press(self.uc, p)
        self.time(n); r = self.notes(t)
        for p in pads:
            let(self.uc, p)
        return r


def up_at(up, last, n):
    """the note n places after last, going up"""
    return up[(up.index(last) + n) % len(up)]
def gaps(x): return {b[0] - a[0] for a, b in zip(x, x[1:])}


def main():
    if not AR:
        print("FAIL no arpeggiator in this build"); return 1
    fw, ram = (open(a, "rb").read() for a in sys.argv[2:4])
    new = lambda **k: Arp(fw, ram, **k)  # noqa: E731
    U = new(); uc = U.uc
    keys = [24, 26, 28]                     # three white keys of the bottom row
    note = lambda p, t=0: b8(uc, 0x200497C4 + 0x1C8 * t + 8 + (call(uc, 0x0805DFEA, NV0 + NV_SZ * t, p) or uc.reg_read(UC_ARM_REG_R0)))  # noqa: E731
    lo, mid, hi = (note(p) for p in keys); up = up0 = [lo, mid, hi]
    ok(lo < mid < hi, f"the test's keys: {lo} {mid} {hi}")


    # off
    if section():
        clean = block(uc)
        seen = []; h = uc.hook_add(UC_HOOK_CODE, lambda *_: seen.append(1), None, STOCK_PRESS, STOCK_PRESS + 1)
        ok(U.run([24], 48) == [lo] and seen, "off: a key plays once, the stock's own way")
        ok(block(uc) == clean, "off: the project is not changed")
        uc.hook_del(h)

        # the page
        op = lambda: b8(uc, PAGE)  # noqa: E731
        o1 = btn(uc, NOTE_ID, 1); a = op(); before = lanes(uc)
        ET.knob(uc, 1, 40); on_scales = lanes(uc) != before
        o2 = btn(uc, NOTE_ID, 1); b = op(); before = lanes(uc)
        ok((a, b) == (1, 2), f"Shift + Note: the scale page, then the arp page: {a} {b}")
        ok(on_scales, "the scale page leaves the knobs to the track")
        ok(o1[32 + NOTE_ID] != o2[32 + NOTE_ID] and o2[32 + NOTE_ID], "the Note button has another colour on the arp page")
        turn = lambda k, n: [ET.knob(uc, k, 1 if n > 0 else -1) for _ in range(abs(n) * 10)]  # noqa: E731
        got = []
        for k, last in enumerate((4, 5, 2, 3, 4, 1)):
            turn(k, 12); top = block(uc)[4 + k]; turn(k, -12); got.append((block(uc)[4 + k], top))
        ok(got == [(0, x) for x in (4, 5, 2, 3, 4, 1)], f"K1-K6 go through their values and stop at the ends: {got}")
        turn(6, 5); turn(7, 5)
        ok(lanes(uc) == before, "the arp page's knobs do not move the track's sound")
        turn(SPEED, 3); o = out2(uc)
        ok(o[3] > 0 and all(o[p] for p in range(5)) and not any(o[5:16]) and o[3] != o[2], "a turned knob shows its value on pads 1-16")
        ok(all(o[60:66]) and not any(o[66:68]), "K1-K6 are lit, K7 and K8 dark")
        ok(len(U.run([24, 26, 28, 2], 24)) >= 4, "the pads are keys on the arp page")
        for _ in range(70):
            o = out2(uc)
        ok(not o[3] and not o[0], "after a second the value goes, and the pads are the keys' again")
        btn(uc, NOTE_ID, 1)
        ok(op() == 0 and b8(uc, CONT + 0x264) == 7, "Shift + Note again: the expanded Note View")
        before = lanes(uc); ET.knob(uc, 1, 40)
        ok(lanes(uc) != before, "the knobs are the track's again")
        btn(uc, NOTE_ID, 1); btn(uc, NOTE_ID, 1); U.mode(0); out2(uc)
        ok(op() == 0, "leaving the view closes the page")

    # the clock
    if section():
        for (sp, kind), every in PULSES.items():
            U = new(); uc = U.uc; U.set(SPEED=sp, KIND=kind)
            U.time(3); r = U.run(keys, every * 9 + 5); x = U.ons()
            want = [lo, mid, hi] * 4
            phase = {(p - 1) % every if every % 9 else 0 for p, _ in x}
            ok(gaps(x) == {every} and r == want[:len(r)] and len(r) >= 8 and len(phase) == 1, f"speed {sp} kind {kind}: every {every} pulses, up: {len(r)} notes")
        for sp, every in ((1, 24), (2, 12), (3, 6)):
            U = new(); uc = U.uc; U.set(SPEED=sp); at = []
            U.time(7); press(uc, 24); U.keys.clear(); n = len(U.keys)
            for _ in range(60):
                U.time(1)
                if len(U.ons()) > n:
                    n = len(U.ons()); at.append(U.place())
            let(uc, 24); ok(at and all(p % every == 0 for p in at), f"speed {sp}: on the beat's grid when the key is late: {at}")

    # the modes
    if section():
        for mode, want in ((0, up * 2), (1, up[::-1] * 2), (2, [lo, mid, hi, mid] * 2), (3, [hi, lo, mid] * 2), (5, [lo, hi, mid] * 2)):
            U = new(); uc = U.uc; U.set(SPEED=3, MODE=mode); r = U.run([28, 24, 26], 6 * len(want) + 2)
            ok(r[:len(want)] == want, f"mode {mode}: {r[:len(want)]}")
        U = new(); uc = U.uc; U.set(SPEED=3, MODE=4); r = U.run(keys, 6 * 40)
        ok(set(r) == set(up) and all(a != b for a, b in zip(r, r[1:])) and r[:12] != r[12:24], f"random: every key, never twice in a row: {r[:12]}")
        U = new(); uc = U.uc; U.set(SPEED=3, OCT=2)
        r = U.run(keys, 6 * 10); ok(r[:9] == [n + 12 * o for o in range(3) for n in up], f"3 octaves up: {r[:9]}")
        U = new(); uc = U.uc; U.set(SPEED=3); r = U.run([24], 40)
        ok(len(r) >= 6 and set(r) == {lo}, "one key: note repeat")
        U = new(); uc = U.uc; U.set(SPEED=3); r = U.run(list(range(16, 32)), 6 * 20)
        ok(len(set(r)) == 8, f"no more than 8 notes: {len(set(r))}")

    # length, velocity
    if section():
        ends = []
        for ln in range(5):
            U = new(); uc = U.uc; U.set(SPEED=2, LENGTH=ln); U.run([24], 60)
            on = [i for i, k in enumerate(U.keys) if k[2]]; ends.append({U.keys[i + 1][0] - U.keys[i][0] for i in on[:-1]})
        ok(ends == [{1}, {3}, {6}, {9}, {12}], f"the note's length: 1/8, 1/4, 1/2, 3/4 and all of 12 pulses: {ends}")
        U = new(); uc = U.uc; U.set(SPEED=3); U.keys.clear(); press(uc, 24, 40); press(uc, 28, 110); U.time(30); let(uc, 24); let(uc, 28)
        ok({(n, v) for _, _, n, v in U.keys if n} == {(lo, 40), (hi, 110)}, "each key keeps its velocity")

    # keys let go, latch, Stop
    if section():
        U = new(); uc = U.uc; U.set(SPEED=3)
        [press(uc, p) for p in keys]; U.time(20); let(uc, 26); U.keys.clear(); U.time(30)
        ok(set(U.notes()) == {lo, hi}, "a key let go leaves the arpeggio")
        let(uc, 24); let(uc, 28); U.time(1); n = U.keys[-1]; U.keys.clear(); U.time(40)
        ok(n[2] == 0 and not U.keys, "the last key ends it, and its note")
        U.set(LATCH=1); U.run(keys, 20); U.keys.clear(); U.time(30)
        ok(set(U.notes()) == set(up), "latch: it plays on with no key held")
        r = U.run([20, 22], 30); ok(set(r) == {note(20), note(22)}, "latch: the next key starts a new chord")
        U.go(False); U.time(3); U.keys.clear(); U.time(40)
        ok(not U.keys, "Stop silences a latched arpeggio")
        if RUN:
            U.go(); U.time(30); ok(set(U.notes()) == {note(20), note(22)}, "Play brings the latched chord back")
        U.run([24], 20); U.keys.clear(); btn(uc, NOTE_ID, 1); btn(uc, NOTE_ID, 1); [ET.knob(uc, LATCH, -1) for _ in range(12)]; U.time(30)
        ok(not U.notes(), "latch turned off ends it")

    # stopped: its own tempo
    if not RUN and section():
        U = new(go=False); uc = U.uc; U.set(SPEED=2); U.keys.clear(); p0 = U.pulse; press(uc, 24)
        ok(U.notes() == [lo] and U.pulse == p0, "stopped: the first note sounds at once")
        press(uc, 26); U.time(60); ok(gaps(U.ons()) == {12}, f"stopped: it keeps the project's tempo: {gaps(U.ons())}"); let(uc, 24); let(uc, 26)

        U = new(go=False); uc = U.uc; U.set(SPEED=2); U.keys.clear(); press(uc, 24); press(uc, 26); U.time_ms(1510)
        ok(5 <= len(U.ons()) <= 7 and U.keys[1][2] == 0, f"stopped, 1.5 s of real time at 120 BPM: {len(U.ons())} notes of 1/8, each ends"); let(uc, 24); let(uc, 26)

    # Play starts the chord over
    if not RUN and section():
        for latch in (0, 1):
            for wait in (3, 6, 13, 20):
                U = new(go=False); uc = U.uc; U.set(SPEED=3, LATCH=latch); uc.mem_write(ptr(uc, C.TRANSPORT, 1), b"\1"); [press(uc, p) for p in keys]
                if latch:
                    [let(uc, p) for p in keys]
                U.time(wait); early = U.steps(); U.keys.clear(); U.go(); U.time(38); got = U.steps(); want = {i: up[i % 3] for i in range(6)}
                if early or {k: got.get(k) for k in want} != want or U.notes()[:6] != up * 2:
                    ok(False, f"Play, latch {latch}, after {wait} pulses stopped: {U.notes()[:6]} {got}"); break
            else:
                ok(True, f"Play {'with latch' if latch else 'with keys held'}: the first note on step 1, however long it ran while stopped; nothing recorded before")
        U.go(False); U.time_ms(60); U.keys.clear(); U.time_ms(400); a = len(U.ons()); U.keys.clear(); U.go(); U.time(30)
        ok(not a and not U.ons(), "Stop with the real button ends a latched arpeggio, and Play does not bring it back")
        U = new(go=False); uc = U.uc; U.set(SPEED=3, OCT=1); [press(uc, p) for p in keys]; U.go(); U.time(20); U.go(False); U.time_ms(300); U.keys.clear(); U.go(); U.time(14)
        ok(U.notes()[:3] == up, f"keys held over Stop and Play: it starts over: {U.notes()[:3]}"); [let(uc, p) for p in keys]

    # it plays only while the playhead runs
    if RUN and section():
        U = new(go=False); uc = U.uc; U.set(SPEED=3, LATCH=1); seen = []; h = uc.hook_add(UC_HOOK_CODE, lambda *_: seen.append(1), None, STOCK_PRESS, STOCK_PRESS + 1)
        U.keys.clear(); press(uc, 24); a = U.notes(); U.time_ms(100); let(uc, 24); b = U.keys[-1][2]; uc.hook_del(h)
        ok(a == [lo] and seen == [1] and b == 0, "stopped: a key plays once and ends when let go, the stock's own way")
        U.keys.clear(); U.time_ms(1500); ok(not U.keys, "stopped, a chord latched: silent")
    # Play, Stop, Play with an external clock at another tempo than the project's
    if RUN and section():
        for bpm in (None, 170, 90):
            U = new(go=False); uc = U.uc; U.set(SPEED=3, LATCH=1); own = 60000 / (bpm or 120) / 24; left = [0.0]; at = []; now = [0]
            def ms(n):
                for _ in range(n):
                    now[0] += 1; left[0] += 1
                    if bpm and left[0] >= own:
                        left[0] -= own; call(uc, 0x08032BB6, K.CLOCK)
                    U.time_ms(1)
            if bpm:
                uc.mem_write(K.CLOCK + K.O_EXT, bytes([b8(uc, K.CLOCK + K.O_EXT) | 2])); ms(1400)
            uc.hook_add(UC_HOOK_CODE, lambda *_: at.append(now[0]), None, KEY_ON, KEY_ON + 1)
            [press(uc, p) for p in keys]; [let(uc, p) for p in keys]; ms(300); U.keys.clear(); at.clear(); ms(700); quiet = not U.keys
            rounds = []
            for _ in range(3):
                U.keys.clear(); at.clear(); U.go(); ms(900); g = gaps([(x,) for x in at]); first = U.notes()[:3]; U.go(False); ms(40); ended = U.keys[-1][2] == 0
                U.keys.clear(); ms(500); rounds.append(first == up and all(abs(x - 6 * own) <= 2 for x in g) and ended and not U.keys)
            ok(quiet and all(rounds), f"{'its own clock' if not bpm else f'external clock at {bpm}'}, project at 120: silent, Play from the first note at {6 * own:.0f} ms a note {sorted(g)}, Stop ends it, three times: {rounds}")
    # Record and Play with the keys held from before, let go while it plays
    if RUN and section():
        for latch in (0, 1):
            U = new(go=False); uc = U.uc; U.set(SPEED=3, LATCH=latch); uc.mem_write(ptr(uc, C.TRANSPORT, 1), b"\1"); [press(uc, p) for p in keys]; U.time_ms(300); early = U.steps()
            U.keys.clear(); U.go(); U.time(33); [let(uc, p) for p in keys]; got = {i: U.steps().get(i) for i in range(6)}; U.keys.clear(); U.time(24); n = len(U.notes())
            ok(not early and got == {i: up[i % 3] for i in range(6)} and bool(n) == bool(latch), f"Record, keys held before Play, latch {latch}: step 1 has the first note {got}, {n} notes after letting go")
    # latch while stopped: a new chord, and the knob off
    if RUN and section():
        U = new(go=False); uc = U.uc; U.set(SPEED=3, LATCH=1); [press(uc, p) for p in keys]; [let(uc, p) for p in keys]; press(uc, 20); let(uc, 20); U.keys.clear(); U.go(); U.time(20)
        ok(set(U.notes()) == {note(20)}, "stopped: a new key replaces the latched chord"); U.go(False); U.time_ms(20); btn(uc, NOTE_ID, 1); btn(uc, NOTE_ID, 1); [ET.knob(uc, LATCH, -1) for _ in range(12)]; U.keys.clear(); U.go(); U.time(20)
        ok(not U.keys, "stopped: latch off drops the chord")
    # the knobs' task and the clock's task in the middle of each other
    if RUN and section():
        for length in (2, 4):
            U = new(); uc = U.uc; U.set(SPEED=3, LATCH=1, LENGTH=length); [press(uc, p) for p in keys]; U.time(14); [let(uc, p) for p in keys]
            while U.place() % 6 != 5:
                U.time(1)
            spots = [(a, b - a + 1) for a, b, _ in uc.mem_regions() if 0x20000000 <= a < 0xE0000000 and b - a < 0x400000] + [(int(AR["state"], 16), AR["state_len"])]
            saved = [(a, bytes(uc.mem_read(a, n))) for a, n in spots]; sent = []; lab = {k: int(v, 16) for k, v in AR["labels"].items()}
            for at_, kind in ((0x08040778, "on"), (0x0804083C, "off")):
                uc.hook_add(UC_HOOK_CODE, lambda u, a, n, k: sent.append(k), kind, at_, at_ + 1)
            uc.hook_add(UC_HOOK_CODE, lambda u, *_: u.emu_stop(), None, 0x08024138, 0x08024139)
            def knobs():
                call(uc, lab["c_ar_put"], 0, SPEED, 0); call(uc, lab["c_ar_end"], 0); call(uc, lab["c_ar_put"], 0, LATCH, 0); call(uc, lab["c_ar_end"], 0)
            for name, fn, other in (("arp off, then latch off, while a note is sent", "c_ar_fire", knobs), ("a clock pulse while the arp ends", "c_ar_end", lambda: U.pulses(1))):
                stuck, tried, at_, waits = [], 0, 0, 0
                while True:
                    [uc.mem_write(a, d) for a, d in saved]; U.keys.clear(); sent.clear()
                    try:
                        more = amid(uc, lab[fn], (0,), at_, other)
                    except AssertionError:      # the second task waits for the sound chip's lock: on the unit the first one goes on
                        waits += 1; at_ += 29; continue
                    if not more:
                        break
                    U.time_ms(3); U.pulses(7); U.time_ms(3); tried += 1
                    if (sent and sent[-1] == "on") or any(k[2] == 0 and k[3] == 0 for k in U.keys) or not sent and length == 4:
                        stuck.append(at_)
                    at_ += 1 if at_ < 24 else 29
                ok(tried and not stuck, f"length {length}, {name}: at each of {tried} places no note hangs {stuck[:8]}" + (f", {waits} left out" if waits else ""))

    # the count-in
    if section():
        U = new(go=False); uc = U.uc; U.set(SPEED=3); uc.mem_write(ptr(uc, C.TRANSPORT, 1), b"\1"); st = REP["rhstate"]; blk = int(st["block"], 16)
        call(uc, int(st["labels"]["c_rst"], 16)); uc.mem_write(blk + st["off"]["countin"], bytes([countin.CI_ON])); [press(uc, p) for p in keys]; U.time(13)
        U.keys.clear(); U.go(); U.time_ms(1900); a = list(U.keys); U.time_ms(900); [let(uc, p) for p in keys]
        ok(not [k for k in a if k[2]] and len(a) <= 1 and U.notes()[:3] == up and [U.steps().get(i) for i in range(3)] == up, f"count-in: silent while it counts, then the first note on step 1: {U.notes()[:3]} {U.steps()}")

    # an external clock
    if section():
        U = new(go=False); uc = U.uc; U.set(SPEED=3, LATCH=1); U.clock_from(external=True); pulse_in = u32(uc, K.CLOCK_VT0) & ~1
        def outside(ms, every=25):
            for i in range(ms):
                if i % every == 0:
                    call(uc, pulse_in, K.CLOCK)
                U.time_ms(1)
        [press(uc, p) for p in keys]; U.time_ms(200); [let(uc, p) for p in keys]; U.keys.clear(); call(uc, K.SETMODE, K.CLOCK, 1); U.go()
        U.time_ms(200); a = U.notes(); outside(600); b = U.notes(); g = gaps(U.ons())
        ok(not a and b[:3] == up and g == {6}, f"external clock: silent until its first pulse, then from the first note, 6 pulses each: {b[:4]} {g}")

    # Record
    if section():
        for sp, kind, name in ((3, 0, "1/16"), (2, 2, "1/8 dotted"), (2, 1, "1/8 triplet"), (3, 1, "1/16 triplet"), (4, 0, "1/32")):
            U = new(go=False); uc = U.uc; U.set(SPEED=sp, KIND=kind); uc.mem_write(ptr(uc, C.TRANSPORT, 1), b"\1"); [press(uc, p) for p in keys]
            U.keys.clear(); U.go(); s0 = U.pulse; U.pulses(90); x = U.ons(); [let(uc, p) for p in keys]
            d = bytes(uc.mem_read(pats(uc, 0) + (U.chain() & 7) * PAT_SZ, 256)); want = {}
            for p, n in x:
                want.setdefault(((p - x[0][0]) // 6), []).append(n)
            got = {i: d[8 * i] for i in range(32) if d[8 * i + 2]}
            first = min(got) if got else 0
            ok(len(x) >= 5 and {k - first for k in got} == set(want) and all(got[k + first] in v for k, v in want.items()), f"Record {name}: {len(got)} steps with the notes that played")

    # other tracks, views, menu, mute, a held step
    if section():
        U = new(); uc = U.uc; U.set(0, SPEED=3, LATCH=1); U.run(keys, 10); sel(uc, 2); out2(uc); U.set(2, SPEED=2); press(uc, 24); U.keys.clear(); U.time(50)
        ok(gaps(U.ons(0)) == {6} and gaps(U.ons(2)) == {12}, "two tracks at their own speeds"); let(uc, 24)
        b = block(uc); uc.mem_write(PAGE, b"\2"); [ET.knob(uc, MODE, 1) for _ in range(10)]; c = block(uc)
        ok(c[4 + 12 + MODE] == 1 and c[4:10] == b[4:10], "the page sets the selected track, here track 3"); uc.mem_write(PAGE, b"\0")
        U = new(); uc = U.uc; U.set(SPEED=3); press(uc, 24); U.time(8); U.mode(0); out2(uc); let(uc, 24); U.time(1); U.keys.clear(); U.time(30)
        ok(not U.keys, "leaving the view with a key held ends it")
        U = new(); uc = U.uc; U.set(SPEED=3, LATCH=1); press(uc, 24); U.time(8); U.mode(0); out2(uc); let(uc, 24); U.keys.clear(); U.time(30); a = len(U.notes()); U.mode(7); out2(uc)
        ok(a >= 4 and set(U.run([26], 30)) == {mid}, "with latch it plays on in another view, and a new key back there starts again")
        U = new(); uc = U.uc; U.set(SPEED=3); press(uc, 24); U.time(8); at = int(REP["tmenu"]["slot"], 16) + T.O_OPEN; uc.mem_write(at, b"\1"); out2(uc); let(uc, 24); uc.mem_write(at, b"\0"); U.time(1); U.keys.clear(); U.time(30)
        ok(not U.keys, "a key let go with the Track Parameter Editor open ends it too")
        U = new(mode=1); uc = U.uc; U.set(SPEED=3); ok(len(U.run([24, 26], 40)) >= 6, "the normal Note View's keys too")
        muted = lambda u, t: ptr(u, u32(u, 0x200470D4 + 0x190 * t + 0x28), 0)  # noqa: E731
        uc.mem_write(muted(uc, 0), b"\1"); n = len(U.run([24, 26], 40))
        if AR.get("mutes"):
            ok(n >= 6, "a muted track: held keys still play the arpeggio, as the stock's keys do")
            U.set(LATCH=1); press(uc, 24); press(uc, 26); U.time(20); a = len(U.notes()); let(uc, 24); let(uc, 26); U.time(2); U.keys.clear(); U.time(40); b = len(U.notes())
            press(uc, 28); U.time(20); c = set(U.notes()); let(uc, 28); U.time(2); U.keys.clear(); U.time(30)
            ok(a and not b and c == {hi} and not U.notes(), "with latch, letting go hides it, a new held key is heard, letting go hides it again")
            U.set(LATCH=0); before = U.steps(); uc.mem_write(ptr(uc, C.TRANSPORT, 1), b"\1"); n = U.run([24, 26], 40); uc.mem_write(ptr(uc, C.TRANSPORT, 1), b"\0")
            ok(len(n) >= 6 and len(U.steps()) >= len(before) + 5, f"Record writes held keys from a muted track: {U.steps()}")
            U.set(SPEED=0); ok(len(U.run([24], 40)) == 1, "with the arpeggiator off, a muted track's key sounds, as in the stock")
            U = new(); uc = U.uc; U.set(0, SPEED=3, LATCH=1); U.run(keys, 12); sel(uc, 2); out2(uc); U.set(2, SPEED=2, LATCH=1); press(uc, 24); let(uc, 24); U.time(24)
            while not any(k[1] == 0 for k in U.keys) or [k for k in U.keys if k[1] == 0][-1][2] == 0:
                U.time(1)                       # track 1's note sounds
            last_at, last = U.ons(0)[-1]; U.keys.clear(); uc.mem_write(muted(uc, 0), b"\1"); U.time(1); a = [k[2] for k in U.keys if k[1] == 0]; U.keys.clear(); U.time(35)
            ok(a == [0] and not U.ons(0) and gaps(U.ons(2)) == {12}, "Mute while a note sounds ends it, and track 3 plays on")
            uc.mem_write(muted(uc, 0), b"\0"); U.keys.clear(); U.time(20); x = U.ons(0)
            ok(gaps(x) == {6} and U.place() % 6 == (U.pulse - x[-1][0]) % 6 and (x[0][0] - last_at) % 6 == 0 and x[0][1] == up_at(up0, last, (x[0][0] - last_at) // 6),
               f"Mute off: it is back on the beat, at the place it would have reached: {last}, then {(x[0][0] - last_at) // 6} places on {[n for _, n in x]}")
            uc.mem_write(muted(uc, 2), b"\1"); U.time(2); U.keys.clear(); U.time(40); ok(not U.ons(2) and gaps(U.ons(0)) == {6}, "Mute on track 3 is track 3's own")
            uc.mem_write(muted(uc, 0), b"\1"); uc.mem_write(ptr(uc, C.TRANSPORT, 1), b"\1"); U.time(7); before = U.steps(); U.time(48); ok(U.steps() == before, "Record writes nothing from a muted, latched arpeggio")
        else:
            ok(n >= 6, "a muted track's keys too")
        U = new(mode=1); uc = U.uc; U.set(SPEED=3); st = ptr(uc, u32(uc, NV0 + 0x78), 1); uc.mem_write(st, b"\3"); seen = []
        h = uc.hook_add(UC_HOOK_CODE, lambda *_: seen.append(1), None, STOCK_PRESS, STOCK_PRESS + 1); press(uc, 24); let(uc, 24); uc.hook_del(h)
        ok(seen == [1], "a step held: the key goes to the step, as in the stock")

    # the lights of the keys
    if section():
        U = new(); uc = U.uc; U.set(SPEED=2); a = out2(uc); [press(uc, p) for p in keys]; U.time(13); b = out2(uc)
        ok(all(a[p] != b[p] for p in keys) and len({b[p] for p in keys}) == 2, "the held keys light, the one that sounds is white"); [let(uc, p) for p in keys]

    # load, power-on, wipe, duplicate
    if section():
        U = new(); uc = U.uc; U.set(SPEED=3, LATCH=1); U.run(keys, 20); load(uc); U.time(2); n = U.keys[-1][2]; U.keys.clear(); U.time(30)
        ok(n == 0 and not U.keys, "a project load ends a latched arpeggio")
        U = new(); uc = U.uc; st = int(AR["state"], 16); uc.mem_write(st, bytes([0xA5]) * AR["state_len"]); U.keys.clear(); U.time(20); press(uc, 24); let(uc, 24); out2(uc)
        ok([k[2] for k in U.keys] == [lo, 0], "random RAM before the first load: the stock's keys"); load(uc); U.set(SPEED=3); ok(len(U.run(keys, 30)) >= 4, "after the load it works")
        U = new(); uc = U.uc; U.set(SPEED=3); U.set(MODE=4, KIND=1); ready(uc); call(uc, int(REP["trackdup"]["labels"]["c_td_copy"], 16), 0, 2); b = block(uc)
        ok([x if x < 255 else d for x, d in zip(b[4:10], (0, 0, 0, 0, 2, 0))] == list(b[16:22]) and b[4] == 3, f"Duplicate copies the settings: {b[4:10].hex()} {b[16:22].hex()}")
        call(uc, int(AR["labels"]["c_ar_wipe"], 16), 0); b = block(uc)
        ok(b[4:10] == bytes([0, 0, 0, 0, 2, 0]) and b[16] == 3, "Clear + track: its defaults, the other tracks stay")
        ok(uc.mem_read(tail(uc) + AR["blk_off"], 4) == b"ARP1", "the settings are in the project's own bytes")
    print("ALL PASS" if not fails else f"{len(fails)} FAILED")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
