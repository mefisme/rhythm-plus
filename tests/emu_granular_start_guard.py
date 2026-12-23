"""A reversed Granular grain when the pitch jumps up: python tests/emu_granular_start_guard.py a374

The grain runs far below the start of its sample. Core 0's X memory above the grain's block is filled with a mark, and no word of it may
change. Without a jump the sound must be word for word that of A367.
"""
import copy
import random
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / p) for p in ("modules", "tools", "tests", "remix/tools")]
import core0  # noqa: E402
import emu_granular_current as E  # noqa: E402
import emu_granular_pool as POOL  # noqa: E402
import granular0 as G  # noqa: E402
import granular_current_layout as CURRENT  # noqa: E402
import granular_pool_candidate as P  # noqa: E402
import granular_route_candidate as R  # noqa: E402
import granular_snapshot_candidate as S  # noqa: E402

RUN, CONTROLS, X1, WAIT = POOL.rhdspemu.run, POOL.controls, 0x8000, 0x1A11
MARKS = (0x1600, 0x2400 - 0x1600)                   # above the grain's block, below the tracks' state
JUMP = 10                                           # the block where the pitch jumps


def play(name, before, after, **settings):
    """-> (track 1's sound, the marked words that changed)"""
    image, manifest = E.read(name)
    g, segs, got = manifest["report"]["granular"], E.programs(image, manifest["report"]), {}
    rnd = random.Random(1); marks = [rnd.randrange(1 << 24) for _ in range(MARKS[1])]    # not even steps: the fault averages neighbours

    def run(*a, **k):
        items = [f"move y:>${POOL.STATE:x},a", f"cmp #>${JUMP:x},a", ("jcc", "lt", "same"), f"move #>${int(after * X1):x},a",
                 f"move a1,y:>${S.SNAPSHOT + 6:x}", ("label", "same")]
        for t in range(8):
            items += [f"move #>${R.KEY:x},a", f"move a,y:>${S.SNAPSHOT + t * 8:x}"]
        k["segs"] = [(sp, at, core0.asm_at(items + ["rts"], WAIT)[0] if at == WAIT and i >= len(segs) else w) for i, (sp, at, w) in enumerate(k["segs"])]
        k["mem"] = list(k["mem"]) + [("x", MARKS[0], marks)]
        k["dumps"] = list(k["dumps"]) + [("x", *MARKS)]
        result = RUN(*a, **k); got["x"] = result[0][("x", MARKS[0])]; return result
    POOL.rhdspemu.run = run
    POOL.controls = lambda **k: {**CONTROLS(**k), "increment": int(before * X1)}
    P.code = lambda **k: (copy.deepcopy(segs), copy.deepcopy(g["pool"]))
    with CURRENT.allocated():
        out, _ = POOL.run((0,), bounded=True, host_mailbox=True, region=(0, 100), settings={"size": 6000, "scan": 0, "dens": 1600, "win": 8, **settings})
    return out[0], sum(a != b for a, b in zip(got["x"], marks))


def main():
    name, bad = sys.argv[1], 0

    def ok(cond, what):
        nonlocal bad
        print(("PASS " if cond else "FAIL ") + what); bad += not cond
    for after in (2, 3, 5, 7.9):
        n = [play(name, 1, after, rev=127, pos=p)[1] for p in (0, 60, 400)]
        ok(not any(n), f"reversed grains, x1 to x{after}: words of other memory changed {n}")
    for s in (dict(rev=127, pos=0), dict(rev=64, pos=900, pspr=900, spr=700), dict(rev=0, pos=400)):
        for ratio in (1, 2):
            ok(play(name, ratio, ratio, **s)[0] == play("a367", ratio, ratio, **s)[0], f"no jump, x{ratio}, {s}: the sound of A367")
    ok(any(play(name, 1, 5, rev=127, pos=1200)[0]), "a jump inside the sample still sounds")
    print("ALL PASS" if not bad else f"{bad} FAILED")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
