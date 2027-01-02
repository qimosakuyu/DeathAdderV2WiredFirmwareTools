/*
 * wired_lateread_dav2wired.c (R3.2)
 *
 * NXP LPC51U68 (ARM Cortex-M0+) OP1 8k v2 1.13-style USB0 SOF + EP1_IN
 * adaptive late-read / phase-lock patch for Razer DeathAdder V2 Wired
 * (PID 0084, stock FW v1.04.01, PAW3399 Focus+).
 *
 * R3.2 Semantics & Timer Boundary (addressing R1..R3.2 Audits):
 * - Evaluates CTIMER0->TC wraparound & SOF staleness BEFORE polled_this_sof.
 * - On the first poll after a new SOF, initializes wraps_since_sof = (now < last_sof_tc) ? 1 : 0
 *   so a timer wraparound occurring before the first poll is never missed (R3.2-01).
 * - On subsequent polls, now <= prev_tc detects both normal wraps and exact N*1 ms same-phase
 *   wraps (96 MHz CTIMER0->TC = 10.417 ns/tick; two distinct main-loop iterations in the same
 *   1 ms frame cannot observe now == prev_tc).
 * - SOF-loss recovery threshold is elapsed >= FRAME_TICKS (1000 us / 96,000 ticks) without a
 *   new SOF, clearing sof_seen & polled_this_sof and passing through to STOCK_MOTION_TASK
 *   regardless of whether the prior frame already fired; normal frames (< 1000 us) remain
 *   strictly single-call once polled_this_sof is set.
 * - FAILSAFE_TICKS (950 us / 91,200 ticks) is an unpolled-frame defensive upper guard (above
 *   MAX_TARGET_TICKS = 850 us), NOT the SOF-loss recovery threshold.
 * - Observable range & boundary: read-only CTIMER0->TC (mod 96,000) covers all sub-1 ms polls
 *   and exact N*1 ms same-phase wraps; a hypothetical single-iteration stall > (1000 + delta) us
 *   landing at now > prev_tc without crossing last_sof_tc cannot be distinguished in a single
 *   call without reading a 32-bit monotonic 1 ms counter.
 *
 * Zero edits to existing 0B:86 hook inside init cave @ 0x200024F0.
 */

#include <stdint.h>

#define USB0_INTSTAT        (*(volatile uint32_t *)0x40084020u)
#define CTIMER0_TC          (*(volatile uint32_t *)0x40008008u)

#define USB_INTSTAT_EP1IN   (1u << 3)
#define USB_INTSTAT_FRAME   (1u << 30)

#define FRAME_TICKS         96000u   /* 96 MHz * 1000 us (SOF-loss recovery threshold) */
#define DEFAULT_LATE_TICKS  67200u   /* 700 us after SOF */
#define SPI_MARGIN_TICKS    15360u   /* 160 us before EP1_IN */
#define MIN_TARGET_TICKS     9600u   /* 100 us floor */
#define MAX_TARGET_TICKS    81600u   /* 850 us ceiling */
#define FAILSAFE_TICKS      91200u   /* 950 us unpolled-frame defensive guard */
#define PHASE_MIN_TICKS     12000u   /* 125 us */
#define PHASE_MAX_TICKS     90000u   /* 937.5 us */

#define SENSOR_MODE_BYTE    (*(volatile uint8_t *)0x040003F5u)
#define POLL_DIVIDER_BYTE   (*(volatile uint8_t *)0x04000AFBu)
#define MS_COUNTER_BYTE     (*(volatile uint8_t *)0x040004FFu)

typedef void (*usb_isr_fn_t)(void *handle);
typedef void (*void_fn_t)(void);

#define STOCK_USB_ISR_FN    ((usb_isr_fn_t)0x20005251u)
#define STOCK_MOTION_TASK   ((void_fn_t)0x20009409u)

typedef struct {
    volatile uint32_t magic;
    volatile uint32_t last_sof_tc;
    volatile uint32_t ep1in_phase_ticks;
    volatile uint32_t sof_seq;
    volatile uint32_t ep1in_seq;
    volatile uint32_t lateread_fires;
    volatile uint32_t last_seen_sof_seq;
    volatile uint32_t last_poll_tc;
    volatile uint32_t wraps_since_sof;
    volatile uint32_t sof_loss_recoveries;
    volatile uint8_t  sof_seen;
    volatile uint8_t  ep1in_seen;
    volatile uint8_t  polled_this_sof;
    volatile uint8_t  reserved;
} lateread_state_t;

/* Placed in SRAM0 tail (RWX) right after hook code */
#define STATE ((lateread_state_t *)0x2000F4C0u)

static inline uint32_t wrap_delta(uint32_t now, uint32_t ref) {
    if (now >= ref) {
        uint32_t d = now - ref;
        return (d < FRAME_TICKS) ? d : (FRAME_TICKS - 1u);
    }
    uint32_t d = (FRAME_TICKS - ref) + now;
    return (d < FRAME_TICKS) ? d : (FRAME_TICKS - 1u);
}

__attribute__((section(".text.usb0_isr_hook"), used))
void usb0_isr_hook(void *usb_handle) {
    uint32_t intstat = USB0_INTSTAT;
    uint32_t now = CTIMER0_TC;
    if (now >= FRAME_TICKS) {
        now = 0u;
    }

    lateread_state_t *st = STATE;
    if (st->magic != 0x44383452u) { /* "D84R" */
        st->magic = 0x44383452u;
        st->last_sof_tc = now;
        st->ep1in_phase_ticks = DEFAULT_LATE_TICKS + SPI_MARGIN_TICKS;
        st->sof_seq = 0u;
        st->ep1in_seq = 0u;
        st->lateread_fires = 0u;
        st->last_seen_sof_seq = 0u;
        st->last_poll_tc = now;
        st->wraps_since_sof = 0u;
        st->sof_loss_recoveries = 0u;
        st->sof_seen = 0u;
        st->ep1in_seen = 0u;
        st->polled_this_sof = 0u;
        st->reserved = 0u;
    }

    if (intstat & USB_INTSTAT_FRAME) {
        st->last_sof_tc = now;
        st->sof_seq += 1u;
        st->sof_seen = 1u;
        st->polled_this_sof = 0u;
    }

    if ((intstat & USB_INTSTAT_EP1IN) && st->sof_seen) {
        uint32_t phase = wrap_delta(now, st->last_sof_tc);
        if (phase < PHASE_MIN_TICKS) phase = PHASE_MIN_TICKS;
        if (phase > PHASE_MAX_TICKS) phase = PHASE_MAX_TICKS;
        if (!st->ep1in_seen) {
            st->ep1in_phase_ticks = phase;
            st->ep1in_seen = 1u;
        } else {
            uint32_t cur = st->ep1in_phase_ticks;
            st->ep1in_phase_ticks = cur - (cur >> 3) + (phase >> 3);
        }
        st->ep1in_seq += 1u;
    }

    STOCK_USB_ISR_FN(usb_handle);
}

__attribute__((section(".text.motion_poll_hook"), used))
void motion_poll_hook(void) {
    lateread_state_t *st = STATE;

    /* Failsafe: bypass if SOF absent, calibration mode (mode != 0), or divider > 1 ms */
    if (st->magic != 0x44383452u || !st->sof_seen ||
        SENSOR_MODE_BYTE != 0u || POLL_DIVIDER_BYTE > 1u) {
        STOCK_MOTION_TASK();
        return;
    }

    uint32_t now = CTIMER0_TC;
    if (now >= FRAME_TICKS) {
        now = 0u;
    }

    /* R3.2-01: Track CTIMER0 wraparounds & SOF staleness BEFORE polled_this_sof check.
     * On first poll after a new SOF, count a wrap if TC already wrapped (now < last_sof_tc).
     */
    uint32_t prev_tc = st->last_poll_tc;
    uint32_t crossed_sof_mark = 0u;
    if (st->sof_seq != st->last_seen_sof_seq) {
        st->last_seen_sof_seq = st->sof_seq;
        st->wraps_since_sof = (now < st->last_sof_tc) ? 1u : 0u;
    } else {
        if (now <= prev_tc) {
            st->wraps_since_sof += 1u;
        }
        if (prev_tc < st->last_sof_tc && now >= st->last_sof_tc) {
            crossed_sof_mark = 1u;
        }
    }
    st->last_poll_tc = now;

    uint32_t elapsed;
    if (crossed_sof_mark || st->wraps_since_sof >= 2u ||
        (st->wraps_since_sof == 1u && now >= st->last_sof_tc)) {
        elapsed = FRAME_TICKS; /* >= 1000 us with no new SOF */
    } else if (st->wraps_since_sof == 1u) {
        elapsed = (FRAME_TICKS - st->last_sof_tc) + now;
    } else {
        elapsed = wrap_delta(now, st->last_sof_tc);
    }

    /* R3.2-01/03: >= 1000 us (FRAME_TICKS) without a new SOF -> SOF lost!
     * Clear sof_seen & polled_this_sof and immediately pass through to stock motion task.
     */
    if (elapsed >= FRAME_TICKS) {
        st->sof_seen = 0u;
        st->polled_this_sof = 0u;
        st->sof_loss_recoveries += 1u;
        STOCK_MOTION_TASK();
        return;
    }

    /* Strictly single-call within a normal (< 1000 us) SOF frame */
    if (st->polled_this_sof) {
        return;
    }

    uint32_t target = DEFAULT_LATE_TICKS;
    if (st->ep1in_seen) {
        uint32_t ph = st->ep1in_phase_ticks;
        if (ph >= SPI_MARGIN_TICKS) {
            target = ph - SPI_MARGIN_TICKS;
        } else {
            target = (FRAME_TICKS + ph) - SPI_MARGIN_TICKS;
        }
        if (target < MIN_TARGET_TICKS) target = MIN_TARGET_TICKS;
        if (target > MAX_TARGET_TICKS) target = MAX_TARGET_TICKS;
    }

    if (elapsed < target && elapsed < FAILSAFE_TICKS) {
        return;
    }

    st->polled_this_sof = 1u;
    st->lateread_fires += 1u;

    uint8_t div = POLL_DIVIDER_BYTE;
    MS_COUNTER_BYTE = (div == 0u) ? 1u : div;

    STOCK_MOTION_TASK();
}
