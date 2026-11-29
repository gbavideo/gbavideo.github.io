#include "gba_base.h"
#include "ff.h"
#include "diskio.h"

#define REG_DMA3SAD (*(volatile u32*)0x040000D4)
#define REG_DMA3DAD (*(volatile u32*)0x040000D8)
#define REG_DMA3CNT (*(volatile u32*)0x040000DC)

int g_use_rom_vfat = 0;
u32 g_sd_sectors_read_total = 0;

static __attribute__((aligned(4))) u32 g_sd_cache_buf[4 * 128]; /* 2048 bytes (4 sectors) */
static u32 g_sd_cache_base_sector = 0xFFFFFFFF;
static int g_sd_cache_valid = 0;

void IWRAM_CODE sd_delay(u32 count) {
    volatile u32 i;
    for (i = 0; i < count; i++) {
        __asm__ volatile("nop");
    }
}

void IWRAM_CODE SetRampage(u16 page) {
    *(vu16 *)0x9fe0000 = 0xd200;
    *(vu16 *)0x8000000 = 0x1500;
    *(vu16 *)0x8020000 = 0xd200;
    *(vu16 *)0x8040000 = 0x1500;
    *(vu16 *)0x9c00000 = page;
    *(vu16 *)0x9fc0000 = 0x1500;
}

void IWRAM_CODE SetPSRampage(u16 page) {
    *(vu16 *)0x9fe0000 = 0xd200;
    *(vu16 *)0x8000000 = 0x1500;
    *(vu16 *)0x8020000 = 0xd200;
    *(vu16 *)0x8040000 = 0x1500;
    *(vu16 *)0x9860000 = page;
    *(vu16 *)0x9fc0000 = 0x1500;
}

void IWRAM_CODE SetRompage(u16 page) {
    *(vu16 *)0x9fe0000 = 0xd200;
    *(vu16 *)0x8000000 = 0x1500;
    *(vu16 *)0x8020000 = 0xd200;
    *(vu16 *)0x8040000 = 0x1500;
    *(vu16 *)0x9880000 = page;
    *(vu16 *)0x9fc0000 = 0x1500;
}

void IWRAM_CODE Set_RTC_status(u16 status) {
    *(vu16 *)0x9fe0000 = 0xd200;
    *(vu16 *)0x8000000 = 0x1500;
    *(vu16 *)0x8020000 = 0xd200;
    *(vu16 *)0x8040000 = 0x1500;
    *(vu16 *)0x96A0000 = status;
    *(vu16 *)0x9fc0000 = 0x1500;
}

void IWRAM_CODE SetSDControl(u16 control) {
    *(vu16 *)0x9fe0000 = 0xd200;
    *(vu16 *)0x8000000 = 0x1500;
    *(vu16 *)0x8020000 = 0xd200;
    *(vu16 *)0x8040000 = 0x1500;
    *(vu16 *)0x9400000 = control;
    *(vu16 *)0x9fc0000 = 0x1500;
}

void IWRAM_CODE SD_Enable(void) {
    SetSDControl(1);
}

void IWRAM_CODE SD_Read_state(void) {
    SetSDControl(3);
}

void IWRAM_CODE SD_Disable(void) {
    SetSDControl(0);
}

u16 IWRAM_CODE SD_Response(void) {
    return *(vu16 *)0x9E00000;
}

u32 IWRAM_CODE Wait_SD_Response(void) {
    vu16 res;
    u32 count = 0;
    while (1) {
        res = SD_Response();
        if (res != 0xEEE1) {
            return 0;
        }
        count++;
        if (count > 0x100000) {
            return 1;
        }
    }
}

/* Interrupt-friendly & DMA1-FIFO-safe copy from 0x09E00000 to aligned u32 buffer */
static void IWRAM_CODE copy_from_sd_sram_aligned(u32 *dst32, u32 byte_len) {
    const vu32 *src32 = (const vu32 *)0x09E00000;
    u32 words = byte_len >> 2;
    for (u32 w = 0; w < words; w++) {
        dst32[w] = src32[w];
    }
}

u32 IWRAM_CODE Read_SD_sectors_hw(u32 address, u16 count, u8 *SDbuffer) {
    if (g_use_rom_vfat) {
        const u8 *src = (const u8 *)(0x08040000 + (address << 9));
        u32 total_bytes = (u32)count << 9;
        if (((u32)SDbuffer & 3) == 0) {
            const u32 *s32 = (const u32 *)src;
            u32 *d32 = (u32 *)SDbuffer;
            u32 words = total_bytes >> 2;
            for (u32 w = 0; w < words; w++) d32[w] = s32[w];
        } else {
            for (u32 b = 0; b < total_bytes; b++) SDbuffer[b] = src[b];
        }
        g_sd_sectors_read_total += count;
        return 0;
    }

    SD_Enable();
    u16 i;
    u16 blocks;
    u32 res;
    u32 times = 2;
    for (i = 0; i < count; i += 4) {
        blocks = (count - i > 4) ? 4 : (count - i);
read_again:
        *(vu16 *)0x9fe0000 = 0xd200;
        *(vu16 *)0x8000000 = 0x1500;
        *(vu16 *)0x8020000 = 0xd200;
        *(vu16 *)0x8040000 = 0x1500;
        *(vu16 *)0x9600000 = ((address + i) & 0x0000FFFF);
        *(vu16 *)0x9620000 = ((address + i) & 0xFFFF0000) >> 16;
        *(vu16 *)0x9640000 = blocks;
        *(vu16 *)0x9fc0000 = 0x1500;
        SD_Read_state();
        res = Wait_SD_Response();
        SD_Enable();
        if (res == 1) {
            times--;
            if (times) {
                sd_delay(5000);
                goto read_again;
            }
            SD_Disable();
            return 1;
        }
        u8 *dst = SDbuffer + ((u32)i << 9);
        u32 bytes = (u32)blocks << 9;
        if (((u32)dst & 3) == 0) {
            copy_from_sd_sram_aligned((u32 *)dst, bytes);
        } else {
            copy_from_sd_sram_aligned(g_sd_cache_buf, bytes);
            const u8 *bsrc = (const u8 *)g_sd_cache_buf;
            for (u32 b = 0; b < bytes; b++) dst[b] = bsrc[b];
            g_sd_cache_valid = 0;
        }
    }
    SD_Disable();
    g_sd_sectors_read_total += count;
    return 0;
}

u32 Read_SD_sectors(u32 address, u16 count, u8 *SDbuffer) {
    if (count == 0) return 0;
    /* For single-sector or 2-sector reads, check / populate our 4-sector (2KB) read-ahead cache */
    if (count <= 2) {
        u32 aligned_base = address & ~3u;
        if (!g_sd_cache_valid || g_sd_cache_base_sector != aligned_base) {
            if (Read_SD_sectors_hw(aligned_base, 4, (u8 *)g_sd_cache_buf) != 0) {
                g_sd_cache_valid = 0;
                return 1;
            }
            g_sd_cache_base_sector = aligned_base;
            g_sd_cache_valid = 1;
        }
        u32 sub_idx = address - aligned_base;
        if (sub_idx + count <= 4) {
            const u8 *src = ((const u8 *)g_sd_cache_buf) + (sub_idx << 9);
            u32 bytes = (u32)count << 9;
            if (((u32)SDbuffer & 3) == 0) {
                const u32 *s32 = (const u32 *)src;
                u32 *d32 = (u32 *)SDbuffer;
                u32 words = bytes >> 2;
                for (u32 w = 0; w < words; w++) d32[w] = s32[w];
            } else {
                for (u32 b = 0; b < bytes; b++) SDbuffer[b] = src[b];
            }
            return 0;
        }
    }
    return Read_SD_sectors_hw(address, count, SDbuffer);
}

DSTATUS disk_status(BYTE pdrv) {
    (void)pdrv;
    return RES_OK;
}

DSTATUS disk_initialize(BYTE pdrv) {
    (void)pdrv;
    return RES_OK;
}

DRESULT disk_read(BYTE pdrv, BYTE *buff, LBA_t sector, UINT count) {
    (void)pdrv;
    if (Read_SD_sectors(sector, (u16)count, buff) != 0) {
        return RES_ERROR;
    }
    return RES_OK;
}

DRESULT disk_ioctl(BYTE pdrv, BYTE cmd, void *buff) {
    (void)pdrv;
    (void)cmd;
    (void)buff;
    return RES_OK;
}

DWORD get_fattime(void) {
    return 0;
}

void IWRAM_CODE SetbufferControl(u16 control) {
    *(vu16 *)0x9fe0000 = 0xd200;
    *(vu16 *)0x8000000 = 0x1500;
    *(vu16 *)0x8020000 = 0xd200;
    *(vu16 *)0x8040000 = 0x1500;
    *(vu16 *)0x9420000 = control;
    *(vu16 *)0x9fc0000 = 0x1500;
}

int IWRAM_CODE Send_FATbuffer(const u32 *buffer, u32 mode) {
    if (g_use_rom_vfat) return -1;
    SetbufferControl(1);
    /* Match Ezcard_OP.c dmaCopy(buffer, (void*)0x9E00000, 0x400) via 16-bit DMA3 */
    REG_DMA3SAD = (u32)buffer;
    REG_DMA3DAD = 0x09E00000u;
    REG_DMA3CNT = 0x80000200u; /* Enable DMA3, 16-bit, 0x200 halfwords = 0x400 bytes */
    __asm__ volatile("nop; nop; nop; nop");
    if (mode == 2) {
        SetbufferControl(0);
        return 0;
    }
    SetbufferControl(3);
    if (mode == 1) {
        SetbufferControl(0);
        return 0;
    }
    u32 timeout = 0;
    while (SD_Response() == 0x0000) {
        if (++timeout > 0x400000u) {
            SetbufferControl(0);
            return -1;
        }
    }
    timeout = 0;
    while (SD_Response() == 0x0001) {
        if (++timeout > 0x10000000u) {
            SetbufferControl(0);
            return -1;
        }
    }
    SetbufferControl(0);
    return 0;
}
