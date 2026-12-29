/* Charmera Firmware Studio — Firmware SDK & ABI wrappers. */
#ifndef FW_H
#define FW_H

#include "fw_addrs.h"

typedef unsigned int u32;
typedef unsigned short u16;
typedef unsigned char u8;
typedef signed char s8;
typedef short s16;

#define O_RDONLY          0
#define O_CREATE_TRUNC_RW 0x602

#define fw_open    ((int (*)(const char *path, int flags))FW_OPEN)
#define fw_read    ((int (*)(int fd, void *buf, int len))FW_READ)
#define fw_write   ((int (*)(int fd, const void *buf, int len))FW_WRITE)
#define fw_close   ((int (*)(int fd))FW_CLOSE)
#define fw_sprintf ((int (*)(char *buf, const char *fmt, ...))FW_SPRINTF)
#define fw_delay   ((void (*)(int ticks))FW_DELAY)
#define fw_ticks   ((u32 (*)(void))FW_TICKS)
#define fw_malloc  ((void *(*)(u32 size))FW_MALLOC)
#define fw_free    ((void (*)(void *ptr))FW_FREE)

#define RAM32(addr) (*(volatile u32 *)(addr))
#define RAM8(addr)  (*(volatile u8 *)(addr))

/* Chroma gains in film looks are normalized to base 32 (v006/v008). v012 scales by 48/32. */
#define FW_GAIN(g) ((g) * FW_GAIN_NORMAL / 32)

/* True iff the running firmware matches the exact hardware profile this payload targets. */
#define FW_IS_TARGET() (RAM32(FW_ID_ADDR) == FW_ID_WORD)

#define ARM_NOP 0xE1A00000u

static inline u32 arm_mov_imm(int rd, int v)
{
    return v >= 0 ? (0xE3A00000u | ((u32)rd << 12) | (u32)v)
                  : (0xE3E00000u | ((u32)rd << 12) | (u32)(-v - 1));
}

static inline int is_mov_imm(u32 w, int rd)
{
    return (w & 0xFFBFFF00u) == (0xE3A00000u | ((u32)rd << 12));
}

static inline int clampi(int v, int lo, int hi)
{
    return v < lo ? lo : (v > hi ? hi : v);
}

/* Logging -> C:\HACKLOG.TXT */
void log_printf(const char *fmt, ...);
void log_flush(void);

/* INI configuration -> C:\STUDIO.INI (falls back to C:\HACK.INI) */
void cfg_load(void);
int cfg_int(const char *name, int def);
int cfg_word(const char *name, const char *words, int stride, int n, int def);
int cfg_ints(const char *name, int *out, int n);
int cfg_set(const char *name, const char *value);

/* Verified opcode patcher: refuses to write if the existing word does not match expect. */
int patch32(u32 addr, u32 expect, u32 value);
int patch_count(void);

/* Binary STUDIO.DAT loader */
int studio_dat_load(void);
const u8 *studio_dat_ptr(void);
int studio_dat_len(void);

/* String helpers (freestanding) */
void *memset(void *s, int c, unsigned n);
void *memcpy(void *d, const void *s, unsigned n);

#endif
