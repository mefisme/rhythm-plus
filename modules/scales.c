/* Note scales (Rhythm Plus, MIT): one root and scale for the project. Shift + Note in the expanded Note View opens and closes the
   page: pads 1-16 = the root (a piano octave), pads 17-32 = 16 scales. With a scale each keyboard row is one octave: the scale's notes from the root, then the
   octave's root. Chromatic keeps the stock's piano. Built by scales.py, which passes the addresses with -D. */
#include <stdint.h>

typedef uint8_t u8;
typedef uint32_t u32;
#define R32(a) (*(volatile u32 *)(a))
#define R8(a) (*(volatile u8 *)(a))
#define NI __attribute__((noinline))

extern volatile u8 *GET(u32 store, u32 item);
extern void CHROMATIC(u8 *kb);
extern void REBUILD(u8 *kb);
extern u32 RRT(void);
extern u32 CIOK(void);
extern u32 SCL(u32 rgb, u32 level);   /* level 0-255 */
extern u32 NEXT_PAD(u32, u32, u32, u32);
extern u32 NEXT_OUT(u32, u32, u32, u32);
extern u32 NEXT_BTN(u32, u32, u32, u32);

#define CTRL 0x200487C8u
#define O_SHIFT 0xC                         /* item 0: Shift held */
#define O_VIEW 0x7C
#define O_DIMS 0x88
#define O_HELD 0xA0                         /* bit = button id held */
#define ID_NOTE 9
#define LED_BTN0 32                         /* out word of button id 0 */
#define CONT 0x20048B9Cu
#define O_MODE 0x264
#define MODE_NOTE 1
#define MODE_WIDE 7                         /* the expanded Note View */
#define KB0 0x200497C4u                     /* track t's keyboard: KB0 + KB_SZ t */
#define KB_SZ 0x1C8
#define K_TAB 8                             /* index (row 8 + column) -> note, 0 = none */
#define K_REV 0x88                          /* note -> its first index, 0xFF = none */
#define K_LINK 0x114                        /* index -> the pad lit with it (a root), 0xFF = none */
#define K_ROWS 0x19C                        /* rows a step of the octave keys */
#define COLOURS 0x20003974u
#define DIM_LEVEL 141                       /* of 256: the stock's dimmed lights */
#define C_WHITE 1
#define C_BLUE 18
#define C_PINK 94
#define LOW 25                              /* the stock piano's note range */
#define HIGH 108
#define CHROM 15                            /* the last scale: the stock's piano */
#define DEFAULT (CHROM << 4)                /* root C */
#define BUILT 0x5C000000u                   /* [STATE] = BUILT | the value the keyboards were last rebuilt for */
#define OPEN (STATE + 4)                    /* 1 = the page is open; 2 = the arpeggiator's (arp.c) */

/* the 16 scales: bit i = i semitones over the root */
static const unsigned short MASK[15] = {
    0x5AD, 0xAB5, 0x6AD, 0x5AB, 0x6B5, 0xAAD, 0x9AD, 0x6B9,     /* natural minor, major, dorian, phrygian, mixolydian, melodic minor, harmonic minor, bebop dorian */
    0x4E9, 0x4A9, 0x9CD, 0x6CD, 0xAD3, 0x9CB, 0x555,            /* blues, minor pentatonic, hungarian minor, ukrainian dorian, marva, todi, whole tone */
};
/* the root pads: pad -> semitone, 0xFF = none (black keys over white keys) */
static const u8 KEYS[16] = { 0xFF, 1, 3, 0xFF, 6, 8, 10, 0xFF, 0, 2, 4, 5, 7, 9, 11, 0xFF };

/* the tail block at BLK_OFF: 'S', 'C', scale << 4 | root, that ^ 0x5A */
static volatile u8 *blk(void) { u32 t = RRT(); return t ? (volatile u8 *)(t + BLK_OFF) : 0; }
NI static u32 value(void)
{
    volatile u8 *b = blk();
    return b && b[0] == 'S' && b[1] == 'C' && (b[2] ^ 0x5A) == b[3] && (b[2] & 15) < 12 ? b[2] : DEFAULT;
}
static void put(u32 v)
{
    volatile u8 *b = blk();
    if (!b)
        return;
    b[0] = 'S';
    b[1] = 'C';
    b[2] = (u8)v;
    b[3] = (u8)(v ^ 0x5A);
}
static u32 item(u32 store, u32 i) { return *GET(store, i); }

static void place(u8 *kb, u32 i, u32 note)
{
    if (note < LOW || note > HIGH)
        return;
    kb[K_TAB + i] = (u8)note;
    if (kb[K_REV + note] == 0xFF)
        kb[K_REV + note] = (u8)i;
}

#ifdef KEY
NI static u32 in_key(u32 n, u32 val)
{
    u32 k = n - (val & 15);
    while (k >= 12)
        k -= 12;
    return MASK[val >> 4] >> k & 1;
}

/* Step Mutate's note x in the scale: the nearest scale note from x back towards v, else past x away from v */
u32 c_sc_key(u32 x, u32 v)
{
    u32 val = value(), d = x > v ? 1 : -1u;
    if (val >> 4 >= CHROM || x == v)
        return x;
    for (u32 n = x; n != v; n -= d)
        if (in_key(n, val))
            return n;
    for (u32 n = x + d; n >= LOW && n <= HIGH; n += d)
        if (in_key(n, val))
            return n;
    return x;
}
#endif

/* the keyboard's builder, after the stock cleared its tables; row 5 is the default view's bottom row */
void c_sc_build(u8 *kb)
{
    u32 v = value(), s = v >> 4, n = 0;
    if (s >= CHROM) {
        CHROMATIC(kb);
        return;
    }
    u32 mask = MASK[s] | 1u << 12;
    for (u32 i = 0; i < 12; i++)
        n += mask >> i & 1;
    kb[K_ROWS] = 1;
    for (u32 r = 0; r < 16; r++) {
        u32 c = 0, base = 72 + (v & 15) + 60 - 12 * r;
        for (u32 i = 0; i <= 12; i++)
            if (mask >> i & 1)
                place(kb, 8 * r + c++, base + i);
    }
    for (u32 i = 0; i < 128; i++) {         /* root pads: a row's octave root and the root of the row above light together */
        u32 c = i & 7, j = c ? i - n - 8 : i + n + 8;
        if (kb[K_TAB + i] && (!c || c == n))
            kb[K_LINK + i] = (u8)(j < 128 && kb[K_TAB + j] ? j : i);
    }
}

NI static u32 wide(void) { return R32(CTRL + O_VIEW) == CONT && R8(CONT + O_MODE) == MODE_WIDE && !R8(TPE_OPEN); }
#ifdef ARP
static u32 page(void) { return R8(OPEN) == 1 && wide(); }
#else
static u32 page(void) { return R8(OPEN) && wide(); }
#endif

/* the button presses (ctrl, id): Shift + Note in the expanded Note View opens or closes the page */
u32 c_sc_btn(u32 c, u32 id, u32 a2, u32 a3)
{
    if (id != ID_NOTE || !CIOK() || !wide() || !item(R32(CTRL + O_SHIFT), 0))
        return NEXT_BTN(c, id, a2, a3);
#ifdef ARP
    R8(OPEN) = (u8)(R8(OPEN) < 2 ? R8(OPEN) + 1 : 0);
#else
    R8(OPEN) ^= 1;
#endif
    R32(CTRL + O_HELD) |= 1u << ID_NOTE;    /* the stock's release sees its press */
    return 0;
}

/* the track view's pads (CONT, pad, velocity), after every page over it */
u32 c_sc_pad(u32 c, u32 pad, u32 vel, u32 a3)
{
    if (!page() || pad > 31 || !CIOK())
        return NEXT_PAD(c, pad, vel, a3);
    u32 v = value();
    if (pad >= 16)
        put((pad - 16) << 4 | (v & 15));
    else if (KEYS[pad] != 0xFF)
        put((v & 0xF0) | KEYS[pad]);
    return 0;
}

#ifdef ARP
#define lamp c_sc_lamp                      /* arp.c uses it too */
NI u32 lamp(u32 code, u32 lvl) { return SCL(R32(COLOURS + 4 * code), R32(GET(R32(CTRL + O_DIMS), 2)) >> 10 & 1 ? lvl * DIM_LEVEL >> 8 : lvl); }
#else
NI static u32 lamp(u32 code, u32 lvl) { return SCL(R32(COLOURS + 4 * code), R32(GET(R32(CTRL + O_DIMS), 2)) >> 10 & 1 ? lvl * DIM_LEVEL >> 8 : lvl); }
#endif

/* the lights (ctrl, out words, frame): a changed scale rebuilds the keyboards; the open page is drawn; it closes with the view */
u32 c_sc_out(u32 c, u32 out, u32 frame, u32 a3)
{
    u32 ret = NEXT_OUT(c, out, frame, a3);
    if (!CIOK())
        return ret;
    u32 v = value();
    if (R32(STATE) != (BUILT | v)) {
        R32(STATE) = BUILT | v;
        for (u32 t = 0; t < 8; t++)
            REBUILD((u8 *)(KB0 + KB_SZ * t));
    }
    if (!wide())
        R8(OPEN) = 0;
    if (!page())
        return ret;
    volatile u32 *o = (volatile u32 *)out;
    u32 s = v >> 4, root = v & 15, mask = s < CHROM ? MASK[s] | MASK[s] << 12 : 0xFFFFFF;
    u32 white = lamp(C_WHITE, 255), in = lamp(C_BLUE, 160), off = lamp(C_BLUE, 40), pink = lamp(C_PINK, 90);
    for (u32 p = 0; p < 16; p++) {
        u32 k = KEYS[p];
        o[p] = k == 0xFF ? 0 : k == root ? white : mask >> (k + 12 - root) & 1 ? in : off;
        o[16 + p] = p == s ? white : pink;
    }
    o[LED_BTN0 + ID_NOTE] = lamp(C_PINK, 255);
    return ret;
}
