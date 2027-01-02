MEMORY
{
  TAIL (rwx) : ORIGIN = 0x2000F260, LENGTH = 0x0400
}

SECTIONS
{
  .text.entry : {
    KEEP(*(.text.usb0_isr_hook))
    KEEP(*(.text.motion_poll_hook))
    *(.text*)
    *(.rodata*)
  } > TAIL

  .bss (NOLOAD) : {
    *(.bss*)
    *(COMMON)
  } > TAIL

  /DISCARD/ : {
    *(.ARM.exidx*)
    *(.ARM.attributes*)
    *(.comment*)
  }
}
