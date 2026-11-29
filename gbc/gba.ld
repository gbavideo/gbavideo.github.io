MEMORY {
    rom (rx)  : ORIGIN = 0x08000000, LENGTH = 8K
    iwram (rwx): ORIGIN = 0x03000000, LENGTH = 28K
    ewram (rwx): ORIGIN = 0x02000000, LENGTH = 256K
}
SECTIONS {
    .text : {
        KEEP(*(.header))
        *(.text*)
        *(.rodata*)
        . = ALIGN(4);
        __iwram_lma = .;
    } > rom

    .iwram : AT(__iwram_lma) {
        __iwram_start = .;
        *(.iwram*)
        *(.data*)
        . = ALIGN(4);
        __iwram_end = .;
    } > iwram

    .bss : {
        __bss_start = .;
        *(.bss*)
        *(COMMON)
        . = ALIGN(4);
        __bss_end = .;
    } > iwram

    .ewram (NOLOAD) : {
        *(.ewram*)
    } > ewram
}
