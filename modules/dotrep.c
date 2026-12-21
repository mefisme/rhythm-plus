/* Dotted Beat Repeat (Rhythm Plus, MIT): the Grid FX settings' second Beat Repeat knob is straight / triplet / dotted.
   Built by dotrep.py. */
#include <stdint.h>

typedef uint32_t u32;
typedef uint8_t u8;

/* a Beat Repeat pad's rate: 0-8 the stock's (1/64T ... 1/4), 9-11 = 1/32D, 1/16D, 1/8D; 1/64 has no dotted length */
static const u8 RATE[3][4] = {
    { 7, 5, 3, 1 },                         /* straight: 1/8, 1/16, 1/32, 1/64 */
    { 6, 4, 2, 0 },                         /* triplet */
    { 11, 10, 9, 1 },                       /* dotted */
};

/* (the second knob 0-2, the length knob 0-3) -> the pad's rate */
u32 c_dr_rate(u32 kind, u32 len) { return RATE[kind > 2 ? 2 : kind][len & 3]; }
