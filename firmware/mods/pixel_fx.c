/* Clean-room MIT Ordered Bayer + Heap RGB555 Redmean LUT Pixelizer, Color Lottery & Film Grain.
 *
 * Zero code copied from any MITNC-1.0 repository. Pure integer fixed-point ARMv4.
 * Dynamically allocates the 32 KiB RGB555 LUT on the heap only when a color palette mode
 * is active, keeping HACK.BIN .bss minimal.
 */
#include "mods.h"

#if FEAT_PIXEL_FX

static const u8 bayer4[16] = {
     0,  8,  2, 10,
    12,  4, 14,  6,
     3, 11,  1,  9,
    15,  7, 13,  5,
};

static const u8 bayer8[64] = {
     0, 32,  8, 40,  2, 34, 10, 42,
    48, 16, 56, 24, 50, 18, 58, 26,
    12, 44,  4, 36, 14, 46,  6, 38,
    60, 28, 52, 20, 62, 30, 54, 22,
     3, 35, 11, 43,  1, 33,  9, 41,
    51, 19, 59, 27, 49, 17, 57, 25,
    15, 47,  7, 39, 13, 45,  5, 37,
    63, 31, 55, 23, 61, 29, 53, 21,
};

/* Clean-room built-in palettes (used if STUDIO.DAT has no palettes section) */
static const StudioPalette builtin_palettes[4] = {
    { "H1 TEAL-ORG", 8, 2, 8, 0,
      { {20,16,33},{12,92,102},{61,156,163},{158,196,199},{253,251,232},{244,208,198},{216,138,58},{193,61,50} },
      { 64, 128, 192, 255 } },
    { "H2 MOSS-PLM", 8, 2, 8, 0,
      { {54,26,42},{48,58,76},{75,100,96},{138,164,136},{214,212,160},{202,154,72},{178,90,43},{130,32,48} },
      { 64, 128, 192, 255 } },
    { "H3 PHOSPHOR", 2, 2, 8, 1,
      { {13,27,6},{232,250,196} },
      { 128, 255, 255, 255 } },
    { "GB 4-GREEN",  4, 4, 4, 0,
      { {15,56,15},{48,98,48},{139,172,15},{155,188,15} },
      { 64, 128, 192, 255 } },
};

static int cur_pixel_mode; /* 0 = OFF, 1..N = palette index + 1 */
static int cur_grain;
static int cur_lottery;
static u32 fx_seed;

/* Heap-allocated 32 KiB RGB555 -> palette index LUT */
static u8 *lut5;
static int lut_for_idx = -1;
static u8 pal_y[8], pal_u[8], pal_v[8];
static u16 pal_565[8];

static u32 fx_rnd(void)
{
    fx_seed = fx_seed * 1103515245u + 12345u;
    return fx_seed;
}

static const StudioPalette *get_pal(int idx)
{
    if (g_dat.valid && g_dat.palette_count > 0) {
        if (idx < 0 || idx >= g_dat.palette_count) idx = 0;
        return &g_dat.palettes[idx];
    }
    if (idx < 0 || idx >= 4) idx = 0;
    return &builtin_palettes[idx];
}

int pixel_count(void)
{
    return (g_dat.valid && g_dat.palette_count > 0) ? g_dat.palette_count : 4;
}

static void rgb_to_yuv(u8 r, u8 g, u8 b, u8 *oy, u8 *ou, u8 *ov)
{
    *oy = (u8)clampi((77 * r + 150 * g + 29 * b) >> 8, 0, 255);
    *ou = (u8)clampi(((-43 * r - 85 * g + 128 * b) >> 8) + 128, 0, 255);
    *ov = (u8)clampi(((128 * r - 107 * g - 21 * b) >> 8) + 128, 0, 255);
}

static void ensure_lut(int idx)
{
    const StudioPalette *p = get_pal(idx);
    int i, c, n = clampi(p->color_count, 2, 8);
    if (lut_for_idx == idx && (p->mono_mode || lut5)) return;
    for (c = 0; c < n; c++) {
        u8 r = p->rgb[c][0], g = p->rgb[c][1], b = p->rgb[c][2];
        rgb_to_yuv(r, g, b, &pal_y[c], &pal_u[c], &pal_v[c]);
        pal_565[c] = (u16)(((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3));
    }
    if (!p->mono_mode) {
        if (!lut5) lut5 = (u8 *)fw_malloc(32768u);
        if (lut5) {
            for (i = 0; i < 32768; i++) {
                int r = ((i >> 10) & 31) << 3;
                int g = ((i >> 5) & 31) << 3;
                int b = (i & 31) << 3;
                int best = 0;
                int best_d = 0x7FFFFFFF;
                for (c = 0; c < n; c++) {
                    int dr = r - (int)p->rgb[c][0];
                    int dg = g - (int)p->rgb[c][1];
                    int db = b - (int)p->rgb[c][2];
                    int rm = (r + (int)p->rgb[c][0]) >> 1;
                    int d = (((512 + rm) * dr * dr) >> 8) + 4 * dg * dg + (((767 - rm) * db * db) >> 8);
                    if (d < best_d) { best_d = d; best = c; }
                }
                lut5[i] = (u8)best;
            }
        }
    }
    lut_for_idx = idx;
}

static int nearest_fallback(const StudioPalette *p, int r, int g, int b)
{
    int c, n = clampi(p->color_count, 2, 8), best = 0, best_d = 0x7FFFFFFF;
    for (c = 0; c < n; c++) {
        int dr = r - (int)p->rgb[c][0];
        int dg = g - (int)p->rgb[c][1];
        int db = b - (int)p->rgb[c][2];
        int d = 3 * dr * dr + 4 * dg * dg + 2 * db * db;
        if (d < best_d) { best_d = d; best = c; }
    }
    return best;
}

void pixel_apply(void)
{
    cur_pixel_mode = clampi(cfg_int("pixel", 0), 0, pixel_count());
    cur_grain = clampi(cfg_int("grain", 0), 0, 64);
    cur_lottery = clampi(cfg_int("lottery", 0), 0, 3);
    fx_seed = fw_ticks() ^ 0x51A7BEEFu;
    if (cur_pixel_mode > 0) ensure_lut(cur_pixel_mode - 1);
    log_printf("pixel_fx: mode=%d (%s) grain=%d lottery=%d\r\n",
               (u32)cur_pixel_mode, (u32)pixel_name(), (u32)cur_grain, (u32)cur_lottery);
}

__attribute__((used)) int pixel_mode(void) { return cur_pixel_mode; }
__attribute__((used)) void pixel_set_mode(int m)
{
    cur_pixel_mode = clampi(m, 0, pixel_count());
    if (cur_pixel_mode > 0) ensure_lut(cur_pixel_mode - 1);
}
const char *pixel_name(void) { return cur_pixel_mode == 0 ? "OFF" : get_pal(cur_pixel_mode - 1)->name; }

int grain_get(void) { return cur_grain; }
void grain_set(int v) { cur_grain = clampi(v, 0, 64); }
int lottery_get(void) { return cur_lottery; }
void lottery_set(int v) { cur_lottery = clampi(v, 0, 3); }

void pixel_capture(u8 *buf, int w, int h)
{
    const StudioPalette *p;
    const u8 *bmat;
    int bdim, bmax, scale, bx, by;
    if (!buf || cur_pixel_mode <= 0) return;

    ensure_lut(cur_pixel_mode - 1);
    p = get_pal(cur_pixel_mode - 1);
    bdim = (p->bayer_size >= 8) ? 8 : 4;
    bmat = (bdim == 8) ? bayer8 : bayer4;
    bmax = bdim * bdim;
    scale = clampi((int)p->block_scale, 1, 4);
    if (scale & 1) scale = (scale >= 2) ? 2 : 2; /* keep 2x2 chroma alignment */

    for (by = 0; by < h; by += scale) {
        for (bx = 0; bx < w; bx += scale) {
            int sy = 0, su = 0, sv = 0, cnt = 0, dy, dx;
            int m, idx, r, g, b, dith;
            for (dy = 0; dy < scale && by + dy < h; dy++) {
                u8 *trip = buf + 3 * w * ((by + dy) >> 1);
                u8 *luma = trip + (((by + dy) & 1) ? 2 * w : 0);
                u8 *chr = trip + w;
                for (dx = 0; dx < scale && bx + dx < w; dx++) {
                    sy += luma[bx + dx];
                    if (!(dy & 1) && !(dx & 1)) {
                        su += chr[bx + dx] - 128;
                        sv += chr[bx + dx + 1] - 128;
                    }
                    cnt++;
                }
            }
            if (!cnt) continue;
            sy /= cnt;
            if (cnt >= 4) { su /= (cnt >> 2); sv /= (cnt >> 2); }
            m = (int)bmat[((by / scale) % bdim) * bdim + ((bx / scale) % bdim)];
            if (p->mono_mode) {
                int thr = (m * 256) / bmax;
                idx = (sy >= thr) ? 1 : 0;
            } else {
                dith = ((m * 2 - bmax) * 48) / bmax;
                r = clampi(sy + ((359 * sv) >> 8) + dith, 0, 255);
                g = clampi(sy - ((88 * su + 183 * sv) >> 8) + dith, 0, 255);
                b = clampi(sy + ((454 * su) >> 8) + dith, 0, 255);
                if (lut5) idx = lut5[((r >> 3) << 10) | ((g >> 3) << 5) | (b >> 3)];
                else idx = nearest_fallback(p, r, g, b);
            }
            for (dy = 0; dy < scale && by + dy < h; dy++) {
                u8 *trip = buf + 3 * w * ((by + dy) >> 1);
                u8 *luma = trip + (((by + dy) & 1) ? 2 * w : 0);
                u8 *chr = trip + w;
                for (dx = 0; dx < scale && bx + dx < w; dx++) {
                    luma[bx + dx] = pal_y[idx];
                    if (!(dy & 1) && !(dx & 1)) {
                        chr[bx + dx] = pal_u[idx];
                        chr[bx + dx + 1] = pal_v[idx];
                    }
                }
            }
        }
    }
}

void pixel_preview(u16 *frame)
{
    const StudioPalette *p;
    const u8 *bmat;
    int bdim, bmax, scale, y, x;
    if (!frame || cur_pixel_mode <= 0) return;

    ensure_lut(cur_pixel_mode - 1);
    p = get_pal(cur_pixel_mode - 1);
    bdim = (p->bayer_size >= 8) ? 8 : 4;
    bmat = (bdim == 8) ? bayer8 : bayer4;
    bmax = bdim * bdim;
    scale = (p->block_scale >= 4) ? 2 : 1;

    for (y = 0; y < PREVIEW_H; y += scale) {
        for (x = PREVIEW_X0; x < PREVIEW_X1; x += scale) {
            u16 px = frame[y * PREVIEW_W + x];
            int r = (px >> 8) & 0xF8;
            int g = (px >> 3) & 0xFC;
            int b = (px << 3) & 0xF8;
            int m = (int)bmat[((y / scale) % bdim) * bdim + (((x - PREVIEW_X0) / scale) % bdim)];
            int idx, dy, dx;
            if (p->mono_mode) {
                int yy = (77 * r + 150 * g + 29 * b) >> 8;
                idx = (yy >= ((m * 256) / bmax)) ? 1 : 0;
            } else {
                int dith = ((m * 2 - bmax) * 48) / bmax;
                r = clampi(r + dith, 0, 255);
                g = clampi(g + dith, 0, 255);
                b = clampi(b + dith, 0, 255);
                if (lut5) idx = lut5[((r >> 3) << 10) | ((g >> 3) << 5) | (b >> 3)];
                else idx = nearest_fallback(p, r, g, b);
            }
            for (dy = 0; dy < scale && y + dy < PREVIEW_H; dy++)
                for (dx = 0; dx < scale && x + dx < PREVIEW_X1; dx++)
                    frame[(y + dy) * PREVIEW_W + (x + dx)] = pal_565[idx];
        }
    }
}

void grain_and_lottery_capture(u8 *buf, int w, int h, char *note_out)
{
    int pair, x;
    if (!buf) return;

    if (cur_lottery > 0) {
        u32 id = fx_rnd() ^ fw_ticks();
        int u_shift = ((int)(id & 63u) - 32) * cur_lottery / 2;
        int v_shift = ((int)((id >> 6) & 63u) - 32) * cur_lottery / 2;
        for (pair = 0; pair < h / 2; pair++) {
            u8 *chr = buf + pair * 3 * w + w;
            for (x = 0; x < w; x += 2) {
                chr[x] = (u8)clampi((int)chr[x] + u_shift, 0, 255);
                chr[x + 1] = (u8)clampi((int)chr[x + 1] + v_shift, 0, 255);
            }
        }
        if (note_out) fw_sprintf(note_out, "L%d-%04X", (u32)cur_lottery, id & 0xFFFFu);
    }

    if (cur_grain > 0) {
        for (pair = 0; pair < h / 2; pair++) {
            u8 *ye = buf + pair * 3 * w;
            u8 *yo = ye + 2 * w;
            for (x = 0; x < w; x += 2) {
                u32 s = fx_rnd();
                ye[x]     = (u8)clampi((int)ye[x]     + (((int)(s & 0xFFu) - 128) * cur_grain >> 7), 0, 255);
                ye[x + 1] = (u8)clampi((int)ye[x + 1] + (((int)((s >> 8) & 0xFFu) - 128) * cur_grain >> 7), 0, 255);
                yo[x]     = (u8)clampi((int)yo[x]     + (((int)((s >> 16) & 0xFFu) - 128) * cur_grain >> 7), 0, 255);
                yo[x + 1] = (u8)clampi((int)yo[x + 1] + ((((int)((s >> 24) & 0xFFu)) - 128) * cur_grain >> 7), 0, 255);
            }
        }
    }
}

void lottery_preview(u16 *frame)
{
    (void)frame;
}

#else
void pixel_apply(void) {}
int pixel_mode(void) { return 0; }
int pixel_count(void) { return 0; }
void pixel_set_mode(int m) { (void)m; }
const char *pixel_name(void) { return "OFF"; }
void pixel_capture(u8 *buf, int w, int h) { (void)buf; (void)w; (void)h; }
void pixel_preview(u16 *frame) { (void)frame; }
int grain_get(void) { return 0; }
void grain_set(int v) { (void)v; }
int lottery_get(void) { return 0; }
void lottery_set(int v) { (void)v; }
void grain_and_lottery_capture(u8 *buf, int w, int h, char *note_out) { (void)buf; (void)w; (void)h; (void)note_out; }
void lottery_preview(u16 *frame) { (void)frame; }
#endif
