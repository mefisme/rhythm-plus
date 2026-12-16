/* Duplicate track (Rhythm Plus, MIT; the gesture from Circuit Remix by Ghillermo, MIT): track `to` becomes a copy of track `from`.
   Built by trackdup.py, which passes the addresses with -D. undo.c has the buttons and lights. */
#include <stdint.h>

typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
#define R32(a) (*(volatile u32 *)(a))
#define FN(a) ((u32)(a) | 1)
#define PARAM_GET ((u8 *(*)(u32, u32))FN(0x0803FC58))
#define PARAM_PUT ((u8 *(*)(u32, u32))FN(0x0803FD26))       /* the value to write; then COMMIT */
#define COMMIT ((void (*)(u32))FN(0x0803FBEC))
#define GET ((u8 (*)(u32, u32))FN(0x08046410))              /* (0x10 + track, parameter) */
#define SET ((void (*)(u32, u32, u32, u32))FN(0x08031A38))  /* (PARAMS, 0x10 + track, parameter, value) */
#define PARAMS 0x20010E10u
#define RELOAD ((void (*)(u32))FN(0x08048932))              /* the edit stores from the shown pattern, notified */
#define SYNC ((void (*)(u32, u32, u32))FN(C_PCSYNC))        /* (track, parameter, value): the views' knob stores */
#define RRT ((u32 (*)(void))FN(C_RRT))
#define GRANULAR ((u32 (*)(u32, u32, u32))FN(C_GRDUP))
#define GFX_SEND ((void (*)(u32, u32))FN(C_SENDDUP))
#define SNAP ((void (*)(u32, u32))FN(C_SNAP))               /* undo.c: a copy of (track, pattern) */

#define NPARAM 25                           /* sound, play mode, mixer, sends, side chain */
#define PLAYERS 0x200470D4u                 /* 0x190 a track: + 0x60 the selected sample's store */
#define VIEWS 0x20048D60u                   /* [+ 4 t]: the track's sound view: + 0x4E its pitch, + 0x64 the address of K4's half steps */
#define RECS 0x2003D380u                    /* [+ 4 t]: track t's record: + 4 its patterns */
#define PATS_SZ 0x5140u                     /* 8 patterns with their settings and automation */
#define NPATS 8

/* stretch.c's record "ST": a sum, then 3 bytes a track, and its State's gscan and gprev */
static void stretch(u32 from, u32 to)
{
    volatile u8 *b = (volatile u8 *)(RRT() + ST_BLK);
    volatile u16 *scan = (volatile u16 *)(ST_SLOT + 36);
    u8 v[3], sum = b[2] ^ 0x5A;
    for (u32 i = 0; i < 3; i++) {
        v[i] = b[4 + 3 * from + i];
        sum += (u8)(v[i] - b[4 + 3 * to + i]);
    }
    if (b[0] != 'S')                        /* no record: stretch is off on every track */
        return;
    __asm volatile("cpsid i" ::: "memory");
    for (u32 i = 0; i < 3; i++)
        b[4 + 3 * to + i] = v[i];
    b[2] = sum ^ 0x5A;
    __asm volatile("cpsie i" ::: "memory");
    scan[to] = scan[from];
    scan[8 + to] = scan[8 + from];
}

/* 0: refused, nothing changed */
u32 c_td_copy(u32 from, u32 to)
{
    if (!RRT() || !GRANULAR(GSTATE, from, to))
        return 0;
    stretch(from, to);
    GFX_SEND(from, to);
#ifdef C_LPDUP
    ((void (*)(u32, u32))FN(C_LPDUP))(from, to);       /* the looper's switch and length */
#endif
    for (u32 i = 0; i < NPARAM; i++) {
        u32 v = GET(16 + from, i);
        SET(PARAMS, 16 + to, i, v);
        SYNC(to, i, v);
    }
    u32 a = R32(VIEWS + 4 * from), b = R32(VIEWS + 4 * to);
    *(volatile u8 *)(b + 0x4E) = *(volatile u8 *)(a + 0x4E);
    *(volatile u8 *)R32(b + 0x64) = *(volatile u8 *)R32(a + 0x64);
    b = R32(PLAYERS + 0x190 * to + 0x60);
    *PARAM_PUT(b, 0) = *PARAM_GET(R32(PLAYERS + 0x190 * from + 0x60), 0);
    COMMIT(b);
    for (u32 p = 0; p < NPATS; p++)
        SNAP(to, p);
    a = R32(R32(RECS + 4 * from) + 4);
    b = R32(R32(RECS + 4 * to) + 4);
    for (u32 i = 0; i < PATS_SZ; i += 4)
        R32(b + i) = R32(a + i);
    RELOAD(R32(RECS + 4 * to));
    return 1;
}
