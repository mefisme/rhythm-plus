"""Overdub on DSP core 0 (MIT): the old loop x 0.8 + the input, written into a new sample slot, eight blocks behind the recorder.

od_block runs once a block (32 samples) in place of the stock's call at P:$20B, which fills the input block. Core 1 is idle then: core 0
has waited for it at P:$228 and starts it at P:$20D, so the recorder's words are safe to read and write here.
The main chip writes MODE, SRC and NEW: 1 = the stock's recorder fills NEW and the old loop is SRC; 2 and up = a new round, NEW onto itself;
MODE_END = no more input, the last blocks are written; 0 = off, after MODE_END at least 8 blocks later.
The lag keeps the writes behind core 1's reader, which is 384 samples ahead of what sounds.

With tracks: while Resample is on, a layer is the input + 4 x the dry sound of every track but TRK (od_mix, after Ring Mod and in front of
gfxsplit's sum of the tracks). And a take of the unit's sound is made louder in time for its first note: the main chip sets LV_SLOT, LV_MUL (the
gain / 8), LV_AT = 0 and LV_ON = 1 a few ms before the stop; od_level does the first LV_N words, then has core 1's own level step go on there.
"""
import core0

AT = 0x3980                         # P: after Ring Mod's segment
HOOK, OLD_CALL = 0x20B, (0x0BF080, 0x19FA)
ST, ST_LEN = 0x16C0, 16             # Y: the state, the first three words from the main chip
MODE, SRC, NEW, LAST, POS, AT_POS, PTR, GAIN, TRK, LV_ON, LV_SLOT, LV_MUL, LV_AT, CNT = range(ST, ST + 14)      # LAST: the mode this block works with
RING, LAG, STRIDE = 0x1700, 8, 64   # Y: LAG blocks of input, each 32 samples, its position (below 0 = none) and its source slot
MODE_END = 0x800000
KEEP = 0x666666                     # 0.8: what stays of the old loop in a round
REC_SLOT, REC_POS, REC_FROM = 0x371D5, 0x371D7, 0x371E8     # shared: the recorder's slot ($80 and up = none), position, source
IN, OUT_MIX = 0x30710, 0x30750      # shared: the block of the inputs, of the unit's own sound
LENGTHS, PAGES, PAGES_N = 0x30000, 0x308C8, 0xBC            # shared: 4 words a slot (+ 1 its length); its page table, 2 pages a word
MIX = 0x16D0                        # Y: 32 words, the other tracks' L + R
DRY, AUDIO = 0xDE, 0x304F0          # X: a track's gains, L and R a sample, 64 words a track; shared: core 1's audio, two halves of 32
LV_N, LV_STEP = 1024, 128           # words; more than core 1's reader takes at a note's start
STEP_SLOT, STEP_AT = 0x372F4, 0x372F5                       # shared: core 1's level step, its slot and position
HOST = 0x8000                       # the main chip's address of a core 0 Y word


def items(flag, pre=None):
    J = lambda c, l: ("jcc", c, l)  # noqa: E731
    y = lambda a: f"y:>${a:x}"  # noqa: E731
    source = [f"move {y(REC_FROM)},a", f"move #>${IN:x},r5", "tst a", J("eq", "od_src"), f"move #>${OUT_MIX:x},r5",
              ("label", "od_src"), "nop"]
    later = [("label", "od_x"), "rts"]
    tail, add = [], []
    if pre is not None:
        source = [f"move #>${IN:x},r5", "nop"]
        later = [f"move {y(LV_ON)},a", "tst a", J("ne", "od_level"), *later]
        # the other tracks: 4 x (L + R) / 2 onto the block in the ring; zeros with Resample off
        add = [f"move {y(PTR)},r4", f"move #>${MIX:x},r5", "nop", "do #32,${od_a:x}", "move y:(r5)+,a", "asl a", "move y:(r4),x0", "add x0,a", "nop",
               "move a,y:(r4)+", ("label", "od_a")]
        tail = [
            ("label", "od_mix"), f"move {y(flag)},a", "tst a", J("eq", "od_pre"), f"move {y(MODE)},a", "tst a", J("eq", "od_pre"),
            "clr a", f"move #>${MIX:x},r4", f"move a,{y(CNT)}", "do #32,${od_z:x}", "move a,y:(r4)+", ("label", "od_z"),
            f"move {y(REC_FROM)},a", "tst a", J("eq", "od_pre"), "movep y:<<$ffffd0,b", "asl #5,b,b", "move b,n1",
            f"move #${DRY:x},r0", f"move #>${AUDIO:x},r2", "move #$40,n0", "move #$40,n2",
            "do #8,${od_t:x}", f"move {y(CNT)},a", f"move {y(TRK)},x0", "cmp x0,a", J("ne", "od_sum"), "move (r0)+n0", ("jmp", "od_next"),
            ("label", "od_sum"), "move r2,r1", "nop", "move (r1)+n1", f"move #>${MIX:x},r4", "nop",
            "do #32,${od_s:x}", "move x:(r0)+,x0", "move x:(r0)+,x1", "move y:(r1)+,y0", "move y:(r4),a", "mac y0,x0,a", "mac x1,y0,a", "nop",
            "move a,y:(r4)+", ("label", "od_s"),
            ("label", "od_next"), "move (r2)+n2", f"move {y(CNT)},a", "add #>$1,a", f"move a,{y(CNT)}", "nop", ("label", "od_t"),
            ("label", "od_pre"), ("jmp", pre),
            # a take's first words, then core 1's step from there on
            ("label", "od_level"), f"move {y(LV_AT)},a", f"cmp #>${LV_N:x},a", J("ge", "od_step"), f"move a,{y(AT_POS)}", f"move {y(LV_SLOT)},x1",
            ("jsr", "od_page"), f"move {y(LV_MUL)},y0", f"do #{LV_STEP},${{od_l:x}}", "move y:(r4),x0", "mpy y0,x0,a", "asl #3,a,a", "nop",
            "move a,y:(r4)+", ("label", "od_l"), f"move {y(LV_AT)},a", f"add #>${LV_STEP:x},a", f"move a,{y(LV_AT)}", "rts",
            ("label", "od_step"), f"move {y(LV_SLOT)},a", f"move {y(STEP_SLOT)},x0", "cmp x0,a", J("ne", "od_lx"), f"move #>${LV_N:x},x0",
            f"move x0,{y(STEP_AT)}", "asl #2,a,a", f"add #>${LENGTHS + 3:x},a", "move a1,r4", "clr a", "move x0,y:(r4)", f"move a,{y(LV_ON)}",
            ("label", "od_lx"), "rts"]
    return [
        ("label", "od_block"), ("jsr", OLD_CALL[1]),
        f"move {y(flag)},a", "tst a", J("eq", "od_x"),                          # before the first pass has cleared our words
        f"move {y(MODE)},a", "tst a", J("ne", "od_on"), f"move a,{y(LAST)}", *later,
        ("label", "od_on"), f"move {y(LAST)},b", "cmp a,b", J("eq", "od_old"), f"move a,{y(LAST)}",
        "tst b", J("ne", "od_round"), "move #>$ffffff,x0", f"move #>${RING:x},r4", f"do #{LAG * STRIDE},${{od_c:x}}", "move x0,y:(r4)+",
        ("label", "od_c"), f"move #>${RING:x},x0", f"move x0,{y(PTR)}",
        ("label", "od_round"), "clr a", f"move a,{y(POS)}",
        # the oldest block: NEW = SRC x 0.8 + it
        ("label", "od_old"), f"move {y(PTR)},a", "add #>$20,a", "move a1,r4", "nop", "move y:(r4)+,a", "move y:(r4),x1", "tst a", J("lt", "od_new"),
        f"move a,{y(AT_POS)}",
        f"move {y(LAST)},b", "cmp #>$1,b", J("ne", "od_lim"), f"move {y(NEW)},x0", f"move {y(REC_SLOT)},b", "cmp x0,b", J("ne", "od_new"),
        ("label", "od_lim"), f"move {y(REC_POS)},x0", "cmp x0,a", J("ge", "od_new"),
        "move x1,b", "asl #2,b,b", f"add #>${LENGTHS + 1:x},b", "move b1,r4", f"move #>${KEEP:x},y0",
        "move y:(r4),x0", "cmp x0,a", J("lt", "od_in"), "move #>$0,y0",                    # past the old loop's end
        ("label", "od_in"), f"move y0,{y(GAIN)}",
        ("jsr", "od_page"), "move r4,r1", f"move {y(NEW)},x1", ("jsr", "od_page"), "move r4,r5",
        f"move {y(GAIN)},y0", f"move {y(PTR)},r4", "nop", "do #32,${od_m:x}", "move y:(r1)+,x0", "mpy y0,x0,a", "move y:(r4)+,x1", "add x1,a", "nop",
        "move a,y:(r5)+", ("label", "od_m"),
        # this block: its position, source and samples
        ("label", "od_new"), f"move {y(LAST)},a", f"move {y(NEW)},x0", f"move {y(REC_SLOT)},b", "cmp #>$1,a", J("ne", "od_later"),
        "clr a", "cmp x0,b", J("ne", "od_rec"), f"move {y(REC_POS)},a", ("label", "od_rec"), f"move {y(SRC)},x1", ("jmp", "od_put"),
        ("label", "od_later"), "cmp x0,b", J("ne", "od_off"), "move #>$80,x1", f"move x1,{y(REC_SLOT)}",          # the recorder stops here
        ("label", "od_off"), "move x0,x1", "tst a", J("lt", "od_put"),
        f"move {y(POS)},a", "tfr a,b", "add #>$20,b", f"move b,{y(POS)}",
        ("label", "od_put"), f"move {y(PTR)},b", "move b1,r4", "add #>$20,b", "move b1,r5", "nop", "move a,y:(r5)+", "move x1,y:(r5)",
        *source, "do #32,${od_i:x}", "move y:(r5)+,a", "move y:(r5)+,b", "add a,b", "asr b", "nop", "move b,y:(r4)+", ("label", "od_i"),
        *add,
        f"move {y(PTR)},a", f"add #>${STRIDE:x},a", f"cmp #>${RING + LAG * STRIDE:x},a", J("lt", "od_p"), f"move #>${RING:x},a",
        ("label", "od_p"), f"move a1,{y(PTR)}", "rts",
        # od_page: r4 = the word of slot x1 at AT_POS
        ("label", "od_page"), f"move #>${PAGES_N // 2:x},y1", "mpy y1,x1,a", "move a0,a", f"add #>${PAGES:x},a",
        f"move {y(AT_POS)},b", "lsr #12,b", "move b1,y1", "move b1,b", "asr b", "add b,a", "move a1,r4", "nop", "move y:(r4),a",
        "btst #$0,y1", J("cs", "od_odd"), "lsr #12,a", ("label", "od_odd"), "and #>$fff,a", "asl #12,a,a", "move a1,x0",
        f"move {y(AT_POS)},b", "and #>$fff,b", "add x0,b", "move b1,r4", "rts", *tail]


def code(flag, pre=None):
    import stretch_dsp
    import voicefx
    its = items(flag, pre)
    stretch_dsp.check_loop_ends(its)
    words, labels = core0.asm_at(its, AT)
    voicefx.check(words, AT)
    stretch_dsp.check_proven(words, AT)
    assert AT + len(words) <= core0.LD and RING >= ST + ST_LEN
    return words, labels


def segments(native, flag, report, ring=None):
    """native: core 0's words. ring: Ring Mod's words, whose jump to gfxsplit's sum then goes through od_mix"""
    jump = [i for i in range(len(ring) - 1) if ring[i] == 0x0AF080] if ring else [0]
    assert len(jump) == 1
    pre = ring[jump[0] + 1] if ring else None
    words, labels = code(flag, pre)
    assert tuple(native[HOOK:HOOK + 2]) == OLD_CALL
    report["overdub_dsp"] = dict(at=hex(AT), words=len(words), state=hex(ST), ring=hex(RING), ring_words=LAG * STRIDE, keep=hex(KEEP),
                                 **(dict(tracks=hex(labels["od_mix"]), after=hex(pre)) if ring else {}))
    if ring:
        ring[jump[0] + 1] = labels["od_mix"]
    return [(AT, words), (HOOK, [0x0BF080, labels["od_block"]])]
