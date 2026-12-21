"""Overdub on the sound chip (overdub_dsp.py): its code and the stock's own recorder (core 1) run block by block in dsptool, from the arm
message to the stop, for 1 to 4 layers. Each word of the new slot is compared with old x 0.8 + input, and no other slot's word may change.

    python tests/emu_overdub_dsp.py [build]     (build: its image must hold the code and the call)
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / d) for d in ("modules", "tools", "builds", "tests", "remix/tools")]
import core0  # noqa: E402
import overdub_dsp as O  # noqa: E402
import rhdspemu  # noqa: E402
import rpasm  # noqa: E402

A, B, FLAG, FEED, COUNT = 2, 3, 0x1FD8, 0x60000, 0x1FD0
s24 = lambda w: w - (1 << 24) if w & 0x800000 else w  # noqa: E731


def noise(n, x, peak):
    r = []
    for _ in range(n):
        x = (x * 1103515245 + 12345) & 0x7FFFFFFF
        r.append(((x >> 7) % (2 * peak) - peak) & 0xFFFFFF)
    return r


def run(rounds, old_len, peak=0x100000, resample=False, tracks=None):
    """rounds: the blocks of each round. tracks: a build with od_mix, and the track that overdubs"""
    rpasm.use()
    n = 32 * sum(rounds)
    old, feed = noise(old_len, 5, peak), noise(2 * n + 4096, 77, peak)
    code, lab = O.code(FLAG, None if tracks is None else 0x7F00)
    block, unit = (0x30750, 0x30710) if resample and tracks is None else (0x30710, 0x30750)
    rnd = noise(8 * 64 + 8 * 64, 99, 0x200000)               # the tracks' gains (L, R) and audio (two halves), the same in each block
    # the input: both channels in X and Y, which are one memory on the unit; the other source holds a constant that must not be heard
    feed_in, _ = core0.asm_at([f"move y:>${COUNT:x},r2", f"move #>${block:x},r0", f"move #>${unit:x},r1", "move #>$123456,x1", "do #64,${e:x}",
                               "move y:(r2)+,x0", "move x0,x:(r0)", "move x0,y:(r0)+", "move x1,x:(r1)", "move x1,y:(r1)+", ("label", "e"),
                               f"move r2,y:>${COUNT:x}", "rts"], O.OLD_CALL[1])
    put = lambda v, at: [f"move #>${v & 0xFFFFFF:x},x0", f"move x0,y:>${at:x}"]  # noqa: E731
    one = [*([("jsr", lab["od_mix"])] if tracks is not None else []), ("jsr", lab["od_block"]), ("jsr", 0x8A6), ("jsr", 0x87B), ("jsr", 0x8BD)]
    blocks = lambda k, tag: [f"move #>${k:x},x0", f"move x0,y:>${COUNT + 1:x}", ("label", tag), *one, f"move y:>${COUNT + 1:x},a",  # noqa: E731
                             "sub #>$1,a", f"move a,y:>${COUNT + 1:x}", ("jcc", "ne", tag)]
    its = [*blocks(3, "idle"), *put(A, O.SRC), *put(B, O.NEW), *put(1, O.MODE), *blocks(2, "wait"),
           f"move #>${B << 16 | 1:x},a", ("jsr", 0x85E)]                      # the stock's arm message
    for i, k in enumerate(rounds):
        its += [*(put(i + 1, O.MODE) if i else []), *blocks(k, f"r{i}")]
    its += [*put(O.MODE_END, O.MODE), *blocks(O.LAG + 2, "end"), *put(0, O.MODE), *blocks(2, "off"), *put(B, O.REC_SLOT), "move #>$0,x1", ("jsr", 0x851), "rts"]
    main, _ = core0.asm_at(its, 0x7800)
    old_pages, free = [0x41 + i for i in range((old_len + 4095) // 4096)], [0x51000 + 0x1000 * i for i in range(8)]
    table = old_pages + [0] * (len(old_pages) % 2)
    mem = [("x", 1, [32]), ("x", 2, [16]), ("x", 0x307B4, [32]), ("y", FLAG, [1]), ("y", O.ST, [0] * 16), ("y", COUNT, [FEED, 0]),
           ("y", O.PAGES + O.PAGES_N * A, [a << 12 | b for a, b in zip(table[::2], table[1::2])]), ("y", 0x366C8 + A, [len(old_pages)]),
           ("y", O.LENGTHS + 4 * A, [0, old_len, old_len, old_len]), ("y", O.PAGES + O.PAGES_N * B, [0] * 4), ("y", 0x366C8 + B, [0]),
           ("y", O.LENGTHS + 4 * B, [0] * 4), ("y", 0x36748, free), ("x", 0x36748, free), ("y", 0x371CF, [0, 0x36748, 2600]),
           ("y", 0x371D4, [0, 0x7F0000, 0, 0x2580]), ("y", O.REC_FROM, [int(resample), 0]), ("y", 0x372F9, [0]), ("y", 0x371F2, [0] * 128),
           ("p", O.AT, code), ("p", O.OLD_CALL[1], feed_in), ("p", 0x7F00, [0x00000C]), ("x", 0x3A, [32]), ("x", O.DRY, rnd[:512]), ("y", O.AUDIO, rnd[512:]), ("y", O.TRK, [tracks or 0]), ("p", 0x7800, main)]
    for at, ws in [(p << 12, (old + [0] * 4096)[4096 * i:4096 * i + 4096]) for i, p in enumerate(old_pages)]:
        mem.append(("y", at, ws))
    for o in range(0, len(feed), 4096):
        mem.append(("y", FEED + o, feed[o:o + 4096]))
    res, ran = rhdspemu.run(1, call=0x7800, mem=mem, maxins=40_000_000, dumps=[("y", f, 4096) for f in free[:4]] +
                            [("y", p << 12, 4096) for p in old_pages] + [("y", O.LENGTHS + 4 * B, 4), ("y", O.REC_SLOT, 3), ("y", 0x366C8 + B, 1)])
    got = [w for f in free[:4] for w in res[("y", f)]]
    # the model: block by block as the routine counts them; 5 blocks passed before the arm
    size, want, at = 32 * rounds[0], [], 5 * 64
    mix = lambda o, i: max(-0x800000, min(0x7FFFFF, (s24(o) * O.KEEP * 2 >> 24) + ((s24(feed[at + 2 * i]) + s24(feed[at + 2 * i + 1])) >> 1)))  # noqa: E731
    cur = (old + [0] * size)[:size]
    others = [0] * 32
    if tracks is not None and resample:
        for j in range(32):
            others[j] = 2 * sum((s24(rnd[64 * u + 2 * j]) + s24(rnd[64 * u + 2 * j + 1])) * s24(rnd[512 + 64 * u + j]) * 2 for u in range(8) if u != tracks) >> 24
    for k in rounds:
        for i in range(min(32 * k, size)):
            cur[i] = max(-0x800000, min(0x7FFFFF, s24(mix(cur[i], i) & 0xFFFFFF) + others[i % 32])) & 0xFFFFFF
        at += 64 * k
    bad = [i for i in range(size) if abs(s24(got[i]) - s24(cur[i])) > (40 if tracks is not None and resample else 1)]
    return dict(ran=ran, words=len(code), bad=len(bad), first=bad[:4], got=[hex(x) for x in got[:3]], want=[hex(x) for x in cur[:3]], length=res[("y", O.LENGTHS + 4 * B)][1],
                size=size, kept=all(res[("y", p << 12)] == (old + [0] * 8192)[4096 * i:4096 * i + 4096] for i, p in enumerate(old_pages)),
                clean=not any(got[size:]), rec=res[("y", O.REC_SLOT)], pages=res[("y", 0x366C8 + B)][0])


def gain_word(peak):
    """the stock's gain for a peak (P:$CC7), as LV_MUL: gain / 8"""
    lead = 23 - peak.bit_length()
    return 0x1FFFFF * 128 // (peak << lead) << (15 + lead)


def level(peak, floor):
    """a take's last ms and its stop with od_level, with the stock's recorder and level step; a reader that plays from the stop on"""
    rpasm.use()
    n, size = 60 * 32, 12000
    wave = noise(size + n, 21, peak)
    code, lab = O.code(FLAG, 0x7F00)
    P = max(max(abs(s24(w)) for w in wave[:size]), floor)
    mul = gain_word(P)
    put = lambda v, at: [f"move #>${v & 0xFFFFFF:x},x0", f"move x0,y:>${at:x}"]  # noqa: E731
    blocks = lambda k, tag: [f"move #>${k:x},x0", f"move x0,y:>${COUNT + 1:x}", ("label", tag), ("jsr", lab["od_block"]), ("jsr", 0xCE2),  # noqa: E731
                             f"move y:>${COUNT + 1:x},a", "sub #>$1,a", f"move a,y:>${COUNT + 1:x}", ("jcc", "ne", tag)]
    read = [f"move #>${0x51000:x},r1", f"move #>${FEED:x},r5", "do #512,${rd:x}", "move y:(r1)+,x0", "move x0,y:(r5)+", ("label", "rd")]
    its = [*put(B, O.LV_SLOT), *put(mul, O.LV_MUL), *put(0, O.LV_AT), *put(1, O.LV_ON), *blocks(10, "pre"),
           "move #>$0,x1", ("jsr", 0x851), *read, *blocks(60, "post"), "rts"]
    main, _ = core0.asm_at(its, 0x7800)
    free = [0x51000 + 0x1000 * i for i in range(3)]
    mem = [("x", 1, [32]), ("x", 2, [16]), ("y", FLAG, [1]), ("y", O.ST, [0] * 16), ("y", O.PAGES + O.PAGES_N * B, [0x051052, 0x053000]),
           ("y", 0x366C8 + B, [3]), ("y", O.LENGTHS + 4 * B, [0, size, size, size]), ("y", O.REC_SLOT, [B, 0, size]), ("y", 0x371F2 + B, [P]),
           ("y", 0x372F2, [0, 0, 0x80, 0, 0, 0]), ("y", 0x372F9, [0]), ("p", O.AT, code), ("p", O.OLD_CALL[1], [0x00000C]), ("p", 0x7F00, [0x00000C]), ("p", 0x7800, main)]
    for i, f in enumerate(free):
        mem.append(("y", f, (wave[:size] + [0] * 8192)[4096 * i:4096 * i + 4096]))
    res, _ = rhdspemu.run(1, call=0x7800, mem=mem, maxins=20_000_000, dumps=[("y", f, 4096) for f in free] + [("y", FEED, 512), ("y", O.LENGTHS + 4 * B, 4), ("y", O.ST, 16)])
    got = [w for f in free for w in res[("y", f)]]
    off = max(abs(s24(got[i]) - s24(wave[i]) * mul / 0x100000) / 0x800000 for i in range(size))
    return dict(off=off, gain=round(mul / 0x100000, 2), peak=P * mul / (1 << 43), played=res[("y", FEED)] == got[:512], clean=not any(got[size:]), ready=res[("y", O.LENGTHS + 4 * B)], st=res[("y", O.ST)][9:14])


def peak_late(late):
    """a sample with peak word 1/8 of full scale, stopped; the word is set to full scale this many blocks later: the gain the level step gives"""
    rpasm.use()
    size, P = 12000, 0x100000
    wave = noise(size, 21, P)
    put = lambda v, at: [f"move #>${v & 0xFFFFFF:x},x0", f"move x0,y:>${at:x}"]  # noqa: E731
    blocks = lambda k, tag: [f"move #>${k:x},x0", f"move x0,y:>${COUNT + 1:x}", ("label", tag), ("jsr", 0xCE2),  # noqa: E731
                             f"move y:>${COUNT + 1:x},a", "sub #>$1,a", f"move a,y:>${COUNT + 1:x}", ("jcc", "ne", tag)]
    its = ["move #>$0,x1", ("jsr", 0x851), *(blocks(late, "late") if late else []), *put(0x7FFFFF, 0x371F2 + B), *blocks(60, "post"), "rts"]
    main, _ = core0.asm_at(its, 0x7800)
    free = [0x51000 + 0x1000 * i for i in range(3)]
    mem = [("x", 1, [32]), ("x", 2, [16]), ("y", O.PAGES + O.PAGES_N * B, [0x051052, 0x053000]), ("y", 0x366C8 + B, [3]),
           ("y", O.LENGTHS + 4 * B, [0, size, size, size]), ("y", O.REC_SLOT, [B, 0, size]), ("y", 0x371F2 + B, [P]),
           ("y", 0x372F2, [0, 0, 0x80, 0, 0, 0]), ("y", 0x372F9, [0]), ("p", 0x7800, main)]
    for i, f in enumerate(free):
        mem.append(("y", f, (wave + [0] * 8192)[4096 * i:4096 * i + 4096]))
    res, _ = rhdspemu.run(1, call=0x7800, mem=mem, maxins=20_000_000, dumps=[("y", f, 4096) for f in free])
    got = [w for f in free for w in res[("y", f)]]
    r = [s24(got[i]) / s24(wave[i]) for i in range(0, size, 97) if abs(s24(wave[i])) > 0x10000]
    return min(r), max(r)


def in_image(build):
    """core 0's program as the build sends it, with the segments our loader adds: {address: word}"""
    import dsppack
    raw = dsppack.raw_streams((ROOT / f"firmware/{build}/rhythmplus-{build.upper()}.bin").read_bytes())[0]
    w = [int.from_bytes(raw[i:i + 3], "big") for i in range(0, len(raw) - 2, 3)]
    p, i = {w[1] + k: x for k, x in enumerate(w[2:2 + w[0]])}, 2 + w[0]
    while i < len(w) - 1 and w[i]:
        p.update({w[i + 1] + k: x for k, x in enumerate(w[i + 2:i + 2 + w[i]])})
        i += 2 + w[i]
    rpasm.use()
    rep = json.loads((ROOT / f"firmware/{build}/manifest.json").read_text())["report"]["overdub_dsp"]
    code, lab = O.code(FLAG, int(rep["after"], 16) if "tracks" in rep else None)
    if "tracks" in rep:
        ring = [p[0x3900 + k] for k in range(0x80) if 0x3900 + k in p]
        if [ring[i + 1] for i in range(len(ring) - 1) if ring[i] == 0x0AF080] != [lab["od_mix"]]:
            return False
    return [p.get(O.AT + k) for k in range(len(code))] == code and [p.get(O.HOOK), p.get(O.HOOK + 1)] == [0x0BF080, lab["od_block"]]


def main():
    fails = []
    if len(sys.argv) > 1:
        ok = in_image(sys.argv[1])
        print("PASS" if ok else "FAIL", "the build's core 0 program has the code and its call")
        fails += [] if ok else ["image"]
    for name, args in (("1 layer", ([300], 9600)), ("2 layers", ([300, 300], 9600)), ("4 layers", ([300, 300, 300, 300], 9600)),
                       ("rounds that are a little short and long (an external clock)", ([300, 298, 303], 9600)),
                       ("a round longer than the old loop", ([300], 9000 // 32 * 32)), ("a length that ends with a page", ([256, 256], 8192)),
                       ("a loud input stops at full scale", ([140, 140, 140], 4480, 0x7FFFFF)), ("Resample: the unit's own sound", ([300, 300], 9600, 0x100000, True))):
        r = run(*args)
        ok = not r["bad"] and r["length"] == r["size"] and r["kept"] and r["clean"]
        print("PASS" if ok else "FAIL", name, "" if ok else r)
        fails += [] if ok else [name]
    for name, args in (("the new mix, Resample off: as before", ([300, 300], 9600, 0x100000, False, 3)), ("Resample: the input and the other tracks, not its own (track 1)", ([300, 300], 9600, 0x80000, True, 0)),
                       ("... track 8", ([200, 200, 200], 6400, 0x80000, True, 7))):
        r = run(*args)
        words = r["words"]
        ok = not r["bad"] and r["length"] == r["size"] and r["kept"] and r["clean"]
        print("PASS" if ok else "FAIL", name, "" if ok else r)
        fails += [] if ok else [name]
    for name, args in (("a quiet take is made louder before its first note reads it", (0x200000, 0x122000)), ("a very quiet one: not above the limit", (0x40000, 0x122000)), ("a loud one", (0x7F0000, 0x122000))):
        r = level(*args)
        ok = r["off"] < 2e-6 and r["peak"] < 1 and r["played"] and r["clean"] and r["ready"] == [0, 12000, 12000, 12000] and not r["st"][0]
        print("PASS" if ok else "FAIL", name, f"(x {r['gain']})" if ok else r)
        fails += [] if ok else [name]
    on_time, late = peak_late(0), peak_late(1)
    ok = 0.95 < on_time[0] <= on_time[1] < 1.01 and late[0] > 7
    print("PASS" if ok else "FAIL", "the stop's level step reads the peak word in its first block: an overdub's word must be full scale before the stop", "" if ok else (on_time, late))
    fails += [] if ok else ["peak"]
    print("core 0 words:", words)
    print("overdub_dsp: ALL PASS" if not fails else f"FAILED {fails}")
    return bool(fails)


if __name__ == "__main__":
    sys.exit(main())
