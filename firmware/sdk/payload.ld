/* Linker script for Charmera Firmware Studio PIE payload (ARM7TDMI).
 * Linked at 0, relocated via GOT by crt0.S. Avoid static pointer tables.
 */
ENTRY(_start)
SECTIONS
{
    . = 0;
    .text : { KEEP(*(.text.start)) *(.text*) *(.rodata*) }
    .got  : { __got_start = .; *(.got.plt) *(.got) __got_end = .; }
    .data : { *(.data*) . = ALIGN(4); }
    .bss  : { __bss_start = .; *(.bss*) *(COMMON) . = ALIGN(4); __bss_end = .; }
    /DISCARD/ : { *(.ARM.exidx*) *(.ARM.attributes) *(.comment) }
}
