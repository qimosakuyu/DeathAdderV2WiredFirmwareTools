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

#define STOCK_0B_HANDLER stock_0b_handler
#define STOCK_SPI_READ   stock_spi_read
#define STOCK_SPI_WRITE  stock_spi_write

extern void stock_0b_handler(void);
extern uint32_t stock_spi_read(uint32_t reg);
extern void stock_spi_write(uint32_t reg, uint32_t val);

static uint32_t persist_ctl(volatile uint32_t *ram, uint32_t set_cnt);
static uint32_t spi_op(uint32_t bank, uint32_t reg, uint32_t val, uint32_t mode);

__attribute__((section(".text.overlay")))
void overlay(void) {
    volatile uint8_t *pkt = PKT_BUF;
    if (*(volatile uint16_t *)(pkt + 6) != 0x860Bu) {
        STOCK_0B_HANDLER();
        return;
    }

    uint8_t op = pkt[8];
    if (op == 0x1Fu && pkt[5] >= 17u) {
        const uint8_t *t;
        __asm__ volatile(".align 2\n\tmov %0, pc\n\t.short 0xE007\n\t.byte 0x09,0x03,0x5B,0x1B,0x2B,0x33,0x37,0x35,0x29,0x3B,0x31,0x2F,0x23,0x2F,0xAF,0x1C" : "=l"(t));
        pkt[8] = 0xAAu;
        uint32_t i = 16u;
        do { --i; pkt[9u + i] = (uint8_t)(t[i] ^ 0x5Au); } while (i);
        return;
    }

    if (pkt[5] != 4u || (uint8_t)(op - 1u) > 3u) goto err5;

    volatile uint32_t *ram = PERSIST_RAM_BASE;
    uint32_t cnt = persist_ctl(ram, 0xFFu);
    uint8_t out = (uint8_t)cnt, err;
    if (op >= 3u) {
        pkt[9] = 0u; pkt[10] = 0u;
        if (op == 3u) { cnt = 0u; out = 0u; goto do_stamp; }
    } else {
        uint8_t bank = pkt[9], reg = pkt[10], val = pkt[11];
        if (bank > 0x18u || reg >= 0x7Fu || (op != 1u && val)) goto err5;
        uint32_t key = ((uint32_t)bank << 16) | ((uint32_t)reg << 8);
        uint32_t slot = cnt;
        if (op == 1u) {
            for (uint32_t i = 0u; i < cnt; i++) {
                if ((ram[3u + i] & 0xFFFF00u) == key) { slot = i; break; }
            }
            if (slot >= PERSIST_MAX) {
                err = 0xEEu;
                goto err3;
            }
        }
        out = (uint8_t)spi_op(bank, reg, val, op - 1u);
        if (op == 1u) {
            if (out != val) {
                pkt[11] = out;
                err = 0xDDu;
                goto err3;
            }
            ram[3u + slot] = key | (uint32_t)val;
            if (slot == cnt) cnt++;
do_stamp:
            persist_ctl(ram, cnt);
        }
    }
    pkt[8] = 0xAAu; pkt[11] = out;
    return;
err3:
    pkt[0] = 3u; pkt[8] = err;
    return;
err5:
    pkt[0] = 5u;
}

void post_init_replay(void) {
    volatile uint32_t *ram = PERSIST_RAM_BASE;
    uint32_t cnt = persist_ctl(ram, 0xFFu);
    for (uint32_t i = 0u; i < cnt; i++) {
        uint32_t e = ram[3u + i];
        uint8_t bank = (uint8_t)(e >> 16), reg = (uint8_t)(e >> 8);
        if (bank <= 0x18u && reg < 0x7Fu) {
            spi_op(bank, reg, (uint8_t)e, 2u);
        }
    }
}

__attribute__((noinline))
static uint32_t persist_ctl(volatile uint32_t *ram, uint32_t set_cnt) {
    if (set_cnt <= PERSIST_MAX) {
        ram[2] = set_cnt;
        __asm__ volatile("" ::: "memory");
        ram[0] = PERSIST_MAGIC1;
        ram[1] = PERSIST_MAGIC2;
        return 0u;
    }
    return (ram[0] == PERSIST_MAGIC1 && ram[1] == PERSIST_MAGIC2 && ram[2] <= PERSIST_MAX) ? ram[2] : 0u;
}

__attribute__((noinline))
static uint32_t spi_op(uint32_t bank, uint32_t reg, uint32_t val, uint32_t mode) {
    /* mode: 0=write+readback, 1=read, 2=replay(with 0D:48 bit0 RMW) */
    if (bank) STOCK_SPI_WRITE(0x7Fu, bank);
    if (mode == 2u && bank == 0x0Du && reg == 0x48u) {
        val = (STOCK_SPI_READ(reg) & 0xFEu) | (val & 0x01u);
    }
    if (mode != 1u) STOCK_SPI_WRITE(reg, val);
    if (mode != 2u) val = STOCK_SPI_READ(reg) & 0xFFu;
    if (bank) STOCK_SPI_WRITE(0x7Fu, 0u);
    return val;
}
