/* Procedural Kodak Film Rebates, Pixel-Art Frames & Entropy-Seeded Random Number Stamper.
 *
 * Clean-room MIT implementation for Generalplus GPCV2247F GP420 capture buffers and
 * 160x80 RGB565 live viewfinder previews.
 *
 * GP420 layout per 2-row block (stride = 3 * w):
 *   [even row luma: w bytes][shared U/V chroma: w bytes (U,V per 2x2)][odd row luma: w bytes]
 */
#include "mods.h"

#define RGB565(r, g, b) ((u16)((((r) & 0xF8) << 8) | (((g) & 0xFC) << 3) | ((b) >> 3)))

typedef struct { u8 y, u, v; } YuvColor;

/* Built-in fallback Kodak/Pixel frame presets (used if STUDIO.DAT has 0 kodak_frames) */
static const StudioKodakFrame builtin_kframes[6] = {
    { "KODAK NEG",  "GOLD 200",       STYLE_NEG_AMBER,      STAMP_RANDOM_ROLL36, KF_FLAG_DX_BARCODE | KF_FLAG_BATCH_CODE | KF_FLAG_HALF_FRAME_A | KF_FLAG_RETRO_DATE, 0, 0, 36, "",   "A" },
    { "LAB SCAN",   "PORTRA 400",     STYLE_NEG_DARK,       STAMP_RANDOM_ROLL36, KF_FLAG_DX_BARCODE | KF_FLAG_BATCH_CODE | KF_FLAG_HALF_FRAME_A,                      0, 1, 36, "",   "A" },
    { "SLIDE 100",  "EKTACHROME 100", STYLE_SLIDE,          STAMP_RANDOM_ROLL36, KF_FLAG_DX_BARCODE | KF_FLAG_RETRO_DATE,                                             0, 1, 36, "",   ""  },
    { "TRI-X BW",   "TRI-X 400",      STYLE_BW,             STAMP_RANDOM_RANGE,  KF_FLAG_DX_BARCODE | KF_FLAG_BATCH_CODE | KF_FLAG_HALF_FRAME_A,                      0, 0, 99, "TX", ""  },
    { "PIXEL FILM", "CHARMERA 87",    STYLE_PIXEL_KODAK,    STAMP_RANDOM_ROLL36, KF_FLAG_DX_BARCODE | KF_FLAG_BATCH_CODE | KF_FLAG_HALF_FRAME_A | KF_FLAG_RETRO_DATE, 0, 0, 36, "",   "A" },
    { "PIXEL LCD",  "KODAK 8-BIT",    STYLE_PIXEL_HANDHELD, STAMP_RANDOM_RANGE,  KF_FLAG_BATCH_CODE | KF_FLAG_RETRO_DATE,                                             0, 1, 99, "#",  ""  },
};

/* Base / ink / sprocket hole colors per style */
static const YuvColor style_base[6] = {
    {  89,  95, 164 }, /* NEG_AMBER: warm orange-brown mask */
    {  14, 128, 128 }, /* NEG_DARK: matte lab-scan black */
    {  12, 128, 128 }, /* SLIDE: deep black */
    { 132, 128, 128 }, /* BW: silver-gray negative base */
    {  18, 132, 129 }, /* PIXEL_KODAK: dark retro charcoal */
    {  30, 124, 120 }, /* PIXEL_HANDHELD: dark sage-charcoal bezel */
};
static const YuvColor style_ink[6] = {
    { 196,  48, 162 }, /* amber gold */
    { 188,  46, 168 }, /* glowing amber */
    { 192,  52, 164 }, /* warm amber */
    {  22, 128, 128 }, /* black negative ink */
    { 202,  46, 158 }, /* pixel gold */
    { 192,  66, 108 }, /* retro green phosphor */
};
static const YuvColor style_hole[6] = {
    {   8, 128, 128 }, /* dark hole */
    {  28, 128, 128 }, /* slightly lifted dark hole */
    { 225, 128, 128 }, /* light-through white sprocket */
    {   8, 128, 128 }, /* dark hole */
    { 212, 126, 126 }, /* pixel warm cream sprocket */
    {  64, 120, 114 }, /* muted sage divider */
};

static const u16 preview_base_565[6] = {
    RGB565(139, 75, 31),
    RGB565(14, 14, 16),
    RGB565(12, 12, 14),
    RGB565(132, 132, 132),
    RGB565(18, 16, 22),
    RGB565(24, 34, 28),
};
static const u16 preview_ink_565[6] = {
    RGB565(255, 196, 62),
    RGB565(255, 176, 46),
    RGB565(255, 184, 52),
    RGB565(22, 22, 24),
    RGB565(255, 200, 48),
    RGB565(155, 232, 82),
};
static const u16 preview_hole_565[6] = {
    RGB565(8, 8, 8),
    RGB565(28, 28, 30),
    RGB565(235, 235, 230),
    RGB565(8, 8, 8),
    RGB565(220, 215, 200),
    RGB565(48, 72, 54),
};

/* Compact 5x7 uppercase + digit + symbol bitmap font (index: 0..42) */
static const u8 glyph_table[][7] = {
    {0x0E,0x11,0x13,0x15,0x19,0x11,0x0E}, /* 0 */
    {0x04,0x0C,0x04,0x04,0x04,0x04,0x0E}, /* 1 */
    {0x0E,0x11,0x01,0x06,0x08,0x10,0x1F}, /* 2 */
    {0x1F,0x02,0x04,0x02,0x01,0x11,0x0E}, /* 3 */
    {0x02,0x06,0x0A,0x12,0x1F,0x02,0x02}, /* 4 */
    {0x1F,0x10,0x1E,0x01,0x01,0x11,0x0E}, /* 5 */
    {0x06,0x08,0x10,0x1E,0x11,0x11,0x0E}, /* 6 */
    {0x1F,0x01,0x02,0x04,0x08,0x08,0x08}, /* 7 */
    {0x0E,0x11,0x11,0x0E,0x11,0x11,0x0E}, /* 8 */
    {0x0E,0x11,0x11,0x0F,0x01,0x02,0x0C}, /* 9 */
    {0x0E,0x11,0x11,0x1F,0x11,0x11,0x11}, /* A */
    {0x1E,0x11,0x11,0x1E,0x11,0x11,0x1E}, /* B */
    {0x0E,0x11,0x10,0x10,0x10,0x11,0x0E}, /* C */
    {0x1C,0x12,0x11,0x11,0x11,0x12,0x1C}, /* D */
    {0x1F,0x10,0x10,0x1E,0x10,0x10,0x1F}, /* E */
    {0x1F,0x10,0x10,0x1E,0x10,0x10,0x10}, /* F */
    {0x0E,0x11,0x10,0x17,0x11,0x11,0x0F}, /* G */
    {0x11,0x11,0x11,0x1F,0x11,0x11,0x11}, /* H */
    {0x0E,0x04,0x04,0x04,0x04,0x04,0x0E}, /* I */
    {0x07,0x02,0x02,0x02,0x02,0x12,0x0C}, /* J */
    {0x11,0x12,0x14,0x18,0x14,0x12,0x11}, /* K */
    {0x10,0x10,0x10,0x10,0x10,0x10,0x1F}, /* L */
    {0x11,0x1B,0x15,0x15,0x11,0x11,0x11}, /* M */
    {0x11,0x19,0x15,0x13,0x11,0x11,0x11}, /* N */
    {0x0E,0x11,0x11,0x11,0x11,0x11,0x0E}, /* O */
    {0x1E,0x11,0x11,0x1E,0x10,0x10,0x10}, /* P */
    {0x0E,0x11,0x11,0x11,0x15,0x12,0x0D}, /* Q */
    {0x1E,0x11,0x11,0x1E,0x14,0x12,0x11}, /* R */
    {0x0F,0x10,0x10,0x0E,0x01,0x01,0x1E}, /* S */
    {0x1F,0x04,0x04,0x04,0x04,0x04,0x04}, /* T */
    {0x11,0x11,0x11,0x11,0x11,0x11,0x0E}, /* U */
    {0x11,0x11,0x11,0x11,0x11,0x0A,0x04}, /* V */
    {0x11,0x11,0x11,0x15,0x15,0x1B,0x11}, /* W */
    {0x11,0x11,0x0A,0x04,0x0A,0x11,0x11}, /* X */
    {0x11,0x11,0x0A,0x04,0x04,0x04,0x04}, /* Y */
    {0x1F,0x01,0x02,0x04,0x08,0x10,0x1F}, /* Z */
    {0x00,0x00,0x00,0x0E,0x00,0x00,0x00}, /* - */
    {0x00,0x00,0x00,0x00,0x00,0x0C,0x0C}, /* . */
    {0x08,0x0C,0x0E,0x0F,0x0E,0x0C,0x08}, /* > (triangle arrow) */
    {0x0A,0x1F,0x0A,0x0A,0x1F,0x0A,0x00}, /* # */
    {0x04,0x04,0x08,0x00,0x00,0x00,0x00}, /* ' */
    {0x00,0x0C,0x0C,0x00,0x0C,0x0C,0x00}, /* : */
    {0x00,0x00,0x00,0x00,0x00,0x00,0x00}, /* space */
};

const u8 *studio_glyph(char c)
{
    if (c >= 'a' && c <= 'z') c = (char)(c - 32);
    if (c >= '0' && c <= '9') return glyph_table[c - '0'];
    if (c >= 'A' && c <= 'Z') return glyph_table[10 + (c - 'A')];
    if (c == '-') return glyph_table[36];
    if (c == '.') return glyph_table[37];
    if (c == '>') return glyph_table[38];
    if (c == '#') return glyph_table[39];
    if (c == '\'') return glyph_table[40];
    if (c == ':') return glyph_table[41];
    return glyph_table[42];
}

/* PRNG state + exported diagnostics for emulator / verification tests */
static u32 prng_state;
static u32 shot_counter;
static int cur_frame_idx;
static int override_stamp_mode = -1;
static u32 last_stamped_num;
static u32 last_stamped_batch;
static char last_stamped_label[24];

static u32 xorshift32(void)
{
    u32 x = prng_state;
    if (!x) x = 0xA341316Cu;
    x ^= x << 13;
    x ^= x >> 17;
    x ^= x << 5;
    prng_state = x;
    return x;
}

/* Mix physical sensor LSB shot noise from 64 samples of the GP420 buffer + tick counter */
static void mix_entropy(const u8 *buf, int w, int h)
{
    u32 acc = fw_ticks() ^ (shot_counter * 2654435761u) ^ 0x9E3779B9u;
    if (buf && w >= 64 && h >= 16) {
        int i, total = 3 * w * (h >> 1);
        int step = total / 64;
        if (step < 1) step = 1;
        for (i = 0; i < 64; i++) {
            int pos = (i * step) % total;
            acc = (acc << 5) ^ (acc >> 27) ^ buf[pos];
        }
    }
    prng_state ^= acc;
    if (!prng_state) prng_state = 0xC2B2AE35u;
}

static const StudioKodakFrame *get_kframe(int idx)
{
    if (g_dat.valid && g_dat.kodak_frame_count > 0) {
        int n = g_dat.kodak_frame_count;
        if (idx < 0 || idx >= n) idx = 0;
        return &g_dat.kodak_frames[idx];
    }
    if (idx < 0 || idx >= 6) idx = 0;
    return &builtin_kframes[idx];
}

int kodak_frame_count(void)
{
    return (g_dat.valid && g_dat.kodak_frame_count > 0) ? g_dat.kodak_frame_count : 6;
}

__attribute__((used)) int kodak_frame_index(void) { return cur_frame_idx; }
__attribute__((used)) void kodak_frame_set_index(int idx)
{
    int n = kodak_frame_count();
    cur_frame_idx = ((idx % n) + n) % n;
}

__attribute__((used)) int kodak_stamp_mode(void)
{
    if (override_stamp_mode >= 0) return override_stamp_mode;
    return (int)get_kframe(cur_frame_idx)->stamp_mode;
}

__attribute__((used)) void kodak_stamp_set_mode(int mode)
{
    override_stamp_mode = clampi(mode, -1, 4);
}

__attribute__((used)) const char *kodak_frame_name(int idx) { return get_kframe(idx)->name; }
__attribute__((used)) u32 kodak_last_number(void) { return last_stamped_num; }
__attribute__((used)) u32 kodak_last_batch(void) { return last_stamped_batch; }
__attribute__((used)) const char *kodak_last_label(void) { return last_stamped_label; }
__attribute__((used)) void kodak_seed_set(u32 seed_override) { prng_state = seed_override ? seed_override : 0x5DEECE66u; }

void kodak_frame_apply(void)
{
    int cfg_idx = cfg_int("kodak_frame", 0);
    int cfg_stamp = cfg_int("stamp_mode", -1);
    int cfg_seed = cfg_int("stamp_seed", 0);
    kodak_frame_set_index(cfg_idx);
    override_stamp_mode = (cfg_stamp >= 0 && cfg_stamp <= 4) ? cfg_stamp : -1;
    prng_state = cfg_seed ? (u32)cfg_seed : (fw_ticks() ^ 0x5DEECE66u);
    shot_counter = 0;
    last_stamped_num = 0;
    last_stamped_batch = 0;
    last_stamped_label[0] = 0;
    log_printf("kodak_frame: active=%d (%s) stamp_mode=%d\r\n",
               (u32)cur_frame_idx, (u32)kodak_frame_name(cur_frame_idx), (u32)kodak_stamp_mode());
}

/* Even-aligned GP420 rectangle fill (strictly bounds-clamped to [0..w) x [0..h)) */
static void gp420_fill(u8 *buf, int w, int h, int x0, int y0, int x1, int y1, const YuvColor *c)
{
    int x, y;
    if (x0 < 0) x0 = 0;
    if (y0 < 0) y0 = 0;
    if (x1 > w) x1 = w;
    if (y1 > h) y1 = h;
    if (x0 >= x1 || y0 >= y1) return;
    for (y = y0; y < y1; y++) {
        u8 *triple = buf + 3 * w * (y >> 1);
        u8 *luma = triple + ((y & 1) ? 2 * w : 0);
        for (x = x0; x < x1; x++) luma[x] = c->y;
        if (!(y & 1)) {
            u8 *chroma = triple + w;
            int xs = x0 & ~1;
            for (x = xs; x < x1; x += 2) {
                chroma[x] = c->u;
                chroma[x + 1] = c->v;
            }
        }
    }
}

void kodak_draw_stamp_text(u8 *buf, int w, int h, const char *text, int x, int y, int scale,
                           u8 cy, u8 cu, u8 cv)
{
    YuvColor col = { cy, cu, cv };
    for (; *text; text++, x += 6 * scale) {
        const u8 *g = studio_glyph(*text);
        int r, c;
        for (r = 0; r < 7; r++) {
            for (c = 0; c < 5; c++) {
                if (g[r] & (0x10 >> c)) {
                    gp420_fill(buf, w, h, x + c * scale, y + r * scale,
                               x + (c + 1) * scale, y + (r + 1) * scale, &col);
                }
            }
        }
    }
}

static void draw_dx_barcode(u8 *buf, int w, int h, int x0, int y0, int bar_h, u32 num, const YuvColor *ink)
{
    u32 pat = num * 2654435761u;
    int i, x = x0;
    for (i = 0; i < 12; i++) {
        int bw = ((pat >> i) & 1u) ? 4 : 2;
        gp420_fill(buf, w, h, x, y0, x + bw, y0 + bar_h, ink);
        x += bw + 4;
    }
}

int kodak_frame_draw_gp420(u8 *buf, int w, int h, int frame_idx, int seq_num)
{
#if FEAT_KODAK_FRAMES
    const StudioKodakFrame *kf;
    const YuvColor *base, *ink, *hole;
    int style, smode, strip, hole_h, hole_w, pitch, margin, corner, scale, text_h, top_y, bot_y, x;
    char top_str[36], left_str[24], right_str[24], prefix[5], suffix[5], emul[21], date_str[16];
    u32 num = 0, batch = 0;

    if (!buf || w < 64 || h < 64) return 0;
    kf = get_kframe(frame_idx);
    style = clampi((int)kf->style, 0, 5);
    smode = (override_stamp_mode >= 0) ? override_stamp_mode : (int)kf->stamp_mode;

    base = &style_base[style];
    ink = &style_ink[style];
    hole = &style_hole[style];

    mix_entropy(buf, w, h);
    shot_counter++;

    memcpy(prefix, kf->prefix, 4); prefix[4] = 0;
    memcpy(suffix, kf->suffix, 4); suffix[4] = 0;
    memcpy(emul, kf->emulsion, 20); emul[20] = 0;

    if (smode == STAMP_RANDOM_ROLL36) {
        num = xorshift32() % 37u; /* 00..36 */
        fw_sprintf(left_str, "> %02d", num);
        if (kf->flags & KF_FLAG_HALF_FRAME_A) fw_sprintf(right_str, "%02dA", num);
        else fw_sprintf(right_str, "%02d", num);
    } else if (smode == STAMP_RANDOM_RANGE) {
        u32 lo = kf->rand_min, hi = kf->rand_max;
        if (hi < lo) hi = lo;
        num = lo + (xorshift32() % (hi - lo + 1u));
        fw_sprintf(left_str, "%s%02d", (u32)prefix, num);
        fw_sprintf(right_str, "%s%02d%s", (u32)prefix, num, (u32)suffix);
    } else if (smode == STAMP_SEQUENTIAL) {
        num = (u32)(seq_num >= 0 ? seq_num : (int)shot_counter);
        fw_sprintf(left_str, "> %02d", num);
        if (kf->flags & KF_FLAG_HALF_FRAME_A) fw_sprintf(right_str, "%02dA", num);
        else fw_sprintf(right_str, "%02d", num);
    } else if (smode == STAMP_RETRO_DATE) {
        u32 yr = 87u + (xorshift32() % 13u);
        u32 mo = 1u + (xorshift32() % 12u);
        u32 da = 1u + (xorshift32() % 28u);
        num = yr * 10000u + mo * 100u + da;
        fw_sprintf(left_str, "'%02d", yr);
        fw_sprintf(right_str, "%02d %02d", mo, da);
    } else {
        left_str[0] = 0;
        right_str[0] = 0;
    }

    batch = (kf->flags & KF_FLAG_BATCH_CODE) ? (1000u + (xorshift32() % 9000u)) : 0u;
    last_stamped_num = num;
    last_stamped_batch = batch;
    memcpy(last_stamped_label, left_str, 23);
    last_stamped_label[23] = 0;

    strip = ((h * 9) / 100) & ~1;
    if (strip < 24) strip = 24;
    if (style == STYLE_PIXEL_HANDHELD) strip = ((h * 75) / 1000) & ~1;
    if (strip < 20) strip = 20;

    scale = (h / 270) & ~1;
    if (scale < 2) scale = 2;
    text_h = 7 * scale;

    /* Draw top and bottom film rebates */
    gp420_fill(buf, w, h, 0, 0, w, strip, base);
    gp420_fill(buf, w, h, 0, h - strip, w, h, base);

    if (style == STYLE_PIXEL_HANDHELD) {
        int side = (w / 50) & ~1;
        int brk = (w / 44) & ~1;
        int bt = 4;
        if (side < 8) side = 8;
        gp420_fill(buf, w, h, 0, strip, side, h - strip, base);
        gp420_fill(buf, w, h, w - side, strip, w, h - strip, base);
        /* Dithered pixel divider */
        for (x = 0; x < w; x += 8) {
            gp420_fill(buf, w, h, x, strip - 4, x + 4, strip, ink);
            gp420_fill(buf, w, h, x, h - strip, x + 4, h - strip + 4, ink);
        }
        /* Corner targeting brackets */
        gp420_fill(buf, w, h, side + 6, strip + 6, side + 6 + brk, strip + 6 + bt, ink);
        gp420_fill(buf, w, h, side + 6, strip + 6, side + 6 + bt, strip + 6 + brk, ink);
        gp420_fill(buf, w, h, w - side - 6 - brk, strip + 6, w - side - 6, strip + 6 + bt, ink);
        gp420_fill(buf, w, h, w - side - 6 - bt, strip + 6, w - side - 6, strip + 6 + brk, ink);
        gp420_fill(buf, w, h, side + 6, h - strip - 6 - bt, side + 6 + brk, h - strip - 6, ink);
        gp420_fill(buf, w, h, side + 6, h - strip - 6 - brk, side + 6 + bt, h - strip - 6, ink);
        gp420_fill(buf, w, h, w - side - 6 - brk, h - strip - 6 - bt, w - side - 6, h - strip - 6, ink);
        gp420_fill(buf, w, h, w - side - 6 - bt, h - strip - 6 - brk, w - side - 6, h - strip - 6, ink);

        top_y = ((strip - text_h) / 2) & ~1;
        bot_y = (h - strip + (strip - text_h) / 2) & ~1;
        fw_sprintf(top_str, "KODAK %s", (u32)emul);
        kodak_draw_stamp_text(buf, w, h, top_str, side + 8, top_y, scale, ink->y, ink->u, ink->v);
        if (left_str[0]) {
            kodak_draw_stamp_text(buf, w, h, left_str, (w * 72 / 100) & ~1, top_y, scale, ink->y, ink->u, ink->v);
        }
        if (batch) {
            fw_sprintf(top_str, "DX-%d", batch);
            kodak_draw_stamp_text(buf, w, h, top_str, side + 8, bot_y, scale, ink->y, ink->u, ink->v);
        }
        if (right_str[0]) {
            kodak_draw_stamp_text(buf, w, h, right_str, (w * 72 / 100) & ~1, bot_y, scale, ink->y, ink->u, ink->v);
        }
    } else {
        /* Standard or Pixel-art sprocket holes */
        hole_h = ((strip * 42) / 100) & ~1;
        hole_w = ((hole_h * 3) / 4) & ~1;
        pitch = (w / 18) & ~1;
        margin = (strip / 12) & ~1;
        corner = (style == STYLE_PIXEL_KODAK) ? 0 : ((hole_h / 8) & ~1);
        if (margin < 2) margin = 2;
        if (pitch < 16) pitch = 16;

        for (x = (pitch / 4) & ~1; x + hole_w < w; x += pitch) {
            if (corner > 0) {
                gp420_fill(buf, w, h, x, margin + corner, x + hole_w, margin + hole_h - corner, hole);
                gp420_fill(buf, w, h, x + corner, margin, x + hole_w - corner, margin + hole_h, hole);
                gp420_fill(buf, w, h, x, h - margin - hole_h + corner, x + hole_w, h - margin - corner, hole);
                gp420_fill(buf, w, h, x + corner, h - margin - hole_h, x + hole_w - corner, h - margin, hole);
            } else {
                gp420_fill(buf, w, h, x, margin, x + hole_w, margin + hole_h, hole);
                gp420_fill(buf, w, h, x, h - margin - hole_h, x + hole_w, h - margin, hole);
            }
        }
        if (style == STYLE_PIXEL_KODAK) {
            for (x = 0; x < w; x += 4) {
                if (!((x / 4) & 1)) {
                    gp420_fill(buf, w, h, x, strip - 2, x + 2, strip + 2, ink);
                    gp420_fill(buf, w, h, x, h - strip - 2, x + 2, h - strip + 2, ink);
                }
            }
        }

        top_y = (strip - margin - text_h) & ~1;
        bot_y = (h - strip + margin) & ~1;
        if (batch) fw_sprintf(top_str, "KODAK %s %d", (u32)emul, batch);
        else fw_sprintf(top_str, "KODAK %s", (u32)emul);

        kodak_draw_stamp_text(buf, w, h, top_str, (w / 20) & ~1, top_y, scale, ink->y, ink->u, ink->v);
        kodak_draw_stamp_text(buf, w, h, top_str, (w * 54 / 100) & ~1, top_y, scale, ink->y, ink->u, ink->v);

        if (left_str[0]) {
            kodak_draw_stamp_text(buf, w, h, left_str, (w / 20) & ~1, bot_y, scale, ink->y, ink->u, ink->v);
            kodak_draw_stamp_text(buf, w, h, right_str, (w * 54 / 100) & ~1, bot_y, scale, ink->y, ink->u, ink->v);
        }
        if ((kf->flags & KF_FLAG_DX_BARCODE) && smode != STAMP_NONE) {
            draw_dx_barcode(buf, w, h, (w * 24 / 100) & ~1, bot_y, text_h, num, ink);
            draw_dx_barcode(buf, w, h, (w * 74 / 100) & ~1, bot_y, text_h, num, ink);
        }
    }

    /* Optional glowing retro quartz orange corner date stamp */
    if ((kf->flags & KF_FLAG_RETRO_DATE) || smode == STAMP_RETRO_DATE) {
        u32 yr = 87u + (xorshift32() % 13u);
        u32 mo = 1u + (xorshift32() % 12u);
        u32 da = 1u + (xorshift32() % 28u);
        fw_sprintf(date_str, "'%02d %02d %02d", yr, mo, da);
        kodak_draw_stamp_text(buf, w, h, date_str, (w - 9 * 6 * scale - 24) & ~1,
                              (h - strip - text_h - 10) & ~1, scale,
                              152, 42, 206); /* bright quartz orange-red */
    }
    return 1;
#else
    (void)buf; (void)w; (void)h; (void)frame_idx; (void)seq_num;
    return 0;
#endif
}

static void pv_fill(u16 *frame, int x0, int y0, int x1, int y1, u16 c)
{
    int x, y;
    if (x0 < PREVIEW_X0) x0 = PREVIEW_X0;
    if (x1 > PREVIEW_X1) x1 = PREVIEW_X1;
    if (y0 < 0) y0 = 0;
    if (y1 > PREVIEW_H) y1 = PREVIEW_H;
    for (y = y0; y < y1; y++)
        for (x = x0; x < x1; x++)
            frame[y * PREVIEW_W + x] = c;
}

void kodak_frame_draw_preview(u16 *frame, int frame_idx)
{
#if FEAT_KODAK_FRAMES
    int style = clampi((int)get_kframe(frame_idx)->style, 0, 5);
    u16 base = preview_base_565[style];
    u16 ink = preview_ink_565[style];
    u16 hole = preview_hole_565[style];
    int x;
    pv_fill(frame, PREVIEW_X0, 0, PREVIEW_X1, 7, base);
    pv_fill(frame, PREVIEW_X0, PREVIEW_H - 7, PREVIEW_X1, PREVIEW_H, base);
    if (style == STYLE_PIXEL_HANDHELD) {
        pv_fill(frame, PREVIEW_X0, 7, PREVIEW_X0 + 3, PREVIEW_H - 7, base);
        pv_fill(frame, PREVIEW_X1 - 3, 7, PREVIEW_X1, PREVIEW_H - 7, base);
        for (x = PREVIEW_X0; x < PREVIEW_X1; x += 6) {
            pv_fill(frame, x, 6, x + 3, 7, ink);
            pv_fill(frame, x, PREVIEW_H - 7, x + 3, PREVIEW_H - 6, ink);
        }
    } else {
        for (x = PREVIEW_X0 + 2; x + 4 <= PREVIEW_X1; x += 8) {
            pv_fill(frame, x, 1, x + 4, 4, hole);
            pv_fill(frame, x, PREVIEW_H - 4, x + 4, PREVIEW_H - 1, hole);
        }
        if (style == STYLE_PIXEL_KODAK) {
            for (x = PREVIEW_X0; x < PREVIEW_X1; x += 4)
                pv_fill(frame, x, 6, x + 2, 7, ink);
        }
    }
#else
    (void)frame; (void)frame_idx;
#endif
}
