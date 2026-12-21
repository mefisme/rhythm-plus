/* Dotted Gater (Rhythm Plus, MIT): the Gater settings' second knob is straight / triplet / dotted. Built by dotgate.py. */
#include <stdint.h>

typedef uint8_t u8;
typedef uint32_t u32;
#define R8(a) (*(volatile u8 *)(a))

extern void WR16(u32 core, u32 word, u32 at);   /* word << 8; at bit 15 = Y */

#define PAIRS ((const u8 *)0x08030E84)      /* the stock's rate 0-11 -> (a, b): the gate's period is 2^b / a beats */
#define THIRD 1365                          /* 4096 / 3, 0.024 % low: the clock restart keeps the error from growing */
#define CLOCK_SPAN 24                       /* beats; every stock and dotted period fits a whole number of times */
#define RESET 0x800000

/* a Gater pad's rate: 0-11 the stock's (1/32T ... 1 bar), 12-17 = 1 bar dotted ... 1/32 dotted */
u32 c_dg_word(u32 rate)
{
    if (rate < 12)
        return PAIRS[2 * rate] << 12 | PAIRS[2 * rate + 1];
    return THIRD << 12 | (25 - rate);
}

/* (the second knob 0-2, the length knob 0-5: 1 bar ... 1/32) -> the pad's rate */
u32 c_dg_rate(u32 kind, u32 len) { return kind > 1 ? 12 + len : 11 - 2 * len - kind; }

/* the stock's beat clock to the three DSP readers; the Gater's restarts every CLOCK_SPAN beats */
void c_dg_clock(u32 v, u32 reset)
{
    u32 w = (v * 0xBA6A + 0x80) >> 8, r = reset ? RESET : 0, n = reset ? 0 : R8(STATE) + 1;
    WR16(0, (w + r) << 8, 0x8113);
    WR16(0, (w + r) << 8, 0x8114);
    if (n >= CLOCK_SPAN) {
        n = 0;
        r = RESET;
    }
    R8(STATE) = (u8)n;
    WR16(0, (w + r) << 8, 0x8115);
}
