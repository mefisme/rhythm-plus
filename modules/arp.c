/* Arpeggiator (Rhythm Plus, MIT): the keys held in a track's Note View play one after the other on the clock. A page behind the scale page
   (Shift + Note) puts its settings on K1-K6. Notes go through the stock's key press, so Record writes them on the steps.
   Built by arp.py in pieces (PART 1-4) that go in separate gaps. */
#include <stdint.h>

typedef uint8_t u8;
typedef uint32_t u32;
typedef int32_t s32;
#define R32(a) (*(volatile u32 *)(a))
#define R8(a) (*(volatile u8 *)(a))
#define NI __attribute__((noinline))

extern volatile u8 *GET(u32 store, u32 item);
extern u32 CIOK(void);
extern u32 RRT(void);

#define CTRL 0x200487C8u
#define CONT 0x20048B9Cu
#define O_VIEW 0x7C
#define O_SELTRK 0x25C
#define O_MODE 0x264
#define MODE_NOTE 1
#define MODE_WIDE 7                         /* the expanded Note View */
#define NV0 0x2004A604u                     /* track t's Note View: NV0 + NV_SZ t */
#define NV_SZ 0x1B4
#define NV_FIXED 0x30                       /* item 2, bit 1: fixed velocity */
#define NV_KEYS 0x4C                        /* + 8 + index -> note */
#define NV_STEP 0x78                        /* item 1: the step held, 0xFF = none */
#define FIXED_VEL 0x60
#define DRV 0x2003C200u                     /* the transport driver: [[+ 8] + 0x20] = the pulse in the bar, 0-95 */
#define BAR 96
#define SPAN (3 * BAR)                      /* every speed fits a whole number of times */

#define TRACKS 8
#define KEYS 8                              /* the most notes a track holds */
#define NO_PAD 0xFF                         /* a latched note's pad */
#define HIGH 108
enum { SPEED, MODE, KIND, OCTAVES, LENGTH, LATCH, NSET };
enum { UP, DOWN, UPDOWN, PLAYED, RANDOM, OUTSIDE };

typedef struct {
    u8 note[KEYS], vel[KEYS], pad[KEYS];    /* in the order they were pressed */
    u8 n, pos, left, on;                    /* notes, the next place, pulses until the note ends, the note that sounds */
} Run;
typedef struct {
    u32 tag;                                /* TAG once a project has loaded */
    u32 seed;
    unsigned short count;                   /* pulses, 0 .. SPAN - 1 */
    u8 bar, play, last, knob, frames;       /* the bar of 3, playing, the last place in the bar, the knob shown and its frames left */
    signed char turn;                       /* clicks towards the next value */
    Run run[TRACKS];
#ifdef RUNONLY
    u32 live;                               /* a bit a pad: pressed while stopped, so the stock has its key too */
#elif defined RESTART
    u32 phase;                              /* stopped: BPM x 24 a ms, a pulse at 60000 */
#endif
} State;
#define TAG 0x41525031u
#define S ((volatile State *)STATE)

/* the block at BLK_OFF in the project's tail: MARK, then NSET bytes a track */
#define MARK 0x31505241u                    /* "ARP1" */

u32 c_ar_get(u32 t, u32 k);
void c_ar_put(u32 t, u32 k, u32 v);
void c_ar_end(u32 t);
void c_ar_fire(u32 t);
u32 c_ar_held(u32 t);
void c_ar_off(u32 t);
#if defined RESTART && !defined RUNONLY
void c_ar_step(void);
#endif
u32 c_ar_muted(u32 t);

#if PART == 1                               /* the clock */
extern u32 KEY_ON(u32 view, u32 note, u32 vel);
extern u32 KEY_OFF(u32 view, u32 note);
/* the stock's pulse handler: its first two instructions, then the rest */
__attribute__((naked, noinline)) static u32 stock_pulse(u32 a, u32 b, u32 c, u32 d) { __asm volatile("push {r4, lr}\n mov r4, r0\n b.w PULSE_REST"); }
static const u8 PULSES[3][4] = { { 24, 12, 6, 3 }, { 16, 8, 4, 2 }, { 36, 18, 9, 3 } };   /* straight, triplet, dotted; no dotted 1/32 */
static const u8 EIGHTHS[5] = { 1, 2, 4, 6, 8 };                                            /* the note's length, in 1/8 of the time to the next */

NI static void off(u32 t)
{
    volatile Run *r = &S->run[t];
#ifdef ONESENDER
    u32 note = r->on;
    r->on = 0;                              /* before the send: another task can run in the middle of it */
    if (note)
        KEY_OFF(NV0 + NV_SZ * t, note);
#else
    if (r->on)
        KEY_OFF(NV0 + NV_SZ * t, r->on);
    r->on = 0;
#endif
}
#ifdef RESTART
void c_ar_off(u32 t) { off(t); }
#endif
u32 c_ar_held(u32 t)
{
    volatile Run *r = &S->run[t];
    for (u32 i = 0; i < r->n; i++)
        if (r->pad[i] != NO_PAD)
            return 1;
    return 0;
}
#ifdef ONESENDER
void c_ar_end(u32 t) { S->run[t].n = 0; }   /* only the clock sends: its next tick, within 1 ms, ends the note */
#else
void c_ar_end(u32 t) { off(t); S->run[t].n = 0; }
#endif

static u32 pulses(u32 t) { u32 sp = c_ar_get(t, SPEED); return sp ? PULSES[c_ar_get(t, KIND)][sp - 1] : 0; }

/* the next note, its velocity << 8 */
static u32 next(u32 t, volatile Run *r, u32 n)
{
    u32 total = n * (c_ar_get(t, OCTAVES) + 1), mode = c_ar_get(t, MODE), i;
    u32 round = mode == UPDOWN && total > 1 ? 2 * total - 2 : total, p = r->pos % round, after = p + 1;
    i = p;
    if (mode == DOWN)
        i = total - 1 - p;
    else if (mode == UPDOWN && p >= total)
        i = round - p;
    else if (mode == OUTSIDE)
        i = p & 1 ? total - 1 - p / 2 : p / 2;
    else if (mode == RANDOM && total > 1) {      /* never the same place twice */
        S->seed = S->seed * 1664525u + 1013904223u;
        after = i = (p + 1 + (S->seed >> 16) % (total - 1)) % total;
    }
    r->pos = (u8)after;
    u32 k = i % n, at = k;
    for (u32 a = 0; mode != PLAYED && a < n; a++) {
        u32 lower = 0;
        for (u32 b = 0; b < n; b++)
            lower += r->note[b] < r->note[a];
        if (lower == k)
            at = a;
    }
    u32 note = r->note[at] + 12 * (i / n);
    while (note > HIGH)
        note -= 12;
    return note | r->vel[at] << 8;
}

/* plays track t's next note now */
void c_ar_fire(u32 t)
{
    volatile Run *r = &S->run[t];
    off(t);
    u32 n = r->n;
#ifdef ONESENDER
    if (!n)                                 /* the chord went while the last note's end was sent */
        return;
#endif
    u32 note = next(t, r, n), len = pulses(t) * EIGHTHS[c_ar_get(t, LENGTH)] >> 3;
#ifdef MUTES
    if (c_ar_muted(t))                      /* silent, but it keeps its place */
        return;
#endif
#ifdef ONESENDER
    r->left = (u8)(len ? len : 1);
    KEY_ON(NV0 + NV_SZ * t, note & 0xFF, note >> 8);
    r->on = (u8)note;                       /* after the send, so an end can not go out before its note */
#else
    r->on = (u8)note;
    r->left = (u8)(len ? len : 1);
    KEY_ON(NV0 + NV_SZ * t, note & 0xFF, note >> 8);
#endif
}

/* one pulse */
#if !defined RESTART || defined RUNONLY
static inline __attribute__((always_inline))
#endif
void c_ar_step(void)
{
    u32 play = *GET(TRANSPORT, 0) != 0, was = S->play;
#ifdef RUNONLY
    if (!play) {                            /* c_ar_tick ends the notes */
        S->play = 0;
        return;
    }
    if (was && R8(R32(DRV + 8) + 0x20) == S->last)           /* one step of the arp for each place of the playhead */
        return;
#endif
    S->play = (u8)play;
    if (play) {
        u32 at = R8(R32(DRV + 8) + 0x20);
        if (!was)
            S->bar = 0;
        else if (at < S->last)
            S->bar = (u8)(S->bar == 2 ? 0 : S->bar + 1);
        S->last = (u8)at;
        S->count = (unsigned short)(S->bar * BAR + at);
    } else
        S->count = (unsigned short)(S->count >= SPAN - 1 ? 0 : S->count + 1);
#ifdef RESTART
    if (play && !was)                       /* Play: each chord from its first note */
        for (u32 t = 0; t < TRACKS; t++)
            S->run[t].pos = 0;
#endif
    for (u32 t = 0; t < TRACKS; t++) {
        volatile Run *r = &S->run[t];
        if (!r->n) {
            if (r->on)                      /* a load took its keys away */
                off(t);
            continue;
        }
        u32 every = pulses(t);
#ifdef RUNONLY
        if (!every) {
#else
        if (!every || (was && !play && !c_ar_held(t))) {     /* switched off, or Stop with only latched notes */
#endif
            c_ar_end(t);
            continue;
        }
        if (r->left && !--r->left)
            off(t);
#ifdef MUTES
        if (r->on && c_ar_muted(t))
            off(t);
#endif
        if (S->count % every == 0)
            c_ar_fire(t);
    }
}
/* each clock pulse, 24 a beat; after the pattern's own notes */
u32 c_ar_pulse(u32 a, u32 b, u32 c, u32 d)
{
    u32 ret = stock_pulse(a, b, c, d);
    if (S->tag == TAG && CIOK())
        c_ar_step();
    return ret;
}
#endif

#if PART == 2                               /* the keys, the settings and what else changes a track */
extern u32 PRESS(u32 view, u32 pad, u32 vel);
extern u32 RELEASE(u32 view, u32 pad);
extern u32 KEY_IDX(u32 view, u32 pad);
extern u32 NEXT_LOAD(u32, u32, u32, u32);
extern u32 NEXT_WIPE(u32, u32, u32, u32);
extern void NEXT_DUP(u32 from, u32 to);
static const u8 LAST[NSET] = { 4, 5, 2, 3, 4, 1 };      /* each setting's last value */
static const u8 FIRST[NSET] = { 0, UP, 0, 0, 2, 0 };    /* its default: off, up, straight, 1 octave, half length, no latch */

NI static volatile u8 *blk(void) { u32 t = RRT(); return t ? (volatile u8 *)(t + BLK_OFF) : 0; }
static u32 marked(volatile u8 *b) { return (b[0] | b[1] << 8 | b[2] << 16 | (u32)b[3] << 24) == MARK; }

u32 c_ar_get(u32 t, u32 k)
{
    volatile u8 *b = blk();
    u32 v = b && marked(b) ? b[4 + NSET * t + k] : 0xFF;
    return v > LAST[k] ? FIRST[k] : v;
}
void c_ar_put(u32 t, u32 k, u32 v)
{
    volatile u8 *b = blk();
    if (!b)
        return;
    if (!marked(b)) {
        for (u32 i = 0; i < TRACKS * NSET; i++)
            b[4 + i] = 0xFF;                /* read as the default */
        for (u32 i = 0; i < 4; i++)
            b[i] = (u8)(MARK >> 8 * i);
    }
    b[4 + NSET * t + k] = (u8)v;
}

/* a track's Note View: a key pressed */
u32 c_ar_press(u32 v, u32 pad, u32 vel)
{
    u32 t = (v - NV0) / NV_SZ;
    volatile Run *r = &S->run[t];
    if (S->tag != TAG || !CIOK() || !c_ar_get(t, SPEED) || *GET(R32(v + NV_STEP), 1) != 0xFF)
        return PRESS(v, pad, vel);
#ifdef RUNONLY
    u32 note = R8(R32(v + NV_KEYS) + 8 + KEY_IDX(v, pad)), n;
    u32 ret = 0;                            /* stopped: the key plays as in the stock, and Play starts the arp with it */
    S->live &= ~(1u << pad);
    if (!*GET(TRANSPORT, 0)) {
        S->live |= 1u << pad;
        ret = PRESS(v, pad, vel);
    }
#else
    u32 note = R8(R32(v + NV_KEYS) + 8 + KEY_IDX(v, pad)), n, others = 0;
    enum { ret = 0 };
#endif
    if (!note)
        return ret;
    if (!c_ar_held(t))                      /* the first key of a new chord */
        r->n = r->pos = 0;
    n = r->n;
    for (u32 i = 0; i < n; i++)
        if (r->note[i] == note)
            return ret;
    if (n >= KEYS)
        return ret;
    r->note[n] = (u8)note;
    r->vel[n] = (u8)(*GET(R32(v + NV_FIXED), 2) & 2 ? FIXED_VEL : vel);
    r->pad[n] = (u8)pad;
#ifndef RUNONLY
    for (u32 i = 0; i < TRACKS; i++)
        others |= i != t && S->run[i].n;
#endif
    r->n = (u8)(n + 1);
#ifndef RUNONLY
    if (!n && !others && !*GET(TRANSPORT, 0)) {              /* stopped: the first note sounds at once */
        S->count = 0;
#ifdef RESTART
        S->phase = 0;
#endif
        c_ar_fire(t);
    }
#endif
    return ret;
}
/* a key let go; one that was not ours is the stock's */
u32 c_ar_release(u32 v, u32 pad)
{
    u32 t = (v - NV0) / NV_SZ, j = 0, n = S->run[t].n, ours = 0, latch = c_ar_get(t, LATCH);
    volatile Run *r = &S->run[t];
    if (S->tag != TAG)
        return RELEASE(v, pad);
    for (u32 i = 0; i < n; i++) {
        u32 p = r->pad[i];
        if (p == pad) {
            ours = 1;
            if (!latch)
                continue;
            p = NO_PAD;
        }
        r->note[j] = r->note[i];
        r->vel[j] = r->vel[i];
        r->pad[j++] = (u8)p;
    }
    if (!ours)
        return RELEASE(v, pad);
    if (j)
        r->n = (u8)j;
    else
        c_ar_end(t);
#ifdef RUNONLY
    if (S->live >> pad & 1)
        return RELEASE(v, pad);
#endif
    return 0;
}

u32 c_ar_load(u32 a, u32 b, u32 c, u32 d)   /* a project has loaded */
{
    if (S->tag != TAG)                      /* power-on: the RAM is random */
        for (u32 i = 0; i < sizeof(State) / 4; i++)
            ((volatile u32 *)STATE)[i] = 0;
    for (u32 t = 0; t < TRACKS; t++)
        S->run[t].n = 0;                    /* the next pulse ends the note */
    S->tag = TAG;
    return NEXT_LOAD(a, b, c, d);
}
u32 c_ar_wipe(u32 t, u32 a, u32 b, u32 c)   /* Clear + track */
{
    if (S->tag == TAG && t < TRACKS) {
        c_ar_end(t);
        for (u32 k = 0; k < NSET; k++)
            c_ar_put(t, k, FIRST[k]);
    }
    return NEXT_WIPE(t, a, b, c);
}
void c_ar_dup(u32 from, u32 to)             /* Duplicate + track: the settings, not the notes */
{
    NEXT_DUP(from, to);
    c_ar_end(to);
    for (u32 k = 0; k < NSET; k++)
        c_ar_put(to, k, c_ar_get(from, k));
}
#endif

#if PART == 3                               /* the page: K1-K6, and the lights */
extern u32 NEXT_KNOB(u32, u32, u32, u32);
extern u32 NEXT_OUT(u32, u32, u32, u32);
extern u32 KEY_IDX(u32 view, u32 pad);
extern u32 LAMP(u32 code, u32 level);
#define LED_NOTE (32 + 9)
#define LED_KNOB0 60
#define CLICKS 10                           /* a knob's clicks for the next value */
#define SHOW 60                             /* light frames that a turned knob's value stays on pads 1-16 */
#define C_ARP 0x2F                          /* yellow */
#define C_WHITE 1
static const u8 VALUES[NSET] = { 5, 6, 3, 4, 5, 2 };

static u32 sel(void) { return *GET(R32(CONT + O_SELTRK), 0) & 7; }
static u32 mode(void) { return R32(CTRL + O_VIEW) == CONT && !R8(TPE_OPEN) ? R8(CONT + O_MODE) : 0; }
NI static u32 page(void) { return S->tag == TAG && R8(PAGE) == 2 && mode() == MODE_WIDE && CIOK(); }

/* the knobs (ctrl, knob, clicks) */
u32 c_ar_knob(u32 c, u32 k, u32 d, u32 a3)
{
    if (!page())
        return NEXT_KNOB(c, k, d, a3);
    if (k >= NSET)
        return 0;
    u32 t = sel();
    s32 v = (s32)c_ar_get(t, k), turn = (S->knob == k ? S->turn : 0) + (s32)d;
    if (turn >= CLICKS || turn <= -CLICKS) {
        v += turn > 0 ? 1 : -1;
        turn = 0;
        if (v >= 0 && v < VALUES[k]) {
            c_ar_put(t, k, (u32)v);
            if (!v && (k == SPEED || (k == LATCH && !c_ar_held(t))))
                c_ar_end(t);
        }
    }
    S->knob = (u8)k;
    S->turn = (signed char)turn;
    S->frames = SHOW;
    return 0;
}

/* the lights (ctrl, out words, frame): the arp's notes on the keys, the page's knobs and the value of the knob turned last */
u32 c_ar_out(u32 c, u32 out, u32 frame, u32 a3)
{
    u32 ret = NEXT_OUT(c, out, frame, a3), m = mode();
    if (S->tag != TAG || !CIOK())
        return ret;
    u32 t = sel(), v = NV0 + NV_SZ * t, keys = m == MODE_NOTE || m == MODE_WIDE;
    for (u32 i = 0; i < TRACKS; i++) {      /* keys held in a Note View that is gone count as let go */
        if ((keys && i == t) || !c_ar_held(i))
            continue;
        for (u32 j = 0; j < KEYS; j++)
            S->run[i].pad[j] = NO_PAD;
        if (!c_ar_get(i, LATCH))
            c_ar_end(i);
    }
    if (!keys || R8(PAGE) == 1)
        return ret;
    volatile u32 *o = (volatile u32 *)out;
    volatile Run *r = &S->run[t];
    for (u32 p = m == MODE_WIDE ? 0 : 16; r->n && p < 32; p++) {
        u32 note = R8(R32(v + NV_KEYS) + 8 + KEY_IDX(v, p));
        for (u32 i = 0; note && i < r->n; i++)
            if (r->note[i] == note)
                o[p] = LAMP(C_ARP, 255);
        if (note && note == r->on)
            o[p] = LAMP(C_WHITE, 255);
    }
    if (!page())
        return ret;
    for (u32 k = 0; k < 8; k++)
        o[LED_KNOB0 + k] = k < NSET ? LAMP(C_ARP, 30 + 225 * c_ar_get(t, k) / (VALUES[k] - 1u)) : 0;
    o[LED_NOTE] = LAMP(C_ARP, 255);
    if (S->frames) {
        u32 k = S->knob, x = c_ar_get(t, k);
        S->frames--;
        for (u32 p = 0; p < 16; p++)
            o[p] = p < VALUES[k] ? LAMP(C_ARP, p == x ? 255 : 40) : 0;
    }
    return ret;
}
#endif

#if PART == 4                               /* the clock stopped, and mute */
#ifdef MUTES
#define PLAYERS 0x200470D4u                 /* 0x190 a track: + 0x28 a store, item 0 = muted */
/* held keys sound and record on a muted track, as the stock's do: Mute silences what plays on by itself */
u32 c_ar_muted(u32 t) { return *GET(R32(PLAYERS + 0x190 * t + 0x28), 0) && !c_ar_held(t); }
#endif
extern u32 NEXT_TICK(u32, u32, u32, u32);
#define CLK_STATE 0x2001273Eu               /* the clock's state: 3 = it runs; else stopped, or its start waits (count-in, external clock) */
#define CLK_RUNS 3
#ifdef RUNONLY
/* the clock's tick, each ms: Stop ends the notes; the chords stay for the next Play */
u32 c_ar_tick(u32 a, u32 b, u32 c, u32 d)
{
#ifdef ONESENDER
    u32 stopped = R8(CLK_STATE) != CLK_RUNS || !*GET(TRANSPORT, 0);
    if (S->tag == TAG && CIOK()) {
        for (u32 t = 0; t < TRACKS; t++)
            if (stopped || !S->run[t].n)
                c_ar_off(t);
        if (stopped)
            S->play = 0;
    }
#else
    if (S->tag == TAG && (R8(CLK_STATE) != CLK_RUNS || !*GET(TRANSPORT, 0)) && CIOK()) {
        for (u32 t = 0; t < TRACKS; t++)
            c_ar_off(t);
        S->play = 0;
    }
#endif
    return NEXT_TICK(a, b, c, d);
}
#else
/* the clock's tick, each ms: the arp's own pulses while the clock gives none */
u32 c_ar_tick(u32 a, u32 b, u32 c, u32 d)
{
    if (S->tag == TAG && R8(CLK_STATE) != CLK_RUNS && CIOK()) {
        if (*GET(TRANSPORT, 0))             /* playing, the start waits: silent until step 1 */
            for (u32 t = 0; t < TRACKS; t++)
                c_ar_off(t);
        else {
            u32 ph = S->phase + *GET(TEMPO, 0) * 24u;
            if (S->play || ph >= 60000) {   /* Stop: at once */
                ph = S->play ? 0 : ph - 60000;
                c_ar_step();
            }
            S->phase = ph;
        }
    }
    return NEXT_TICK(a, b, c, d);
}
#endif
#endif
