"""Granular's work on the sound chip at each pitch: python tests/emu_granular_budget.py a369

The build's own core 0 program plays Granular tracks at full Density. A high pitch must not cost more than a normal one, and up to
x2.25 the sound must be word for word that of A367, which has no pitch limit.
"""
import copy
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / p) for p in ("modules", "tools", "tests", "remix/tools")]
import emu_granular_current as E  # noqa: E402
import emu_granular_pool as POOL  # noqa: E402
import granular0 as G  # noqa: E402
import granular_current_layout as CURRENT  # noqa: E402
import granular_pool_candidate as P  # noqa: E402

FREE = 54000                        # instructions a block that core 0 has free on the unit with nothing playing
RUN, CONTROLS, SIZE = POOL.rhdspemu.run, POOL.controls, G.tables()["SIZE_T"]


def player(name):
    image, manifest = E.read(name)
    g, segs, ran = manifest["report"]["granular"], E.programs(image, manifest["report"]), []

    def run(*a, **k):
        result = RUN(*a, **k); ran.append(result[1]); return result

    def play(tracks, ratio, **settings):
        POOL.rhdspemu.run = run
        POOL.controls = lambda **k: {**CONTROLS(**k), "increment": int(ratio * 32768)}
        P.code = lambda **k: (copy.deepcopy(segs), copy.deepcopy(g["pool"]))
        with CURRENT.allocated():
            out, meta = POOL.run(range(tracks), bounded=True, host_mailbox=True, region=(0, 100),
                                 settings={"size": SIZE[60], "pos": 42 * 16, "scan": 0, "dens": 1600, **settings})
        return out, int(ran[-1].split("ins=")[1].split()[0]) // POOL.FRAMES, meta["live_grains"][:tracks]
    return play, g


def main():
    name = sys.argv[1]
    play, g = player(name); old, _ = player("a367"); bad = 0

    def ok(cond, what):
        nonlocal bad
        print(("PASS " if cond else "FAIL ") + what); bad += not cond
    ok("pitch_caps" in g, "the build limits grains by pitch")
    for tracks in (1, 3):
        same = all(play(tracks, r, **s)[0] == old(tracks, r, **s)[0] for r in (.5, 1, 2, 2.25) for s in ({}, dict(rev=64, pspr=900, spr=700)))
        ok(same, f"{tracks} tracks: up to x2.25 the sound is A367's, word for word")
    for tracks in (1, 3, 8):
        limit = max(play(tracks, r)[1] for r in (1, 2, 2.25)); work = {r: max(play(tracks, r, **s)[1] for s in ({}, dict(rev=127, pspr=2047, spr=2047)))
                                                                    for r in (2.3, 3, 3.3, 4, 5, 6, 7, 7.93)}
        ok(max(work.values()) <= limit * 1.1 and max(work.values()) < FREE, f"{tracks} tracks: x2.3 to x7.93 cost {max(work.values())} a block at most, x1 to x2.25 {limit}")
    for r in (3, 5, 7.93):
        out, _, live = play(1, r); peak = max(abs((v ^ 0x800000) - 0x800000) for v in out[0])
        ok(0 < peak < 0x7FFFFF and live[0] >= 2, f"x{r}: it sounds, {live[0]} grains, no clipping")
    print("ALL PASS" if not bad else f"{bad} FAILED")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
