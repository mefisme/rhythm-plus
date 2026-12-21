/* Looper (Rhythm Plus, MIT): a track whose Sample view has 8 loops on pads 25-32, the track's patterns 1-8. A loop is a sample recorded
   for a set number of bars and one step that plays it. Built by loopers.py, which passes the addresses with -D. */
#include <stdint.h>

typedef uint8_t u8;
typedef uint32_t u32;
#define R32(a) (*(volatile u32 *)(a))
#define R8(a) (*(volatile u8 *)(a))
#define NI __attribute__((noinline))
#if GUARD
#define NIG NI
#else
#define NIG
#endif
#if SPLIT                                   /* these four are in the second piece: SPLIT 2 builds it, SPLIT 1 calls it */
#define used c_lh_used
#define unit c_lh_unit
#define lamp c_lh_lamp
#define fill c_lh_fill
#define HS
#else
#define HS static
#endif
#define HELPERS (SPLIT != 1)                /* this piece holds them */

/* the stock's code and other modules', at the addresses of loopers.py's CODE */
extern volatile u8 *GET(u32 store, u32 item);
extern volatile u8 *PUT(u32 store, u32 item);   /* the value to write; then COMMIT */
extern void COMMIT(u32 store);
extern void DSP_WRITE(u32, u32 word, u32 at);
#if OVER
extern void CORE0_WRITE(u32, u32 word, u32 at);   /* at: core 0's own Y word + 0x8000 */
#endif
#if BARS
extern u32 DSP_READ(u32, u32 at);   /* the word << 8 */
#endif
extern void RELOAD(u32 rec);   /* the edit stores from the shown pattern, notified */
extern void CLEAR_PAT(u32 rec, u32 p);
extern u32 LENGTH(u32 eng, u32 t, u32 chain);   /* pulses; chain: first | last pattern << 8 */
extern void LOCATE(u32 eng, u32 t, u32 pulse, u32);
extern void ARM(u32 sampler, u32 slot);   /* records from the next DSP block on */
extern void STOP(u32 sampler);
extern void RECWORDS(void);   /* the stock's threshold and monitor words */
extern u32 DELETE(u32 samples, u32 slot);   /* 1 = busy */
extern u32 SM_TRACK(u32 cont);   /* Sample Mode's track */
extern u32 RRT(void);
extern u32 CIOK(void);
extern u32 SCL(u32 rgb, u32 level);   /* level 0-255 */
extern void SNAP(u32 t, u32 p);   /* undo.c: a copy of the pattern */
extern u32 FXTRK(void);   /* the Grid FX track */
extern u32 STOCK_PAD(u32, u32, u32, u32);
extern u32 STOCK_NOTE(u32, u32, u32, u32);
extern u32 STOCK_OUT(u32, u32, u32, u32);
extern u32 NEXT_BEAT(u32, u32, u32, u32);
extern u32 NEXT_LOAD(u32, u32, u32, u32);
extern u32 NEXT_WIPE(u32, u32, u32, u32);

#define CTRL 0x200487C8u
#define O_VIEW 0x7C
#define O_DIMS 0x88
#define O_HELD 0xA0
#define CLEAR_HELD (R32(CTRL + O_HELD) >> 23 & 1)
#define CONT 0x20048B9Cu
#define O_SELTRK 0x25C
#define O_MODE 0x264
#define MODE_SAMPLES 0
#define MODE_SMP 9
#define ENG 0x2003C380u
#define O_CHAINS 0x9C                       /* item t: {first, last pattern}; item 8 + t: 1 = a change waits for the pattern's end */
#define O_POS 0x30                          /* [+ 4 t]: the track's position, item 0 its pattern */
#define TRANSPORT 0x200122B0u
#define RECS 0x2003D380u                    /* [+ 4 t]: track t's record: + 4 its patterns */
#define PLAYERS 0x200470D4u                 /* 0x190 a track: + 0x60 the selected sample's store */
#define SAMPLER 0x200484F0u
#define REC_SLOT 0x20043D88u                /* Sample Rec's slot */
#define FIXED 0x20048538u                   /* Fixed Recording's length, 0xFF = off */
#define SAMPLES 0x20043DC0u
#define FULL 0x20043DF0u                    /* a bit a slot */
#define WRITER 0x20010B78u                  /* the recorder's SD writer: + 0x10, + 0x14 = -1 and + 0x18 = 0xFF when idle */
#define HAL_TICK 0x20006F3Cu
#define COLOURS 0x20003974u
#define CLR_WHITE 0x01
#define CLR_GREEN 0x1E
#define CLR_RED 0x55
#define CLR_PULSE 0x0A                      /* the palette entry that pulses */
#define DIM_LEVEL 141                       /* of 256: the stock's dimmed lights */
#define LOW 40
#define FAINT 14
#define FLASH_MS 384

#define PAT_SZ 0xA28
#define P_END 0x100
#define P_START 0x101
#define P_SPEED 0x102
#define P_MODE 0x103
#define NSTEP 32
#define GATE_MAX 96                         /* 16 steps */
#define PAD_LOOPS 29                        /* Sample Mode: the looper on / off */
#define PAD_LEN 16
#define PAD_OVER 20
#define PAD_LOOP 24

enum { OFF, WAIT, REC, ARMED, LAYER, CLOSE };  /* ARMED: overdub waits for the loop's start; CLOSE: the sound chip writes the last blocks */
struct state {                              /* STATE, 52 B, 72 with overdub, 84 with bars, 100 with guard; c_lp_load starts it */
    u32 tag, phase;
    u32 t, p, left, slot;                   /* the take: its track, pattern, bars to go and slot */
    u32 fixed;                              /* Fixed Recording's length to bring back */
    u32 bad;                                /* the tick of the last refused press, 0 = none */
    u32 del[4];                             /* samples to delete, a bit a slot */
    u32 len;                                /* the take's length, 0-3; with bars: the bars recorded so far */
#if OVER
    u32 src;                                /* overdub: the old loop's slot; slot = the new one */
    u32 round;                              /* its round, from 1 */
    u32 end;                                /* WAIT, REC: 1 = overdub follows; LAYER: 1 = this round is the last */
    u32 t0;                                 /* CLOSE: its tick */
    u32 made;                               /* the last overdub's slot + 1, 0 = none */
#endif
#if BARS
    u32 stop;                               /* REC: 1 = tapped again, the take ends with this bar; TAP, from ARMED on: 1 = the undo copy is not made yet */
    u32 last;                               /* REC: 1 = this bar is the last, known since its last pulse */
    u32 loud;                               /* REC: 1 = the sound chip makes the take louder */
#endif
#if GUARD
    u32 fresh[4];                           /* samples recorded since the project was loaded or saved, a bit a slot: no file plays them */
#endif
#if BEATS
    u32 beat;                               /* REC, LAYER: 1 = len, left and rounds count beats, not bars */
    u8 sw[8];                               /* a track's loop + 1 that starts at the next bar, 0 = none */
#endif
#if PUNCH
    u32 at;                                 /* REC: the pulse in the bar the take started on; LAYER: the one a round starts on */
    u32 pb;                                 /* this pulse's place in the bar */
#endif
#if KEEP
    u32 back;                               /* (track << 3 | loop) + 1 of a tapped loop with no step: c_lp_out gives it back, 0 = none */
#endif
};
__attribute__((always_inline, const)) static inline volatile struct state *state(void)
{
    volatile struct state *s;
    __asm__("movw %0, %1" : "=r"(s) : "i"(STATE));      /* one base for the fields */
    return s;
}
#define S state()
#define TAG 0x4C4F4F50u

/* the project block: 'L', 'P', each track's bits (0: a looper, 1-2: its length, 1, 2, 4 or 8 bars), the slots recorded here */
#define B_TRK 2
#define B_MAP 10
#define BLK_N 26
#define ON 1
#define OPEN 8                              /* with bars: no set length, a take ends with a tap */
#define DUB 16                              /* a take goes on as an overdub of itself, from the loop's first pass */
#define MAX_BARS 8
#define BAR 96                              /* pulses */
#define BEAT 24
#define BEAT_MAX 16                         /* a take of no set length ends on a beat up to here, then on a bar */
NI static volatile u8 *blk(u32 i) { return (volatile u8 *)(RRT() + BLK_OFF + i); }
NI static u32 looper(u32 t) { return (*blk(B_TRK + t) & ON) && t != FXTRK(); }
NI static u32 length(u32 t) { return *blk(B_TRK + t) >> 1 & 3; }

NI static u32 item(u32 store, u32 i) { return *GET(store, i); }
static u32 playing(void) { return item(TRANSPORT, 0); }
NI static u8 *pattern(u32 t, u32 p) { return (u8 *)(R32(R32(RECS + 4 * t) + 4) + PAT_SZ * p); }
NI static u32 hit(u32 t, u32 p)             /* the pattern has a step that plays */
{
    u8 *s = pattern(t, p);
    for (u32 i = 0; i < NSTEP; i++)
        if (s[8 * i + 2])
            return 1;
    return 0;
}
NI static u32 full(u32 slot) { return *(volatile u32 *)GET(FULL, slot >> 5) >> (slot & 31) & 1; }
#if GUARD
HS u32 used(u32 slot, u32 t0, u32 p0);
#define taken(s) (full(s) || used(s, 8, 8))     /* a step that plays an empty slot would play the new take */
#else
#define taken full
#endif
NIG static u32 empty_slot(void)             /* the last one; 0 = none */
{
    u32 s = 127;
    while (s && taken(s))
        s--;
    return s;
}
#if OVER
#define B_OLD (8 * (NSTEP - 2) + 5)         /* the slot before the last overdub, for undo */
#endif
#if MARK
#define B_MARK (8 * (NSTEP - 1) + 5)        /* a loop's slot, also kept in its last step: a new first step loses it */
#if HELPERS
HS u32 used(u32 slot, u32 t0, u32 p0)       /* a step of another pattern than (t0, p0) plays it, or another track has it selected */
{
    for (u32 t = 0; t < 8; t++) {
        u32 own = item(R32(PLAYERS + 0x190 * t + 0x60), 0);
        if (t != t0 && own == slot)
            return 1;
        for (u32 p = 0; p < 8; p++) {
            u8 *s = pattern(t, p);
            for (u32 i = 0; (t != t0 || p != p0) && i < NSTEP; i++)
                if (s[8 * i + 2] && (s[8 * i + 5] < 128 ? s[8 * i + 5] : own) == slot)
                    return 1;
        }
    }
    return 0;
}
#endif
#else
static u32 used(u32 slot, u32 t0, u32 p0)   /* by a track or by another pattern than (t0, p0) */
{
    for (u32 t = 0; t < 8; t++) {
        if (item(R32(PLAYERS + 0x190 * t + 0x60), 0) == slot)
            return 1;
        for (u32 p = 0; p < 8; p++) {
            u8 *s = pattern(t, p);
            for (u32 i = 0; (t != t0 || p != p0) && i < NSTEP; i++)
                if (s[8 * i + 2] && s[8 * i + 5] == slot)
                    return 1;
        }
    }
    return 0;
}

#endif

NI static void chain(u32 t, u32 p, u32 wait)        /* the track plays pattern p: now, or after its pattern ends */
{
    u32 st = R32(ENG + O_CHAINS);
    *(volatile u32 *)PUT(st, t) = p | p << 8;
    *PUT(st, 8 + t) = (u8)wait;
    COMMIT(st);
}
#if TAP
NI static void refuse_at(u32 t, u32 p) { S->bad = (R32(HAL_TICK) & ~63u) | t << 3 | p; }     /* this loop's pad flashes */
#define refuse() refuse_at(S->t, S->p)
#define refuse_over refuse
#elif BARS
static void refuse(void) { S->bad = (R32(HAL_TICK) - 1) | 1; }      /* bit 0: the loops flash, else pad 21 */
static void refuse_over(void) { S->bad = R32(HAL_TICK) & ~1u; }
#else
static void refuse(void) { S->bad = R32(HAL_TICK); }
#define refuse_over refuse
#endif
NI static void end_take(void)
{
    S->phase = OFF;
    STOP(SAMPLER);
    RECWORDS();
    *GET(FIXED, 0) = (u8)S->fixed;
}
#if OVER
#define MODE_END 0x800000u
#define CLOSE_MS 20                         /* longer than the sound chip's 8 blocks, 5 ms */
NI static void mode(u32 m) { CORE0_WRITE(0, m << 8, OD_MODE); }
NI static void let_go(void)                 /* the recorder gets its slot back, so that its stop saves the sample */
{
    mode(0);
#if ODPEAK
    DSP_WRITE(0, 0x7FFFFF00, 0x371F2 + S->slot);   /* before the stop: its level step reads the peak in its first block */
    DSP_WRITE(0, S->slot << 8, OD_RECSLOT);
    end_take();
#else
    DSP_WRITE(0, S->slot << 8, OD_RECSLOT);
    end_take();
    DSP_WRITE(0, 0x7FFFFF00, 0x371F2 + S->slot);
#endif
}
NI static void wind_up(void)
{
    S->phase = CLOSE;
    S->t0 = R32(HAL_TICK);
    mode(MODE_END);
}
#endif
NI static void drop(u32 slot) { S->del[slot >> 5] |= 1u << (slot & 31); }
NI static void cancel(void)
{
    u32 was = S->phase;
#if OVER
    if (was == CLOSE)
        return;
    if (was == LAYER && S->round > 1) {
        wind_up();
        return;
    }
    S->end = 0;
#endif
    S->phase = OFF;                         /* first: a pulse may come at any time */
#if BARS
    if (was == REC)
        CORE0_WRITE(0, 0, OD_LEVEL);
#endif
#if OVER
    if (was == LAYER)
        mode(0);
    if (was == LAYER || was == REC) {
#else
    if (was == REC) {
#endif
        end_take();
        drop(S->slot);
    }
}
#if SAFE
#define HELD 0x484F4C44u                    /* a load is on its way: the loops wait for c_lp_load */
#define HOLD_MS 5000                        /* ... or this long, when the stock does not load after all */
NI static u32 loop_slot(u32 t, u32 p);
/* a project or pack is about to load: nothing records or overdubs from here, and a new pack keeps no deletes of the old one */
NI static void halt(u32 pack)
{
    if (S->tag != TAG)
        return;
    if (S->phase >= LAYER) {
        let_go();
        if (loop_slot(S->t, S->p) != S->slot)
            drop(S->slot);
    } else
        cancel();
    for (u32 i = 0; pack && i < 4; i++)
        S->del[i] = 0;
    S->left = pack;
    S->t0 = R32(HAL_TICK);
    S->tag = HELD;
}
/* the stock's project events (this + 4, event, ...): + 0x38 loads, refused while + 0x48's item 1 is 2 */
__attribute__((__used__)) static void pm_event(u32 o, u32 ev)
{
    o -= 4;
    if (ev == R32(o + 0x38) && item(R32(o + 0x48), 1) != 2)
        halt(0);
}
/* the stock's pack events (this + 8, event, ...): + 0x34 loads, refused while + 0x24's item 1 is 2 */
__attribute__((__used__)) static void pk_event(u32 o, u32 ev)
{
    o -= 8;
    if (ev == R32(o + 0x34) && item(R32(o + 0x24), 1) != 2)
        halt(1);
}
/* both get a fifth argument on the stack */
__attribute__((naked)) void c_lp_pm(void) { __asm__("push {r0-r4, lr}\n bl pm_event\n pop {r0-r4, lr}\n b.w PM_EVENT"); }
__attribute__((naked)) void c_lp_pk(void) { __asm__("push {r0-r4, lr}\n bl pk_event\n pop {r0-r4, lr}\n b.w PK_EVENT"); }
#endif
NI static u32 idle(void)                    /* no recording, and the last one is on the card */
{
    return (R32(WRITER + 0x10) & R32(WRITER + 0x14) & (R8(WRITER + 0x18) | ~0xFFu)) == ~0u && item(R32(SAMPLER + 0x14), 0) < 2;
}
#if OVER
NI static void record(u32 s)
{
#else
static void begin(void)
{
    u32 s = empty_slot();
    if (!idle())
        return;                             /* again at the next bar */
    S->len = length(S->t);
    S->left = 1u << S->len;
#endif
    S->slot = s;
#if GUARD
    S->fresh[s >> 5] |= 1u << (s & 31);
#endif
    S->fixed = item(FIXED, 0);
    *GET(FIXED, 0) = 0xFF;
    *PUT(REC_SLOT, 0) = (u8)s;
    COMMIT(REC_SLOT);
    DSP_WRITE(0, THRESH_V, THRESH_AT);      /* no threshold: the take starts on the bar */
    ARM(SAMPLER, s);
#if OVER
}
static void begin(void)
{
    if (!idle())
        return;                             /* again at the next bar */
#if BEATS
    S->len = S->stop = S->last = S->loud = 0;
    S->beat = *blk(B_TRK + S->t) & OPEN ? 1 : 0;
    S->left = S->beat ? MAX_BARS * 4 : 1u << length(S->t);
#elif BARS
    S->len = S->stop = S->last = S->loud = 0;
    S->left = *blk(B_TRK + S->t) & OPEN ? MAX_BARS : 1u << length(S->t);
#else
    S->len = length(S->t);
    S->left = 1u << S->len;
#endif
    record(empty_slot());
#endif
    S->phase = REC;
}
NI static void clear(u32 t, u32 p);
#if GUARD
NI static u32 loop_slot(u32 t, u32 p);
#endif
#if BARS
#define REC_SLOT_AT 0x371D5u                /* shared: the slot the sound chip records into, $80 and up = none; its source, 0 = inputs */
#define REC_FROM_AT 0x371E8u
#define PEAK_AT 0x371F2u                    /* + slot */
#define PEAK_FLOOR 0x122000u                /* a track at level 100 goes into the mix x 0.146: a take of the mix gets at most x 7 */
static u32 still(void) { return DSP_READ(0, REC_SLOT_AT) >> 8 == S->slot; }     /* not stopped by a full pack */
/* the last pulse of a take of the unit's own sound: the sound chip makes its start louder now, the rest after the stop.
   The gain as P:$CC7 works it out. Its step reads the peak, so that word may only go up. */
static void louder(void)
{
#if DUBS
    if (*blk(B_TRK + S->t) & DUB)
        return;
#endif
    if (!DSP_READ(0, REC_FROM_AT) || !still())
        return;
    u32 peak = DSP_READ(0, PEAK_AT + S->slot) >> 8, lead;
    if (peak < PEAK_FLOOR) {
        peak = PEAK_FLOOR;
        DSP_WRITE(0, peak << 8, PEAK_AT + S->slot);
    }
    lead = (u32)__builtin_clz(peak) - 9;
    CORE0_WRITE(0, S->slot << 8, OD_LEVEL + 1);
    CORE0_WRITE(0, ((0x0FFFFF80u / (peak << lead)) << (15 + lead)) << 8, OD_LEVEL + 2);
    CORE0_WRITE(0, 0, OD_LEVEL + 3);
    CORE0_WRITE(0, 1 << 8, OD_LEVEL);
    S->loud = 1;
}
#endif
#if DUBS
NI HS u32 unit(u32 t, u32 p);
NI static u32 bars(u32 t, u32 p);
#endif
static void finish(void)                    /* just before the pulse that plays the loop's first step */
{
    static const u8 SPEED[4] = { 3, 5, 7, 7 };      /* 1/16, 1/8, 1/4, 1/4 */
    u32 t = S->t, p = S->p, s = S->slot, n = S->len, rec = R32(RECS + 4 * t);
#if DUBS
    u32 dub = *blk(B_TRK + t) & DUB && !S->loud && still();     /* the recorder stays on until the overdub ends */
    if (!dub) {
#endif
#if BARS
    if (!S->loud)
        DSP_WRITE(0, 0x7FFFFF00, PEAK_AT + s);      /* full scale: the level stays as recorded */
#endif
    end_take();
    if (!full(s)) {                         /* no room: nothing was recorded */
        refuse();
        return;
    }
#if DUBS
    } else
        S->phase = OFF;                     /* as end_take, so that clearing the old steps leaves the recorder on */
#endif
#if !BARS
    DSP_WRITE(0, 0x7FFFFF00, 0x371F2 + s);  /* the sample's peak: full scale, the level stays as recorded */
#endif
#if MARK
    clear(t, p);                            /* the sample of a loop whose steps were taken away */
#endif
    CLEAR_PAT(rec, p);
    u8 *q = pattern(t, p);
#if MARK
    q[B_MARK] = (u8)s;
#endif
#if PUNCH
    u32 m = S->beat && n > BEAT_MAX ? n & ~3u : n, k = 0;          /* whole bars: the step of the beat it started on */
    if (S->beat && !(m & 3))
        k = S->at / BEAT * (m == 4 ? 4 : m == 8 ? 2 : 1);
    u8 *w = q + 8 * k;
    w[0] = STEP_NOTE; w[1] = GATE_MAX; w[2] = 1; w[3] = 127; w[4] = 7; w[5] = (u8)s;
#else
    q[0] = STEP_NOTE; q[1] = GATE_MAX; q[2] = 1; q[3] = 127; q[4] = 7; q[5] = (u8)s;
#endif
    q[P_START] = 0;
#if BEATS
    q[P_MODE] = 0;
    if (S->beat && n > BEAT_MAX)            /* a full pack cut it */
        n &= ~3u;
    if (S->beat && n & 3) {                 /* 4 steps of 1/16 a beat, from 5 beats 2 of 1/8 */
        q[P_END] = (u8)((n <= 4 ? 4 : 2) * n - 1);
        q[P_SPEED] = n <= 4 ? 3 : 5;
    } else {
        if (S->beat)
            n >>= 2;
        q[P_END] = (u8)(n < 3 ? 15 : 4 * n - 1); q[P_SPEED] = SPEED[n < 3 ? n - 1 : 2];
    }
#elif BARS
    q[P_MODE] = 0;
    q[P_END] = (u8)(n < 3 ? 15 : 4 * n - 1); q[P_SPEED] = SPEED[n < 3 ? n - 1 : 2];
#else
    q[P_END] = n == 3 ? 31 : 15; q[P_SPEED] = SPEED[n]; q[P_MODE] = 0;
#endif
    *blk(B_MAP + (s >> 3)) |= 1 << (s & 7);
    RELOAD(rec);
#if BEATS
    S->sw[t] = 0;
#endif
    chain(t, p, 0);
#if PUNCH
    u32 len = LENGTH(ENG, t, p | p << 8), at = S->pb;     /* whole bars: the pattern on the bars, its step next */
    if (S->beat && m & 3)                   /* a loop of beats starts here */
        at = 0;
    else if (at > S->at)
        at += len - BAR;
    LOCATE(ENG, t, (at + len - 1) % len, 0);
#if DUBS
    if (dub) {                              /* rounds of the take's own slot, as from an overdub's second round */
        S->phase = LAYER;
        S->src = s;
        S->round = 2;
        S->end = 0;
        S->beat = unit(t, p) == BEAT;
        S->left = bars(t, p);
        CORE0_WRITE(0, s << 8, OD_MODE + 1);
        CORE0_WRITE(0, s << 8, OD_MODE + 2);
        CORE0_WRITE(0, t << 8, OD_TRACK);
        mode(2);
    }
#endif
#else
    LOCATE(ENG, t, LENGTH(ENG, t, p | p << 8) - 1, 0);
#endif
#if OVER && !TAP
    if (S->end) {
        S->src = s;
        S->phase = ARMED;                   /* end still 1: c_lp_out makes the undo copy */
    }
#endif
}
#if OVER
#if GUARD
NI static u32 made_here(u32 s);
#endif
NI static u32 loop_slot(u32 t, u32 p)       /* above 127 = none */
{
    u8 *q = pattern(t, p);
#if GUARD
    return !q[B_MARK - 3] && made_here(q[B_MARK]) ? q[B_MARK] : q[5];       /* step 32 can be a step of its own */
#else
    return q[B_MARK] < 128 ? q[B_MARK] : q[5];
#endif
}
NI static u32 made_here(u32 s) { return s < 128 && *blk(B_MAP + (s >> 3)) >> (s & 7) & 1; }
NI static void forget(u32 s)                /* a sample of the looper that no step plays any more */
{
#if GUARD
    if (s < 128 && !(S->fresh[s >> 5] >> (s & 31) & 1))
        return;
#endif
    if (made_here(s) && !used(s, 8, 8)) {
        *blk(B_MAP + (s >> 3)) &= ~(1 << (s & 7));
        drop(s);
    }
}
#if KEEP
NI static u32 keeps(u32 t, u32 p)           /* the loop's sample, when the looper recorded it and it is there; above 127 = none */
{
    u32 s = loop_slot(t, p);
    return made_here(s) && full(s) && !(S->phase && S->t == t && S->p == p) ? s : 255;
}
NI static u32 kept(u32 t, u32 p) { return !hit(t, p) && keeps(t, p) < 128; }
/* steps turned on in a loop play its sample at its own speed */
#if HELPERS
NI HS void fill(u32 t)
{
    for (u32 p = 0; p < 8; p++) {
        u32 s = keeps(t, p), n = 0;
        u8 *q = pattern(t, p);
        for (u32 i = 0; s < 128 && i < NSTEP - 2; i++)      /* steps 31 and 32 hold the loop's slots */
            if (q[8 * i + 2] && q[8 * i + 5] > 127) {
                q[8 * i] = STEP_NOTE; q[8 * i + 1] = GATE_MAX; q[8 * i + 5] = (u8)s;
                n = 1;
            }
        if (n)
            RELOAD(R32(RECS + 4 * t));
    }
}
#else
void fill(u32 t);
#endif
#endif
#if BEATS
/* pulses between the points where an overdub can start: a bar, or a beat when the pattern is not whole bars; 0 = none.
   The stock's step can show one step late, so a beat needs at least 2 steps. */
#if HELPERS
NI HS u32 unit(u32 t, u32 p)
{
    u32 n = LENGTH(ENG, t, p | p << 8);
    u8 *q = pattern(t, p);
    if (!(n % BAR))
        return BAR;
    return n % BEAT || n / (((q[P_END] - q[P_START]) & 31) + 1) > BEAT / 2 ? 0 : BEAT;
}
#else
NI HS u32 unit(u32 t, u32 p);
#endif
NI static u32 bars(u32 t, u32 p)            /* the pattern's length in units, 0 = none */
{
    u32 u = unit(t, p);
    return u ? LENGTH(ENG, t, p | p << 8) / u : 0;
}
NI static u32 stays(u32 t, u32 p)           /* p plays next, and no chain */
{
    if (S->sw[t])
        return S->sw[t] - 1u == p;
    return (*(volatile u32 *)GET(R32(ENG + O_CHAINS), t) & 0xFFFF) == (p | p << 8);
}
/* track t plays loop p next: after a pattern that is not whole bars, from the next bar, so the loops stay on the bars */
NI static void go_to(u32 t, u32 p)
{
    u32 now = item(R32(ENG + O_POS + 4 * t), 0);
    S->sw[t] = 0;
    if (playing() && p != now && LENGTH(ENG, t, now | now << 8) % BAR) {
        S->sw[t] = (u8)(p + 1);
        p = now;
    }
    chain(t, p, playing() != 0);
}
#else
NI static u32 bars(u32 t, u32 p)            /* 0: the pattern is not a number of bars */
{
    u32 n = LENGTH(ENG, t, p | p << 8);
    return n % 96 ? 0 : n / 96;
}
#endif
#if BEATS
#elif TAP
NI static u32 stays(u32 t, u32 p) { return (*(volatile u32 *)GET(R32(ENG + O_CHAINS), t) & 0xFFFF) == (p | p << 8); }     /* p plays next, and no chain */
#else
NI static u32 next_of(u32 t) { return item(R32(ENG + O_CHAINS), t) & 7; }
#define stays(t, p) (next_of(t) == (p))
#endif

#define LENGTH_AT 0x30001u                  /* shared: + 4 x slot, a sample's length */
#define FREE_AT 0x371D1u                    /* shared: the pages that are free */
/* a pulse that starts a bar, overdub armed: the first round starts with the loop */
#if PUNCH
NI static u32 lead(u32 t, u32 p)            /* the step that plays the loop, 0 = the first or none */
{
    u8 *q = pattern(t, p);
    u32 s = loop_slot(t, p), n = ((q[P_END] - q[P_START]) & 31) + 1;
    for (u32 i = 0; i < n; i++)
        if (q[8 * i + 2] && q[8 * i + 5] == s)
            return i;
    return 0;
}
#endif
#if BEATS
/* pb: the pulse in the bar; BAR: p starts on this pulse. A loop that waits for the bar starts only from switch_at_bar. */
static void first_round(u32 pb)
{
    u32 t = S->t, p = S->p, at = R32(ENG + O_POS + 4 * t), step = item(at, 1), s;
    if (!stays(t, p)) {
        S->phase = OFF;
        return;
    }
    u32 q = item(at, 0);                    /* at a switch the pattern before p, at its end */
#if PUNCH
    u32 k = lead(t, p), off = k * (LENGTH(ENG, t, p | p << 8) / (((pattern(t, p)[P_END] - pattern(t, p)[P_START]) & 31) + 1));
    if (k) {                                /* a punched-in loop: the round starts when its step plays; the step shows one late at most */
        if (pb == BAR || S->sw[t] || q != p || pb != off % BAR || k - 1 - step > 1 || !idle())
            return;
    } else
#endif
    if (pb == BAR ? !idle() : S->sw[t] || (q != p && !step) || !bars(t, q) || pb % unit(t, q) || (step && step + 2 <= pattern(t, q)[P_END]) || !idle())
        return;
    s = empty_slot();
#else
static void first_round(void)
{
    u32 t = S->t, p = S->p, at = R32(ENG + O_POS + 4 * t), step = item(at, 1), s = empty_slot();
    if (!stays(t, p)) {
        S->phase = OFF;
        return;
    }
#endif
#if !BEATS
#if TAP > 1
    u32 q = item(at, 0);                    /* at a switch the pattern before p, at its end */
    if ((q != p && !step) || !bars(t, q) || (step && step + 2 <= pattern(t, q)[P_END]) || !idle())
#else
    if (item(at, 0) != p || (step && step + 2 <= pattern(t, p)[P_END]) || !idle())
#endif
        return;                             /* the last pulse of a pattern shows its last step or the one before; 0 = Play */
#endif
#if BARS
    u32 len = DSP_READ(0, LENGTH_AT + 4 * loop_slot(t, p)) >> 20, left = DSP_READ(0, FREE_AT) >> 8;
    if (left < len + 2)                     /* pages of 4,096 samples */
        s = 0;
#endif
    if (!s || !(S->left = bars(t, p))) {
        S->phase = OFF;
        refuse_over();
        return;
    }
#if BEATS
    S->beat = unit(t, p) == BEAT;
#endif
#if PUNCH
    S->at = off % BAR;
#endif
    if (S->made && loop_slot(t, p) == S->src)
        forget(S->made - 1);                /* an overdub of this loop that was undone */
    S->src = loop_slot(t, p);
    S->round = 1;
    S->end = 0;
    CORE0_WRITE(0, S->src << 8, OD_MODE + 1);
    CORE0_WRITE(0, s << 8, OD_MODE + 2);
#if BARS
    CORE0_WRITE(0, t << 8, OD_TRACK);
#endif
    mode(1);
    record(s);
    S->phase = LAYER;
}
/* the loop starts again: the new sample is complete and plays from here on */
static void next_round(void)
{
    u32 t = S->t, p = S->p, s = S->slot, old = S->src, n = 0;
#if BARS
#if GUARD
    if (S->round == 1 && (!still() || loop_slot(t, p) != old)) {    /* the pack was full, or the loop is another one: it stays */
#else
    if (S->round == 1 && !still()) {        /* the pack was full: the old loop stays */
#endif
        cancel();
        refuse_over();
        return;
    }
#endif
    S->left = bars(t, p);
    if (S->round == 1) {
        u8 *q = pattern(t, p);
        for (u32 i = 0; i < NSTEP; i++)
            if (q[8 * i + 2] && q[8 * i + 5] == old) {
                q[8 * i + 5] = (u8)s;
                n++;
            }
        if (!n)
            q[5] = (u8)s;
#if GUARD
        n = 255;
        if (!q[B_OLD - 3]) {                /* not a step that plays */
            n = q[B_OLD];
            q[B_OLD] = (u8)old;
        }
        if (!q[B_MARK - 3])
            q[B_MARK] = (u8)s;
#else
        n = q[B_OLD];
        q[B_OLD] = (u8)old;
        q[B_MARK] = (u8)s;
#endif
        *blk(B_MAP + (s >> 3)) |= 1 << (s & 7);
        S->made = s + 1;
        forget(n);
        RELOAD(R32(RECS + 4 * t));
    }
    S->round++;
    if (S->end || !S->left || !stays(t, p))
        wind_up();
    else
        mode(S->round);
}
#if !TAP
/* pad 21: overdub on the loop that plays, from its next start; again: this round is the last */
static void over_tap(u32 t)
{
    u32 p = next_of(t), s = loop_slot(t, p);
    if (S->phase) {
        if (S->t != t || S->phase == CLOSE)
            refuse_over();
        else if (S->phase == ARMED)
            S->phase = OFF;
        else
            S->end ^= 1;
    } else if (s > 127 || !full(s) || !hit(t, p) || !empty_slot() || !bars(t, p))
        refuse_over();
    else {
        S->t = t;
        S->p = p;
        S->src = s;
        SNAP(t, p);
        S->phase = ARMED;
    }
}
#endif
#endif

/* a loop's pad or key: an empty one records, a full one plays, the one that waits stops, the one that records ends with its bar */
#if TAP
/* ... and the one that plays, or plays next, overdubs from its next start until the round of the next tap */
NI static void tap(u32 t, u32 p)
{
    u32 ph = S->t == t && S->p == p ? S->phase : OFF;
#if KEEP
    if (kept(t, p)) {                       /* no step, but its sample: it comes back, never recorded over */
        S->back = (t << 3 | p) + 1;
        return;
    }
#endif
    if (ph == WAIT)
        cancel();
    else if (ph == REC)
        S->stop ^= 1;
    else if (ph == ARMED)
        S->phase = OFF;
    else if (ph == LAYER && stays(t, p))
        S->end ^= 1;
    else if (hit(t, p) && !(stays(t, p) && (TAP > 1 || item(R32(ENG + O_POS + 4 * t), 0) == p) && loop_slot(t, p) < 128)) {
        if (S->phase == ARMED && S->t == t)
            S->phase = OFF;
#if BEATS
        go_to(t, p);
#else
        chain(t, p, playing() != 0);
#endif
    } else if (ph == CLOSE || S->phase == REC || S->phase > ARMED || !empty_slot() || (hit(t, p) && (!full(loop_slot(t, p)) || !bars(t, p))))
        refuse_at(t, p);
    else {
        S->end = 0;
        S->t = t;
        S->p = p;
        S->src = loop_slot(t, p);
        S->stop = 1;                        /* c_lp_out makes the undo copy: a key comes in another task */
        S->phase = hit(t, p) ? ARMED : WAIT;
    }
}
#else
NI static void tap(u32 t, u32 p)
{
#if OVER
    if (S->phase == LAYER && S->t == t && S->p == p)
        S->end = 1;
#if BARS
    else if (S->phase == REC && S->t == t && S->p == p)
        S->stop ^= 1;
    else if (S->phase == WAIT && S->t == t && S->p == p)
#else
    else if ((S->phase == WAIT || S->phase == REC) && S->t == t && S->p == p)
#endif
#else
    if (S->phase && S->t == t && S->p == p)
#endif
        cancel();
    else if (hit(t, p))
        chain(t, p, playing() != 0);
#if OVER
    else if (S->phase == REC || S->phase > ARMED || !empty_slot())
#else
    else if (S->phase == REC || !empty_slot())
#endif
        refuse();
    else {
#if OVER
        S->end = 0;
#endif
        S->t = t;
        S->p = p;
        S->phase = WAIT;
    }
}
#endif
NI static void clear(u32 t, u32 p)             /* the loop, and its sample when the looper recorded it and nothing else plays it */
{
#if MARK
#if GUARD
    u32 s = loop_slot(t, p);
#else
    u32 s = pattern(t, p)[B_MARK];
    if (s > 127)
        s = pattern(t, p)[5];
#endif
#else
    u32 s = pattern(t, p)[5];
#endif
#if OVER
    u32 old = pattern(t, p)[B_OLD];
#endif
    u32 own = s < 128 && (*blk(B_MAP + (s >> 3)) >> (s & 7) & 1) && !used(s, t, p), rec = R32(RECS + 4 * t);
    if (S->phase && S->t == t && S->p == p)
        cancel();
    if (!hit(t, p) && !(MARK && own))
        return;
    if (!own)
        SNAP(t, p);
    CLEAR_PAT(rec, p);
    RELOAD(rec);
    if (own) {
        *blk(B_MAP + (s >> 3)) &= ~(1 << (s & 7));
        drop(s);
    }
#if OVER
    if (own)
        forget(old);
#endif
}

/* the track view's pads (CONT, pad, velocity), after every page over it */
u32 c_lp_pad(u32 c, u32 pad, u32 vel, u32 a3)
{
    u32 mode = R8(CONT + O_MODE), t = item(R32(CONT + O_SELTRK), 0) & 7;
    if (mode == MODE_SMP && pad == PAD_LOOPS) {
        t = SM_TRACK(CONT) & 7;
        if (t != FXTRK()) {
#if GUARD
            if (S->t == t && S->phase == REC)       /* the take ends with its bar, an overdub with its round */
                S->stop = 1;
            else if (S->t == t && S->phase == LAYER)
                S->end = 1;
            else
#endif
            if (S->t == t)
                cancel();
            *blk(0) = 'L';
            *blk(1) = 'P';
            *blk(B_TRK + t) ^= ON;
        }
        return 0;
    }
    if (mode != MODE_SAMPLES || pad < PAD_LEN || pad > 31 || !looper(t))
        return STOCK_PAD(c, pad, vel, a3);
#if SAFE
    if (S->tag != TAG && pad >= PAD_LEN)
        return 0;
#endif
    if (pad >= PAD_LOOP)
        (CLEAR_HELD ? clear : tap)(t, pad - PAD_LOOP);
    else if (pad < PAD_LEN + 4) {
        u32 v = ON | (pad - PAD_LEN) << 1;
#if DUBS
        u32 dub = *blk(B_TRK + t) & DUB;
        if ((*blk(B_TRK + t) & ~DUB) == v)  /* the lit one again */
            v |= OPEN;
        v |= dub;
#elif BARS
        if (*blk(B_TRK + t) == v)           /* the lit one again */
            v |= OPEN;
#endif
        *blk(B_TRK + t) = (u8)v;
    }
#if DUBS
    else if (pad == PAD_OVER && !CLEAR_HELD)
        *blk(B_TRK + t) ^= DUB;
#endif
#if OVER && !TAP
    else if (pad == PAD_OVER && !CLEAR_HELD)
        over_tap(t);
#endif
    return 0;
}

/* MIDI In's notes (this, 16 + track, note, velocity): the white keys from middle C are the loops */
u32 c_lp_note(u32 c, u32 id, u32 note, u32 vel)
{
    static const u8 KEY[8] = { 60, 62, 64, 65, 67, 69, 71, 72 };
    u32 t = id - 16;
    if (t < 8 && vel && looper(t))
        for (u32 i = 0; i < 8; i++)
            if (KEY[i] == note) {
#if SAFE
                if (S->tag == TAG)
#endif
                tap(t, i);
                return 0;
            }
    return STOCK_NOTE(c, id, note, vel);
}

#if BEATS
NI static void switch_at_bar(void)          /* the loops that wait for this bar start now */
{
    for (u32 t = 0; t < 8; t++) {
        u32 p = S->sw[t] - 1u;
        if (p > 7)
            continue;
        S->sw[t] = 0;
        if (S->t == t && S->phase == LAYER)
            cancel();
        chain(t, p, 0);
        LOCATE(ENG, t, LENGTH(ENG, t, p | p << 8) - 1, 0);
        if (S->t == t && S->p == p && S->phase == ARMED)
            first_round(BAR);               /* a punched-in loop waits for its step */
    }
}
/* pb: the pulse in the bar, 0-95. A take of no set length and an overdub of a loop that is not whole bars count beats. */
NI static void on_pulse(u32 pb)
{
    u32 u = S->beat ? BEAT : BAR;
#if PUNCH
    S->pb = pb;
#endif
    if (S->phase == REC && pb % u == u - 1 && (S->left == 1 || (S->stop && (!S->beat || S->len < BEAT_MAX || (S->len & 3) == 3)))) {
        S->last = 1;
        louder();
    }
    if (pb % BEAT)
        return;
    if (S->phase == WAIT) {
#if PUNCH
        if (!pb || *blk(B_TRK + S->t) & OPEN) {     /* no set length: from the next beat */
            S->at = pb;
            begin();
        }
#else
        if (!pb)
            begin();
#endif
    } else if (S->phase == ARMED)
        first_round(pb);
#if PUNCH
    else if (!S->phase || S->phase == CLOSE || (pb + BAR - S->at) % u)
#else
    else if (!S->phase || S->phase == CLOSE || pb % u)
#endif
        ;
    else if (S->phase == LAYER) {
        if (!--S->left)
            next_round();
    } else if (!still()) {                  /* the pack was full: the units before this one stay */
        if (S->len)
            finish();
        else
            cancel();
        refuse();
    } else {
        S->len++;
        S->left--;
        if (S->last)
            finish();
    }
    if (!pb)
        switch_at_bar();                    /* last: an overdub it starts counts from the next unit */
}
#endif
/* each pulse of the song (the transport driver), before its notes */
u32 c_lp_beat(u32 drv, u32 a1, u32 a2, u32 a3)
{
#if BEATS
    if (S->tag == TAG)
        on_pulse(R8(R32(drv + 8) + 0x20));
#else
#if BARS
    if (S->tag == TAG && S->phase == REC && R8(R32(drv + 8) + 0x20) == 95 && (S->stop || S->left == 1)) {
        S->last = 1;
        louder();
    }
#endif
    if (S->tag == TAG && S->phase && !R8(R32(drv + 8) + 0x20)) {    /* the pulse in the bar */
        if (S->phase == WAIT)
            begin();
#if OVER
        else if (S->phase == ARMED)
            first_round();
        else if (S->phase == CLOSE)
            ;
        else if (S->phase == LAYER) {
            if (!--S->left)
                next_round();
        }
#endif
#if BARS
        else if (!still()) {                /* the pack was full: the bars before this one stay */
            if (S->len)
                finish();
            else
                cancel();
            refuse();
        } else {
            S->len++;
            S->left--;
            if (S->last)
                finish();
        }
#else
        else if (!--S->left)
            finish();
#endif
    }
#endif
    return NEXT_BEAT(drv, a1, a2, a3);
}

/* a project loads: a take ends, and what it left stays */
u32 c_lp_load(u32 a0, u32 a1, u32 a2, u32 a3)
{
#if BARS
    if (S->tag == TAG && S->phase == REC)
        CORE0_WRITE(0, 0, OD_LEVEL);
#endif
    if (S->tag == TAG && S->phase == REC)
        end_take();
#if OVER
    if (S->tag == TAG && S->phase > ARMED)
        let_go();
#endif
#if SAFE
    u32 keep[4], same = S->tag == HELD && !S->left;     /* a project of this pack: its deletes still go */
    for (u32 i = 0; i < 4; i++)
        keep[i] = same ? S->del[i] : 0;
#endif
    for (u32 i = 0; i < sizeof *S / 4; i++)
        ((volatile u32 *)S)[i] = 0;
    S->tag = TAG;
#if SAFE
    for (u32 i = 0; i < 4; i++)
        S->del[i] = keep[i];
#endif
    if (RRT() && (*blk(0) != 'L' || *blk(1) != 'P'))
        for (u32 i = 0; i < BLK_N; i++)
            *blk(i) = 0;
    return NEXT_LOAD(a0, a1, a2, a3);
}

#if GUARD
/* the stock's save (a1 = what: + 0 its kind, 2 = a project): from now on a file plays the samples */
__attribute__((__used__)) static void saved(u32 a0, u32 what)
{
    (void)a0;
    for (u32 i = 0; i < 4 && R32(what) == 2; i++)
        S->fresh[i] = 0;
#if SAFE
    u32 s = S->slot;                        /* a take or overdub that the saved patterns do not play yet */
    if (R32(what) == 2 && (S->phase == REC || S->phase >= LAYER) && s < 128 && loop_slot(S->t, S->p) != s)
        S->fresh[s >> 5] |= 1u << (s & 31);
#endif
}
__attribute__((naked)) void c_lp_save(void)
{
    __asm__("push {r0-r4, lr}\n bl saved\n pop {r0-r4, lr}\n push {r1-r5, lr}\n mov r4, r1\n b.w SAVE_REST");
}
#endif

/* Duplicate track, and Clear + track: the looper's switch and length */
void c_lp_dup(u32 from, u32 to) { *blk(B_TRK + to) = *blk(B_TRK + from); }
u32 c_lp_wipe(u32 t, u32 a1, u32 a2, u32 a3)
{
#if OVER
    if (S->tag == TAG && S->phase && S->t == t) {
        u32 was = S->phase;
        cancel();
        if (was > ARMED)
            drop(S->slot);
    }
#endif
    if (t < 8)
        *blk(B_TRK + t) = 0;
#if BEATS
    if (t < 8)
        S->sw[t] = 0;
#endif
    return NEXT_WIPE(t, a1, a2, a3);
}

/* the lights, over the stock's and under every page (ctrl, out words, frame) */
#if HELPERS
NI HS u32 lamp(u32 code, u32 lvl) { return SCL(R32(COLOURS + 4 * code), R32(GET(R32(CTRL + O_DIMS), 2)) >> 10 & 1 ? lvl * DIM_LEVEL >> 8 : lvl); }
#else
u32 lamp(u32 code, u32 lvl);
#endif
u32 c_lp_out(u32 c, u32 out, u32 frame, u32 a3)
{
    u32 ret = STOCK_OUT(c, out, frame, a3), mode = R8(CONT + O_MODE);
#if SAFE
    if (S->tag == HELD && R32(HAL_TICK) - S->t0 >= HOLD_MS)
        S->tag = TAG;
#endif
    if (S->tag != TAG || !CIOK())
        return ret;
#if TAP
    if (S->phase >= ARMED && S->stop) {
        S->stop = 0;
        SNAP(S->t, S->p);
    }
#elif OVER
    if (S->phase == ARMED && S->end) {
        S->end = 0;
        SNAP(S->t, S->p);
    }
#endif
#if OVER
    if (S->phase == CLOSE && R32(HAL_TICK) - S->t0 >= CLOSE_MS)
        let_go();
#if GUARD
    u32 round = S->round;                   /* the beat's task can start the next one here */
    if (S->phase == LAYER && loop_slot(S->t, S->p) != (round == 1 ? S->src : S->slot) && S->round == round)     /* undo, or the pattern was cleared */
        cancel();
#endif
#if BEATS
    for (u32 i = 0; i < 8 && !playing(); i++)
        S->sw[i] = 0;
#endif
    if ((S->phase == REC || S->phase == LAYER) && !playing())
#else
    if (S->phase == REC && !playing())
#endif
        cancel();
    for (u32 i = 0; i < 128 && !S->phase; i++)
        if (S->del[i >> 5] >> (i & 31) & 1) {
            if (idle() && !DELETE(SAMPLES, i))
                S->del[i >> 5] &= ~(1u << (i & 31));
            break;
        }
#if KEEP
    if (S->back) {
        u32 b = S->back - 1, bt = b >> 3, bp = b & 7, s = keeps(bt, bp);
        S->back = 0;
        if (s < 128 && !hit(bt, bp)) {
            SNAP(bt, bp);
            u8 *q = pattern(bt, bp);
            q[0] = STEP_NOTE; q[1] = GATE_MAX; q[2] = 1; q[3] = 127; q[4] = 7; q[5] = (u8)s;
            RELOAD(R32(RECS + 4 * bt));
            if (!(stays(bt, bp) && item(R32(ENG + O_POS + 4 * bt), 0) == bp))
                tap(bt, bp);                /* as a loop with its step: plays next */
        }
    }
#endif
    if (R32(CTRL + O_VIEW) != CONT)
        return ret;
    u32 t = item(R32(CONT + O_SELTRK), 0) & 7;
#if KEEP
    if (looper(t))
        fill(t);
#endif
    volatile u32 *o = (volatile u32 *)out + PAD_LEN;
    if (mode == MODE_SMP && t != FXTRK())
        o[PAD_LOOPS - PAD_LEN] = *blk(B_TRK + t) & ON ? lamp(CLR_GREEN, 255) : lamp(CLR_RED, LOW);
    if (mode != MODE_SAMPLES || R8(TPE_OPEN) || !looper(t))
        return ret;
    static const u8 COLOUR[8] = { 0x43, 0x2F, 0x47, 0x4B, 0x37, 0x25, 0x12, 0x3B };      /* the tracks' palette codes */
    u32 pulse = 64 + ((255 - (R32(COLOURS + 4 * CLR_PULSE) & 0xFF)) * 192 >> 8);
#if BEATS
    u32 next = S->sw[t] ? S->sw[t] - 1u : item(R32(ENG + O_CHAINS), t);
#else
    u32 next = item(R32(ENG + O_CHAINS), t);
#endif
    u32 now = item(R32(ENG + O_POS + 4 * t), 0), bad = S->bad && R32(HAL_TICK) - S->bad < FLASH_MS;
#if TAP
    u32 age = (R32(HAL_TICK) - (S->bad & ~63u)) >> 6;
    bad = S->bad && age < FLASH_MS >> 6 && (S->bad >> 3 & 7) == t;
#elif BARS
    u32 flash = (R32(HAL_TICK) - S->bad) >> 6 & 1 ? 0 : 255;
#endif
    for (u32 i = 0; i < 8; i++) {
        u32 v = 0;
#if TAP
        u32 ph = S->t == t && S->p == i ? S->phase : OFF;
        if (bad && (S->bad & 7) == i)
            v = lamp(CLR_RED, age & 1 ? 0 : 255);
#if TAP > 1
        else if (!CLEAR_HELD && (ph >= ARMED || (ph == REC && S->stop)))    /* pulse: what its next start does, red = record; overdubs: both in turn */
            v = ph == ARMED ? lamp(CLR_RED, pulse) : ph != LAYER || S->end ? lamp(COLOUR[t], pulse) : pulse > 160 ? lamp(CLR_RED, 2 * pulse - 256) : lamp(COLOUR[t], 383 - 2 * pulse);
#else
        else if (ph >= ARMED && !CLEAR_HELD)    /* waits, or its last round: the track's colour; overdubs: that and red in turn */
            v = ph != LAYER || S->end ? lamp(COLOUR[t], pulse) : pulse > 160 ? lamp(CLR_RED, 2 * pulse - 256) : lamp(COLOUR[t], 383 - 2 * pulse);
#endif
        else
#endif
#if OVER
        if ((S->phase == WAIT || S->phase == REC) && S->t == t && S->p == i)
#else
        if (S->phase && S->t == t && S->p == i)
#endif
#if BARS
            v = lamp(CLR_RED, S->phase == REC && !S->stop ? 255 : pulse);
#else
            v = lamp(CLR_RED, S->phase == REC ? 255 : pulse);
#endif
#if KEEP
        else if (hit(t, i) || kept(t, i))
#else
        else if (hit(t, i))
#endif
            v = CLEAR_HELD ? lamp(CLR_RED, 255) : lamp(COLOUR[t], next != i ? LOW : now == i ? 255 : pulse);
#if BARS
        else
#if TAP
            v = lamp(CLR_RED, FAINT);
#else
            v = lamp(CLR_RED, !bad || !(S->bad & 1) ? FAINT : flash);
#endif
#else
        else if (bad && !((R32(HAL_TICK) - S->bad) >> 6 & 1))
            v = lamp(CLR_RED, 255);
#endif
        o[8 + i] = v;
#if DUBS
        o[i] = i < 4 ? lamp(CLR_WHITE, i == length(t) && !(*blk(B_TRK + t) & OPEN) ? 255 : LOW)
             : i == 4 ? (*blk(B_TRK + t) & DUB ? lamp(CLR_GREEN, 255) : lamp(CLR_RED, LOW)) : 0;
#elif BARS
        o[i] = i < 4 ? lamp(CLR_WHITE, i == length(t) && !(*blk(B_TRK + t) & OPEN) ? 255 : LOW) : 0;
#else
        o[i] = i < 4 ? lamp(CLR_WHITE, i == length(t) ? 255 : LOW) : 0;
#endif
    }
#if OVER && !TAP
    u32 mine = S->phase && S->t == t;
    if (mine && (S->phase >= ARMED || S->end))
        o[PAD_OVER - PAD_LEN] = lamp(CLR_RED, S->phase == LAYER && !S->end ? 255 : pulse);
#if BARS
    else if (bad && !(S->bad & 1))
        o[PAD_OVER - PAD_LEN] = lamp(CLR_RED, flash);
#endif
    else if (hit(t, next) && loop_slot(t, next) < 128)
        o[PAD_OVER - PAD_LEN] = lamp(CLR_RED, LOW);
#endif
    return ret;
}
