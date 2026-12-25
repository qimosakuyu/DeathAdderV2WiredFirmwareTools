/* DeathAdder V2 Wired (0084, v1.04.01_r1, PAW3399, Cortex-M0) combined 0B:86 livehook + replay.
 * Compacted into INIT cave (0x200024F0..0x2000270C, 540 B).
 * Offline Unicorn simulation only. No hardware/flashing claims.
 */
#include <stdint.h>

#define PKT_BUF          ((volatile uint8_t *)0x04000BA4u)
#define PERSIST_RAM_BASE ((volatile uint32_t *)0x04006800u)
#define PERSIST_MAGIC1   0x44325731u /* "D2W1" */
#define PERSIST_MAGIC2   0xBBCDADCEu /* verbatim stock persist magic2 */
#define PERSIST_MAX      16u

typedef void (*void_fn)(void);
typedef uint32_t (*spi_read_fn)(uint32_t reg);
typedef void (*spi_write_fn)(uint32_t reg, uint32_t val);

#define STOCK_0B_HANDLER ((void_fn)0x2000BF55u)
#define STOCK_SPI_READ   ((spi_read_fn)0x2000DC25u)
#define STOCK_SPI_WRITE  ((spi_write_fn)0x2000DCB9u)

__attribute__((noinline))
static uint32_t persist_cnt(volatile uint32_t *ram) {
    return (ram[0] == PERSIST_MAGIC1 && ram[1] == PERSIST_MAGIC2 && ram[2] <= PERSIST_MAX) ? ram[2] : 0u;
}

__attribute__((noinline))
static uint8_t spi_op(uint8_t bank, uint8_t reg, uint8_t val, uint32_t mode) {
    /* mode: 0=write, 1=read, 2=replay(with 0D:48 bit0 RMW) */
    if (bank) STOCK_SPI_WRITE(0x7Fu, bank);
    if (mode != 0u && (mode == 1u || (bank == 0x0Du && reg == 0x48u))) {
        uint8_t cur = (uint8_t)STOCK_SPI_READ(reg);
        val = (mode == 1u) ? cur : (uint8_t)((cur & 0xFEu) | (val & 0x01u));
    }
    if (mode != 1u) STOCK_SPI_WRITE(reg, val);
    if (bank) STOCK_SPI_WRITE(0x7Fu, 0u);
    return val;
}

void overlay(void) {
    volatile uint8_t *pkt = PKT_BUF;
    if (pkt[6] != 0x0Bu || pkt[7] != 0x86u) {
        STOCK_0B_HANDLER();
        return;
    }

    uint8_t op = pkt[8];
    if (op == 0x1Fu && pkt[5] >= 17u) {
        const uint8_t *t;
        __asm__("mov %0, pc\n\t.short 0xE007\n\t.byte 0x09,0x03,0x5B,0x1B,0x2B,0x33,0x37,0x35,0x29,0x3B,0x31,0x2F,0x23,0x2F,0xAF,0x1C" : "=l"(t));
        pkt[8] = 0xAAu;
        for (uint32_t i = 0u; i < 16u; ++i) pkt[9u + i] = (uint8_t)(t[i] ^ 0x5Au);
        return;
    }

    if (pkt[5] != 4u || (uint8_t)(op - 1u) > 3u) {
        pkt[0] = 5u;
        return;
    }

    volatile uint32_t *ram = PERSIST_RAM_BASE;
    uint32_t cnt = persist_cnt(ram);
    uint8_t bank = 0u, reg = 0u, val = (uint8_t)cnt;
    if (op == 3u) {
        ram[2] = 0u;
        __asm__ volatile("" ::: "memory");
        ram[0] = PERSIST_MAGIC1;
        ram[1] = PERSIST_MAGIC2;
        val = 0u;
    } else if (op < 3u) {
        bank = pkt[9]; reg = pkt[10]; val = pkt[11];
        if (bank > 0x18u || reg >= 0x7Fu) {
            pkt[0] = 5u;
            return;
        }
        if (op == 1u) {
            uint32_t key = ((uint32_t)bank << 16) | ((uint32_t)reg << 8);
            uint32_t slot = cnt;
            for (uint32_t i = 0u; i < cnt; i++) {
                if ((ram[3u + i] & 0xFFFF00u) == key) { slot = i; break; }
            }
            if (slot >= PERSIST_MAX) {
                pkt[0] = 3u; pkt[8] = 0xEEu;
                return;
            }
            spi_op(bank, reg, val, 0u);
            ram[3u + slot] = key | (uint32_t)val;
            if (slot == cnt) ram[2] = cnt + 1u;
            __asm__ volatile("" ::: "memory");
            ram[0] = PERSIST_MAGIC1;
            ram[1] = PERSIST_MAGIC2;
        } else {
            val = spi_op(bank, reg, 0u, 1u);
        }
    }
    pkt[8] = 0xAAu; pkt[9] = bank; pkt[10] = reg; pkt[11] = val;
}

void post_init_replay(void) {
    volatile uint32_t *ram = PERSIST_RAM_BASE;
    uint32_t cnt = persist_cnt(ram);
    for (uint32_t i = 0u; i < cnt; i++) {
        uint32_t e = ram[3u + i];
        uint8_t bank = (uint8_t)(e >> 16), reg = (uint8_t)(e >> 8);
        if (bank <= 0x18u && reg < 0x7Fu) {
            spi_op(bank, reg, (uint8_t)e, 2u);
        }
    }
}
