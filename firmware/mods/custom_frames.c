/* Built-in GP+ stock frames (STRIP, DESKTOP, STICKERS, 1987) and unlimited custom SD .FRM overlays. */
#include "mods.h"

#if FEAT_CUSTOM_FRAMES

#define res_open  ((int (*)(const char *name))FW_RES_OPEN)
#define res_size  ((int (*)(int id))FW_RES_SIZE)
#define res_read  ((int (*)(int id, void *dst, int len))FW_RES_READ)
#define fw_decode ((int (*)(const void *src, void *dst))FW_IMG_DECODE)

#define SRC_W      800
#define SRC_H      600
#define BAND_H     200
#define BAND_BYTES (SRC_W * BAND_H * 3 / 2)
#define KEY_Y      140
#define PV_W       112
#define PV_BYTES   (PV_W * PREVIEW_H * 2)
#define PV_KEY     0x8C71
#define FRM_HDR    40

static const char stock_names[4][9] = { "STRIP", "DESKTOP", "STICKERS", "1987" };

static u16 *pv_buf;
static int pv_cached_id = -1;
static int pv_ok;

void custom_frames_apply(void)
{
    log_printf("custom_frames: 4 stock GP+ frames, %d SD .FRM frames\r\n", (u32)sd_frame_count());
}

const char *stock_frame_name(int f) { return stock_names[clampi(f, 0, 3)]; }

static int load_gpzp(const char *name, void *dst)
{
    int id = res_open(name), size, n = -1;
    u8 *src;
    if ((id & 0xFFFF) == 0xFFFF) return -1;
    id = (short)id;
    size = res_size(id);
    if (size < 8) return -1;
    src = (u8 *)fw_malloc((u32)size);
    if (!src) return -1;
    if (res_read(id, src, size) == 0) n = fw_decode(src + 4, dst);
    fw_free(src);
    return n;
}

int stock_frame_capture(u8 *buf, int w, int h, int f)
{
    u8 *band;
    int b, y, x, step = (SRC_W << 16) / w;
    char name[20];
    if (!buf || f < 0 || f >= 4) return 0;
    band = (u8 *)fw_malloc(BAND_BYTES);
    if (!band) return 0;
    for (b = 0; b < 3; b++) {
        int y0 = (b * h / 3) & ~1;
        int y1 = (b == 2) ? h : (((b + 1) * h / 3) & ~1);
        fw_sprintf(name, "F_%d_%03d.GPZP", (u32)f, (u32)b);
        if (load_gpzp(name, band) != BAND_BYTES) break;
        for (y = y0; y < y1; y++) {
            int sy = y * SRC_H / h - b * BAND_H, fx;
            const u8 *srow, *sl, *sc;
            u8 *trip = buf + 3 * w * (y >> 1);
            u8 *dl = trip + ((y & 1) ? 2 * w : 0);
            u8 *dc = trip + w;
            if (sy < 0) sy = 0;
            if (sy >= BAND_H) sy = BAND_H - 1;
            srow = band + 3 * SRC_W * (sy >> 1);
            sl = srow + ((sy & 1) ? 2 * SRC_W : 0);
            sc = srow + SRC_W;
            for (x = 0, fx = 0; x < w; x++, fx += step) {
                int sx = fx >> 16;
                u8 l = sl[sx];
                if (l == KEY_Y) continue;
                dl[x] = l;
                if (!(y & 1) && !(x & 1)) {
                    dc[x] = sc[sx & ~1];
                    dc[x + 1] = sc[(sx & ~1) + 1];
                }
            }
        }
    }
    fw_free(band);
    return b == 3;
}

void stock_frame_preview(u16 *frame, int f)
{
    int x, y;
    if (!frame || f < 0 || f >= 4) return;
    if (pv_cached_id != f) {
        char name[16];
        pv_cached_id = f;
        pv_ok = 0;
        if (!pv_buf) pv_buf = (u16 *)fw_malloc(PV_BYTES);
        if (!pv_buf) return;
        fw_sprintf(name, "PV0%02d.GPZP", (u32)f);
        pv_ok = (load_gpzp(name, pv_buf) == PV_BYTES);
    }
    if (!pv_ok) return;
    for (y = 0; y < PREVIEW_H; y++) {
        const u16 *s = pv_buf + y * PV_W;
        u16 *d = frame + y * PREVIEW_W + PREVIEW_X0;
        for (x = 0; x < PV_W; x++)
            if (s[x] != PV_KEY) d[x] = s[x];
    }
}

int sd_frame_count(void)
{
    return g_dat.valid ? g_dat.custom_frame_count : 0;
}

int sd_frame_capture(u8 *buf, int w, int h, int idx)
{
    char path[32];
    u8 hdr[FRM_HDR];
    int fd, y, x, step = (SRC_W << 16) / w;
    u8 *band;
    if (!buf || !g_dat.valid || idx < 0 || idx >= g_dat.custom_frame_count) return 0;

    fw_sprintf(path, "C:\\FRAMES\\%s", (u32)g_dat.custom_frames[idx].filename);
    fd = fw_open(path, O_RDONLY);
    if (fd < 0) return 0;
    if (fw_read(fd, hdr, FRM_HDR) != FRM_HDR ||
        hdr[0] != 'C' || hdr[1] != 'F' || hdr[2] != 'R' || hdr[3] != 'M') {
        fw_close(fd);
        return 0;
    }
    /* Skip 112x80 RGB565 PV thumbnail */
    band = (u8 *)fw_malloc(PV_BYTES);
    if (!band) { fw_close(fd); return 0; }
    fw_read(fd, band, PV_BYTES);
    fw_free(band);

    /* Read 800x600 GP420 in 3 streaming bands */
    band = (u8 *)fw_malloc(BAND_BYTES);
    if (!band) { fw_close(fd); return 0; }
    for (int b = 0; b < 3; b++) {
        int y0 = (b * h / 3) & ~1;
        int y1 = (b == 2) ? h : (((b + 1) * h / 3) & ~1);
        if (fw_read(fd, band, BAND_BYTES) != BAND_BYTES) break;
        for (y = y0; y < y1; y++) {
            int sy = y * SRC_H / h - b * BAND_H, fx;
            const u8 *srow, *sl, *sc;
            u8 *trip = buf + 3 * w * (y >> 1);
            u8 *dl = trip + ((y & 1) ? 2 * w : 0);
            u8 *dc = trip + w;
            if (sy < 0) sy = 0;
            if (sy >= BAND_H) sy = BAND_H - 1;
            srow = band + 3 * SRC_W * (sy >> 1);
            sl = srow + ((sy & 1) ? 2 * SRC_W : 0);
            sc = srow + SRC_W;
            for (x = 0, fx = 0; x < w; x++, fx += step) {
                int sx = fx >> 16;
                u8 l = sl[sx];
                if (l == KEY_Y) continue;
                dl[x] = l;
                if (!(y & 1) && !(x & 1)) {
                    dc[x] = sc[sx & ~1];
                    dc[x + 1] = sc[(sx & ~1) + 1];
                }
            }
        }
    }
    fw_free(band);
    fw_close(fd);
    return 1;
}

void sd_frame_preview(u16 *frame, int idx)
{
    int x, y;
    int cache_key = 100 + idx;
    if (!frame || !g_dat.valid || idx < 0 || idx >= g_dat.custom_frame_count) return;
    if (pv_cached_id != cache_key) {
        char path[32];
        u8 hdr[FRM_HDR];
        int fd;
        pv_cached_id = cache_key;
        pv_ok = 0;
        if (!pv_buf) pv_buf = (u16 *)fw_malloc(PV_BYTES);
        if (!pv_buf) return;
        fw_sprintf(path, "C:\\FRAMES\\%s", (u32)g_dat.custom_frames[idx].filename);
        fd = fw_open(path, O_RDONLY);
        if (fd >= 0) {
            if (fw_read(fd, hdr, FRM_HDR) == FRM_HDR && fw_read(fd, pv_buf, PV_BYTES) == PV_BYTES) {
                pv_ok = 1;
            }
            fw_close(fd);
        }
    }
    if (!pv_ok) return;
    for (y = 0; y < PREVIEW_H; y++) {
        const u16 *s = pv_buf + y * PV_W;
        u16 *d = frame + y * PREVIEW_W + PREVIEW_X0;
        for (x = 0; x < PV_W; x++)
            if (s[x] != PV_KEY) d[x] = s[x];
    }
}

#else
void custom_frames_apply(void) {}
int stock_frame_capture(u8 *buf, int w, int h, int f) { (void)buf; (void)w; (void)h; (void)f; return 0; }
void stock_frame_preview(u16 *frame, int f) { (void)frame; (void)f; }
const char *stock_frame_name(int f) { (void)f; return "NONE"; }
int sd_frame_count(void) { return 0; }
int sd_frame_capture(u8 *buf, int w, int h, int idx) { (void)buf; (void)w; (void)h; (void)idx; return 0; }
void sd_frame_preview(u16 *frame, int idx) { (void)frame; (void)idx; }
#endif
