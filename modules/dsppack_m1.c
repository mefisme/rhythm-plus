/* DSP blocks range-coded late in the build: the directory at DIR lists them. */
#include <stdint.h>
typedef uint32_t u32;

struct ent { u32 block, bits, size; };
#define T ((const struct ent *)(DIR + 4))
#define HZ_SEND ((void (*)(u32, u32, u32))(SENDER | 1))
#define STOCK_SEND ((void (*)(u32, u32))(SEND | 1))
#define NEXT_CORE1 ((void (*)(u32, u32))(CORE1 | 1))

/* 1 = sent from its packed copy */
static u32 packed(u32 block, u32 core) {
    for (u32 i = 0; i < NENT; i++)
        if (T[i].block == block) {
            if (!((u32 (*)(void))(C_RST | 1))()) for (;;) {}   /* no ring: never send packed bytes */
            HZ_SEND(T[i].bits, T[i].size, core);
            return 1;
        }
    return 0;
}

/* core 0: every block but mode 0's */
void c_m1_core0(u32 block, u32 core) { if (!packed(block, core)) STOCK_SEND(block, core); }

/* core 1: every block, before dsppack's own sender */
void c_m1_core1(u32 block, u32 core) { if (!packed(block, core)) NEXT_CORE1(block, core); }
