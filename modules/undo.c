/* Undo (Rhythm Plus, MIT; the idea and its Clear + Duplicate from CIRCUIT-HACKS RC by Ghillermo, MIT): packed copies of patterns
   in the backup SRAM, made before each edit that destroys steps. Built by undo.py, which passes the addresses with -D. */
#include <stdint.h>

typedef uint8_t u8;
typedef uint32_t u32;
#define R32(a) (*(volatile u32 *)(a))
#define R8(a) (*(volatile u8 *)(a))
#define FN(a) ((u32)(a) | 1)
#define PARAM_GET ((u8 *(*)(u32, u32))FN(0x0803FC58))
#define RELOAD ((void (*)(u32))FN(0x08048932))      /* the edit stores from the shown pattern, notified */
#define RRT ((u32 (*)(void))FN(C_RRT))
#define CIOK ((u32 (*)(void))FN(C_CIOK))
#define STEPFX ((void (*)(u32, u32, u32 *, u32))FN(C_STEPFX))

#define CTRL 0x200487C8u
#define O_VIEW 0x7C
#define O_HELD 0xA0
#define CONT 0x20048B9Cu
#define O_SELTRK 0x25C
#define O_MODE 0x264
#define MODE_SIDECHAIN 8
#define RECS 0x2003D380u                    /* [+ 4 t]: track t's record: + 0x28 the shown pattern's store */
#define REC_TAIL 0x29110                    /* the session: its tail, track 0's pattern 0, a track's 8 patterns */
#define REC_PATS 0x2E4
#define REC_TRK 0x5140
#define PAT_SZ 0xA28
#define P_LANES 0x128                       /* the automation, after the steps and the settings */
#define TRANSPORT 0x200122B0u               /* item 1: recording */
#define HAL_TICK 0x20006F3Cu
#define COLOURS 0x20003974u
#define CLR_READY 0x7D                      /* Step Mutate's green */
#define CLR_RED 0x55
#define READY_DIM 2                         /* a shift: a quarter of the light */
#define FLASH_MS 384
#define ID_REC 16
#define ID_PLAY 17
#define ID_CLEAR 23
#define ID_DUP 24
#define ID_SHIFT 27
#define LED_DUP 56
#define BIT(n) (1u << (n))

#define NI __attribute__((noinline))
#define LOW __attribute__((noinline, section(".low")))      /* in Easy Start's gap; the rest fills another */

/* the copies: the backup SRAM; undo.py's load stub starts it and empties it at each project load */
#define BKP 0x40024000u
#define BKP_END (BKP + 4096u)
struct state {                              /* STATE, 20 B */
    u32 used;                               /* the end of the copies */
    u32 take;                               /* counts the presses of Clear, Duplicate and Record */
    u32 t0, lit;                            /* the last undo's tick and its flash, a palette code */
    u32 eaten;                              /* a Duplicate press the stock did not get; the release stub clears it */
#ifdef HAND
    u32 hand_t, hand_key;                   /* the last pad press or knob turn: its tick and pattern; NONE = the next starts a group */
#endif
#ifdef TRACK_DUP
    u32 dup;                                /* this hold of Duplicate: the track to copy + 1 | the armed one + 1 << 4; D_OFF = not a track copy */
    u32 led;                                /* the light that flashes */
#endif
};
#define S ((volatile struct state *)STATE)
#ifdef TRACK_DUP
#define D_OFF 0xFFu
#define LED_TRK0 32
#define CLR_PULSE 0x0A                      /* the palette entry that pulses */
#define FXTRK ((u32 (*)(void))FN(C_FXTRK))  /* the Grid FX track */
#define SCL ((u32 (*)(u32, u32))FN(C_SCL))  /* (colour, level 0-255) */
#define COPY ((u32 (*)(u32, u32))FN(C_COPY))
#define FLASH(n) (S->led = (n))
#ifdef DUP_GREEN
#define CLR_DUP 0x1E                        /* the held Duplicate button's green */
#define O_DIMS 0x88
#define DIMMED (R32(PARAM_GET(R32(CTRL + O_DIMS), 2)) & BIT(10))
#define DIM_LEVEL 140                       /* the stock's dimmed lights */
#else
#define CLR_DUP CLR_READY
#endif
#else
#define FLASH(n) ((void)0)
#endif

/* a copy: a word (its length in bytes, 4-aligned | key << 16 | take << 24), then the pattern and its 32 steps' effects as
   (count as expected, count of bytes that follow, the bytes) */
#define K_REDO 0x80u
#ifdef HAND
#define K_HAND 8u                           /* taken at a pad or knob that may change nothing: the redos stay until it did */
#define GROUP_MS 1000                       /* changes by hand with shorter pauses are one undo */
#define SM_PAGE ((R8(SM_SLOT) & 17) == 1)   /* Step Mutate's settings page shows */
#else
#define K_HAND 0u
#endif
#define KEY(t, p) ((t) | (p) << 4)          /* track, pattern */
#define NONE 0xFFu
#define N_ALL (PAT_SZ + 128u)

struct pat { u8 *p; u32 fx[32]; };          /* fx: inverted, all ones = no effects */

NI static u32 expected(u32 i)               /* an empty pattern: no notes (gate 1 step, chance 100 %, no flip), automation or effects */
{
    static const u8 STEP[8] = { 0, 6, 0, 0, 7, 0xFF, 0, 0 };
    return i < 256 ? STEP[i & 7] : i < P_LANES ? 0 : 0xFF;
}
NI static u8 *at(struct pat *a, u32 i) { return i < PAT_SZ ? a->p + i : (u8 *)a->fx + (i - PAT_SZ); }
NI static u32 plain(struct pat *a, u32 i) { return i >= N_ALL || *at(a, i) == expected(i); }

#ifdef HAND
NI static void poke(u32 o, u32 v) { if (o < BKP_END) R8(o) = (u8)v; }
NI static u32 pack(struct pat *a, u32 o)    /* the copy's bytes from o on: their end; past BKP_END = no room, nothing written there */
{
    for (u32 i = 0; i < N_ALL;) {
        u32 h = o, n = 0;
        for (; n < 255 && i < N_ALL && plain(a, i); n++)
            i++;
        poke(h, n);
        o += 2;
        for (n = 0; n < 255 && !(plain(a, i) && plain(a, i + 1)); n++)
            poke(o++, *at(a, i++));
        poke(h + 1, n);
    }
    return (o + 3) & ~3u;
}
#else
NI static u32 pack(struct pat *a, u32 o)    /* the copy's bytes from o on: their end, 0 = no room */
{
    for (u32 i = 0; i < N_ALL;) {
        u32 h = o, n = 0;
        for (; n < 255 && i < N_ALL && plain(a, i); n++)
            i++;
        R8(h) = (u8)n;
        o += 2;
        for (n = 0; n < 255 && !(plain(a, i) && plain(a, i + 1)); n++) {
            if (o >= BKP_END - 4)
                return 0;
            R8(o++) = *at(a, i++);
        }
        R8(h + 1) = (u8)n;
    }
    return (o + 3) & ~3u;
}
#endif
NI static u32 unpack(struct pat *a, u32 o, u32 write)   /* 1: the pattern is not as the copy at o */
{
    u32 diff = 0, i = 0;
    for (o += 4; i < N_ALL;) {
        u32 skip = i + R8(o), end = skip + R8(o + 1);
        for (o += 2; i < end; i++) {
            u32 v = i < skip ? expected(i) : R8(o++);
            u8 *q = at(a, i);
            if (*q != v) {
                diff = 1;
                if (write)
                    *q = (u8)v;
            }
        }
    }
    return diff;
}

NI static u32 find(u32 key)                 /* the newest copy of that key, 0 = none */
{
    u32 last = 0;
    for (u32 o = BKP; o < S->used; o += R32(o) & 0xFFFF)
        if ((R8(o + 2) & ~K_HAND) == key)
            last = o;
    return last;
}
NI static void drop(u32 o)
{
    u32 n = R32(o) & 0xFFFF, end = S->used - n;
    for (; o < end; o += 4)
        R32(o) = R32(o + n);
    S->used = end;
}
/* the pattern as the newest copy of key; the oldest copies go when there is no room, but not the newest one of `keep` */
#ifdef HAND
LOW static void push(struct pat *a, u32 key, u32 keep)
{
    u32 o = S->used, n = pack(a, o + 4) - o;
    if (n > BKP_END - o) {
        while (o = S->used, n > BKP_END - o) {
            if (o == BKP || find(keep) == BKP)
                return;
            drop(BKP);
        }
        pack(a, o + 4);
    }
    R32(o) = n | key << 16 | S->take << 24;
    S->used = o + n;
}
#else
NI static void push(struct pat *a, u32 key, u32 keep)
{
    u32 o, end;
    while (o = S->used, !(end = pack(a, o + 4))) {
        if (o == BKP || find(keep) == BKP)
            return;
        drop(BKP);
    }
    R32(o) = (end - o) | key << 16 | S->take << 24;
    S->used = end;
}
#endif

NI static u32 bring(struct pat *a, u32 key)
{
    u32 t = key & 7, p = key >> 4 & 7, tail = RRT();
    if (!tail || !S->used)
        return 0;
    a->p = (u8 *)(tail - REC_TAIL + REC_PATS + REC_TRK * t + PAT_SZ * p);
    STEPFX(t, p, a->fx, 0);
    return 1;
}
#ifdef HAND
NI static void drop_redo(u32 key)
{
    for (u32 e; (e = find(key | K_REDO));)
        drop(e);
}
LOW static void snap2(u32 key, u32 hand)     /* before an edit; hand: K_HAND, or 0 for an edit that does change the pattern */
{
    struct pat a;
    if (!bring(&a, key))
        return;
    u32 e = find(key), diff = !e || unpack(&a, e, 0);
    if (!hand || (e && diff && R8(e + 2) & K_HAND))
        drop_redo(key);
    if (diff)
        push(&a, key | hand, NONE);
    else {
        e = find(key);
        R8(e + 2) = (u8)(key | hand);
        R8(e + 3) = (u8)S->take;
    }
}
NI static void snap(u32 key) { S->hand_key = NONE; snap2(key, 0); }
#else
NI static void snap(u32 key)                /* before an edit */
{
    struct pat a;
    if (!bring(&a, key))
        return;
    for (u32 e; (e = find(key | K_REDO));)
        drop(e);
    push(&a, key, NONE);
}
#endif
void c_un_snap(u32 t, u32 p) { snap(KEY(t, p)); }

NI static u32 held(void) { return R32(CTRL + O_HELD); }
NI static u32 on_track(void) { return CIOK() && R32(CTRL + O_VIEW) == CONT && R8(CONT + O_MODE) != MODE_SIDECHAIN; }
NI static u32 shown(void)                   /* the selected track's shown pattern */
{
    u32 t = *PARAM_GET(R32(CONT + O_SELTRK), 0) & 7;
    return KEY(t, *PARAM_GET(R32(R32(RECS + 4 * t) + 0x28), 0) & 7u);
}
NI static void snap_once(void)              /* one copy of a pattern for each press of Clear, Duplicate or Record */
{
    u32 key = shown(), e = find(key);
    if (!e || R8(e + 3) != (u8)S->take)
        snap(key);
}
#ifdef HAND
LOW static void settle(void)                 /* Clear pressed: did the last group by hand change the pattern? If not, its copy goes */
{
    struct pat a;
    u32 key = shown(), e = find(key);
    if (!e || !(R8(e + 2) & K_HAND) || !bring(&a, key))
        return;
    if (unpack(&a, e, 0)) {
        R8(e + 2) = (u8)key;
        drop_redo(key);
    } else
        drop(e);
}
LOW void c_un_edit(void)                        /* a pad pressed, a knob turned */
{
#ifdef TRACK_DUP
    S->dup = D_OFF;
#endif
    if (!on_track())
        return;
    if (held() & (BIT(ID_CLEAR) | BIT(ID_DUP))) {
        snap_once();
        return;
    }
    if (SM_PAGE || (*PARAM_GET(TRANSPORT, 0) && *PARAM_GET(TRANSPORT, 1)))
        return;
    u32 key = shown(), t = R32(HAL_TICK), same = key == S->hand_key && t - S->hand_t < GROUP_MS;
    S->hand_key = key;
    S->hand_t = t;
    if (!same)
        snap2(key, K_HAND);
}
#else
void c_un_edit(void)
{
    if (held() & (BIT(ID_CLEAR) | BIT(ID_DUP)) && on_track())
        snap_once();
}
#endif

NI static void undo(u32 redo)               /* redo: 0 or K_REDO */
{
    struct pat a;
    u32 t = shown(), key = t | redo, e;
    if (!bring(&a, t))
        return;
    S->t0 = R32(HAL_TICK);
    S->lit = CLR_RED;
    FLASH(LED_DUP);
    while ((e = find(key)) && !unpack(&a, e, 0))
        drop(e);                            /* as the pattern is now: nothing changed after that copy */
    if (!e)
        return;
    push(&a, key ^ K_REDO, key);
    e = find(key);
    unpack(&a, e, 1);
    drop(e);
    STEPFX(t & 7, t >> 4, a.fx, 1);
#ifdef HAND
    if ((e = find(t)))
        R8(e + 2) = (u8)t;
    S->hand_key = NONE;
#endif
    RELOAD(R32(RECS + 4 * (t & 7)));
    S->lit = CLR_READY;
}

#ifdef TRACK_DUP
/* Duplicate held: a track to copy, then the track to replace, twice; the first track again = no track chosen. The stock still
   selects each track. */
LOW static void dup_press(u32 t)
{
    u32 d = S->dup, src = d & 15, n = t + 1;
    if (d == D_OFF || t == FXTRK())
        return;
    if (!src)
        d = n;
    else if (src == n)
        d = 0;
    else if (d >> 4 != n)
        d = src | n << 4;
    else {
        d = src;
        S->lit = COPY(src - 1, t) ? CLR_DUP : CLR_RED;
        S->t0 = R32(HAL_TICK);
        S->led = LED_TRK0 + t;
        S->hand_key = NONE;
    }
    S->dup = d;
}
#ifdef DUP_GREEN
LOW static u32 lamp(u32 rgb) { return DIMMED ? SCL(rgb, DIM_LEVEL) : rgb; }
#else
#define lamp(rgb) (rgb)
#endif
/* the track to copy pulses green, the armed one red */
LOW static void dup_lights(u32 out)
{
    u32 d = S->dup, lvl = 64 + ((255 - (R32(COLOURS + 4 * CLR_PULSE) & 0xFF)) * 192 >> 8);
    for (u32 c = CLR_DUP; d != D_OFF && d; d >>= 4, c = CLR_RED)
        if (d & 15)
            R32(out + 4 * (LED_TRK0 - 1 + (d & 15))) = lamp(SCL(R32(COLOURS + 4 * c), lvl));
}
#endif

/* ---- called by undo.py's stubs in front of the stock's button, pad, knob and light code */
/* (ctrl, id); 1: the stock does not get the button */
u32 c_un_btn(u32 c, u32 id)
{
    u32 dup = id == ID_DUP;
    if (dup && held() & BIT(ID_CLEAR) && on_track()) {
        undo(held() & BIT(ID_SHIFT) ? K_REDO : 0);
        S->eaten = 1;
        return 1;
    }
#ifdef HAND
    if (id == ID_CLEAR && on_track())
        settle();
#ifdef TRACK_DUP
    if (dup)
        S->dup = 0;
    if (id < 8 && (held() & (BIT(ID_CLEAR) | BIT(ID_DUP) | BIT(ID_SHIFT))) == BIT(ID_DUP) && on_track())
        dup_press(id);
#endif
    if (dup || id == ID_CLEAR || id == ID_REC || id == ID_PLAY)
        S->take++;
    else if (id >= 8 && id != ID_SHIFT && held() & (BIT(ID_CLEAR) | BIT(ID_DUP)))
        c_un_edit();
#else
    if (dup || id == ID_CLEAR || id == ID_REC)
        S->take++;
    else if (id >= 8 && id != ID_PLAY && id != ID_SHIFT)
        c_un_edit();
#endif
    return 0;
}

/* ---- before the stock clears or pastes a pattern (record, pattern), from any view */
void c_un_clear(u32 rec, u32 p)
{
    for (u32 t = 0; t < 8; t++)
        if (R32(RECS + 4 * t) == rec)
            snap(KEY(t, p));
}

/* ---- the lights, after the output stage (ctrl, out words, frame) */
void c_un_out(u32 out)
{
    if (!on_track())
        return;
    if (*PARAM_GET(TRANSPORT, 1))
        snap_once();
    u32 lit = S->lit, e = R32(HAL_TICK) - S->t0, h = held(), rgb;
#ifdef TRACK_DUP
    u32 spot = LED_DUP;
    if (h & BIT(ID_DUP))
        dup_lights(out);
    if (lit && e < FLASH_MS)
        spot = S->led;
#else
#define spot LED_DUP
#define lamp(rgb) (rgb)
#endif
    if (lit && e < FLASH_MS)
        rgb = e >> 6 & 1 ? 0 : lamp(R32(COLOURS + 4 * lit));
    else if (h & BIT(ID_CLEAR) && find(shown() | (h & BIT(ID_SHIFT) ? K_REDO : 0)))
        rgb = R32(COLOURS + 4 * CLR_READY) >> READY_DIM & 0x3F3F3F;
    else
        return;
    R32(out + 4 * spot) = rgb;
}
