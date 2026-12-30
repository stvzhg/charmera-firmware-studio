/* Film Look Engine: built-in + STUDIO.DAT user-authored film stocks, ISP color/EV/WB/edge/gamma,
 * and unified capture / preview dispatch to pixelizer, grain, Kodak frames, and custom frames.
 */
#include "mods.h"

#define cdsp_color_a ((int (*)(int, int, int, int))FW_CDSP_COLOR_A)
#define cdsp_color_b ((int (*)(int, int, int, int))FW_CDSP_COLOR_B)
#define set_ev_hw    ((void (*)(int step))FW_SET_EV)
#define set_wb_hw    ((void (*)(int wb))FW_SET_WB)
#define edge_hw      ((void (*)(int gain))FW_EDGE_HW)
#define edge_update  ((void (*)(void))FW_EDGE_UPDATE)
#define gamma_load   ((void (*)(const u32 *tbl))FW_GAMMA_LOAD)
#define stock_overlay ((int (*)(u8 *buf, int w, int h))FW_STOCK_OVERLAY)

static const StudioFilmLook builtin_films[12] = {
    { "GOLD 200",    -10,  8, 38, 40, 22,  4, 6, 1,  2,  8, 1, 0, 0, 0, {0, 0} },
    { "PORTRA 400",   -6,  5, 30, 32, 10, 10, 7, 1,  0,  6, 1, 1, 0, 0, {0, 0} },
    { "PORTRA 160",   -4,  3, 28, 29,  5, 12, 7, 1,  0,  4, 1, 1, 0, 0, {0, 0} },
    { "PORTRA 800",   -8,  7, 36, 36, 18,  8, 6, 0,  2, 14, 1, 0, 0, 0, {0, 0} },
    { "EKTAR 100",    -4,  8, 44, 46, 35,  0, 5, 1,  6,  4, 1, 0, 0, 0, {0, 0} },
    { "ULTRAMAX400",  -6, 10, 42, 44, 30,  2, 6, 2,  4, 12, 1, 0, 0, 0, {0, 0} },
    { "COLORPLUS",   -12,  6, 34, 36, 14,  8, 6, 1,  0, 10, 1, 0, 0, 0, {0, 0} },
    { "EKTACHROME",    6, -2, 40, 38, 32,  0, 5, 2,  6,  4, 1, 2, 0, 0, {0, 0} },
    { "KODACHROME",   -6, 10, 36, 42, 40,  0, 5, 1,  6,  4, 1, 2, 0, 0, {0, 0} },
    { "VISION3 500",   8, -6, 32, 30, 24, 10, 6, 3,  2, 14, 1, 1, 0, 0, {0, 0} },
    { "TRI-X 400",     0,  0,  0,  0, 45,  4, 6, 0,  6, 16, 1, 3, 0, 0, {0, 0} },
    { "BW400CN",      -2,  2,  4,  4, 18, 12, 6, 0,  2,  8, 1, 3, 0, 0, {0, 0} },
};

static int cur_mode;
static int global_border_override = -1; /* -1=per-film, 0=off, 1=kodak, 2=stock, 3=sd */
static int global_border_idx;
static u32 seq_shot_num;
static u32 gamma_work[128];

/* Per-film runtime tunable overrides */
static int tune_ev, tune_contrast, tune_fade, tune_sat, tune_warm, tune_wb, tune_sharp;

static u32 encode_branch(u32 from, u32 to)
{
    return 0xEA000000u | ((((to - from - 8u) >> 2)) & 0x00FFFFFFu);
}

static u32 encode_bl(u32 from, u32 to)
{
    return 0xEB000000u | ((((to - from - 8u) >> 2)) & 0x00FFFFFFu);
}

int film_count(void)
{
    return (g_dat.valid && g_dat.film_count > 0) ? g_dat.film_count : 12;
}

const StudioFilmLook *film_get(int idx)
{
    int n = film_count();
    if (idx < 0 || idx >= n) idx = 0;
    if (g_dat.valid && g_dat.film_count > 0) return &g_dat.films[idx];
    return &builtin_films[idx];
}

int film_current_mode(void) { return cur_mode; }
const char *film_current_name(void) { return film_get(cur_mode)->name; }
__attribute__((used)) const char *film_name_at(int idx) { return film_get(idx)->name; }

static void apply_gamma(const StudioFilmLook *f)
{
    int c = clampi((int)f->contrast + tune_contrast, -100, 100);
    int fade = clampi((int)f->fade + tune_fade, 0, 64);
    int i, prev = 0;
    for (i = 0; i < 128; i++) {
        int x0 = i * 8;
        int out0 = (x0 * 255) / 1023;
        /* Simple monotonic S-curve around mid-gray */
        int dev = out0 - 128;
        int adj = out0 + (c * dev * (128 - (dev < 0 ? -dev : dev))) / (128 * 128 * 2);
        int y0 = clampi(fade + ((255 - fade) * clampi(adj, 0, 255)) / 255, 0, 255);
        u32 word = (u32)y0;
        int k;
        prev = y0;
        for (k = 0; k < 7; k++) {
            int xk = x0 + k + 1;
            int outk = (xk * 255) / 1023;
            int yk = clampi(fade + ((255 - fade) * outk) / 255, prev, 255);
            int inc = clampi(yk - prev, 0, 3);
            word |= ((u32)inc << (8 + 2 * k));
            prev += inc;
        }
        gamma_work[i] = word;
    }
    gamma_load(gamma_work);
}

void film_select_mode(int mode)
{
    const StudioFilmLook *f;
    int n = film_count();
    int u_off, v_off, u_gain, v_gain, ev, wb;
    u32 ctx;

    cur_mode = ((mode % n) + n) % n;
    f = film_get(cur_mode);

    u_off = clampi((int)f->u_off - tune_warm, -127, 127);
    v_off = clampi((int)f->v_off + tune_warm, -127, 127);
    /* Scale chroma gains cleanly for the target sensor (32 on v006/v008, 48 on v012) */
    u_gain = FW_GAIN(clampi((int)f->u_gain + tune_sat, 0, 127));
    v_gain = FW_GAIN(clampi((int)f->v_gain + tune_sat, 0, 127));
    ev = clampi((int)f->ev_step + tune_ev, 0, 12);
    wb = clampi((int)f->wb + tune_wb, 0, 4);

    cdsp_color_a(u_off, v_off, u_gain, v_gain);
    cdsp_color_b(u_off, v_off, u_gain, v_gain);
    set_ev_hw(ev);
    set_wb_hw(wb);
    apply_gamma(f);
    /* Sync per-entry pixel palette mode so UP/DOWN directly activates palette frames */
    pixel_set_mode((int)f->pixel_idx);

    ctx = RAM32(FW_EDGE_CTX_PTR + 0xCu);
    if (ctx) {
        int s = clampi((int)f->sharpness + tune_sharp, 0, 64);
        RAM32(ctx + 0xD8Cu) = (u32)s;
        RAM32(ctx + 0xD90u) = (u32)(s + 16);
        edge_update();
        edge_hw(s);
    }
}

void film_set_param(int param, int delta)
{
    switch (param) {
        case 0: tune_ev = clampi(tune_ev + delta, -6, 6); break;
        case 1: tune_contrast = clampi(tune_contrast + delta, -60, 60); break;
        case 2: tune_fade = clampi(tune_fade + delta, 0, 48); break;
        case 3: tune_sat = clampi(tune_sat + delta, -32, 32); break;
        case 4: tune_warm = clampi(tune_warm + delta, -32, 32); break;
        case 5: tune_wb = clampi(tune_wb + delta, -2, 4); break;
        case 6: tune_sharp = clampi(tune_sharp + delta, -16, 32); break;
    }
    film_select_mode(cur_mode);
}

int film_get_param(int param)
{
    switch (param) {
        case 0: return tune_ev;
        case 1: return tune_contrast;
        case 2: return tune_fade;
        case 3: return tune_sat;
        case 4: return tune_warm;
        case 5: return tune_wb;
        case 6: return tune_sharp;
        default: return 0;
    }
}

/* Unified capture pipeline: called with full-size GP420 buffer (800x600 or 1440x1080) */
int film_capture_dispatch(u8 *buf, int w, int h)
{
    const StudioFilmLook *f = film_get(cur_mode);
    int btype, bidx;
    char note[24];
    note[0] = 0;

    if (!buf || w < 64 || h < 64) return 0;
    seq_shot_num++;

    /* 1. Ordered Bayer pixelizer */
    pixel_capture(buf, w, h);

    /* 2. Color lottery & film grain */
    grain_and_lottery_capture(buf, w, h, note);

    /* 3. Frame / Kodak random-stamp rebate */
    btype = (global_border_override >= 0) ? global_border_override : (int)f->border_type;
    bidx = (global_border_override >= 0) ? global_border_idx : (int)f->border_idx;
    if (btype == 1) {
        kodak_frame_draw_gp420(buf, w, h, bidx, (int)seq_shot_num);
    } else if (btype == 2) {
        stock_frame_capture(buf, w, h, bidx);
    } else if (btype == 3) {
        if (!sd_frame_capture(buf, w, h, bidx)) {
            kodak_frame_draw_gp420(buf, w, h, kodak_frame_index(), (int)seq_shot_num);
        }
    }

    return 1;
}

/* Unified live viewfinder preview pipeline (160x80 RGB565 plane).
 * Returns 0xFF so the stock preview overlay gate treats stock frames as out of range.
 */
u32 film_preview_dispatch(u16 *frame)
{
    const StudioFilmLook *f = film_get(cur_mode);
    int btype, bidx;
    if (!frame) return 0xFFu;

    pixel_preview(frame);
    lottery_preview(frame);

    btype = (global_border_override >= 0) ? global_border_override : (int)f->border_type;
    bidx = (global_border_override >= 0) ? global_border_idx : (int)f->border_idx;
    if (btype == 1) kodak_frame_draw_preview(frame, bidx);
    else if (btype == 2) stock_frame_preview(frame, bidx);
    else if (btype == 3) sd_frame_preview(frame, bidx);

    menu_osd_draw(frame);
    return 0xFFu;
}

void film_apply(void)
{
#if FEAT_FILM_LOOKS
    int ok = 1;
    int border_cfg = cfg_int("border_mode", -1);
    int border_idx_cfg = cfg_int("border_idx", 0);
    if (border_cfg >= 0 && border_cfg <= 3) {
        global_border_override = border_cfg;
        global_border_idx = border_idx_cfg;
    }

    if (RAM32(FW_SETTER) != 0xE92D4008u || RAM32(FW_SETTER + 4) != 0xE3500000u) {
        log_printf("film_looks: SETTER prologue mismatch @ 0x%05x (0x%08x)\r\n", FW_SETTER, RAM32(FW_SETTER));
        return;
    }

    /* Disable stock mode clamping and built-in frame/two-tone gates */
    ok &= patch32(FW_MODE_CLAMP_DOWN, 0xE3A00000u, ARM_NOP);
    ok &= patch32(FW_MODE_CLAMP_UP,   0x83A00000u, ARM_NOP);
    ok &= patch32(FW_CAPTURE_FRAME_GATE,     0xE2400004u, 0xE3A000FFu);
    ok &= patch32(FW_CAPTURE_TWOTONE_GATE_1, 0xE2400008u, 0xE3A000FFu);
    ok &= patch32(FW_CAPTURE_TWOTONE_GATE_2, 0xE2400008u, 0xE3A000FFu);
    ok &= patch32(FW_PREVIEW_TWOTONE_GATE,   0xE2400008u, 0xE3A000FFu);

    /* Route capture overlay call -> film_capture_dispatch(buf, w, h) */
    ok &= patch32(FW_CAPTURE_OVERLAY_CALL, FW_WORD_CAPTURE_OVERLAY_CALL,
                  encode_bl(FW_CAPTURE_OVERLAY_CALL, (u32)film_capture_dispatch));

    /* Route preview frame overlay: mov r0, r5; bl film_preview_dispatch */
    ok &= patch32(FW_PREVIEW_FRAME_LDRB, 0xE5D70001u, 0xE1A00005u);
    ok &= patch32(FW_PREVIEW_FRAME_GATE, 0xE2400004u,
                  encode_bl(FW_PREVIEW_FRAME_GATE, (u32)film_preview_dispatch));

    /* Adjust mode wrap/limit bounds to match exact compiled entry count */
    if (film_count() > 0 && film_count() != 12) {
        u32 lim = (u32)clampi(film_count() - 1, 0, MAX_STUDIO_FILMS - 1);
        if (RAM32(FW_MODE_WRAP_DOWN) == 0x03A0000Bu && RAM32(FW_MODE_LIMIT_UP) == 0xE350000Bu) {
            patch32(FW_MODE_WRAP_DOWN, 0x03A0000Bu, 0x03A00000u | lim);
            patch32(FW_MODE_LIMIT_UP,  0xE350000Bu, 0xE3500000u | lim);
        }
    }

    if (ok) {
        /* 4-GB safe absolute jump trampoline at FW_SETTER: ldr pc, [pc, #-4]; .word target */
        RAM32(FW_SETTER + 4) = (u32)film_select_mode;
        RAM32(FW_SETTER)     = 0xE51FF004u;
        (void)encode_branch;
    }

    log_printf("film_looks: %d looks (ok=%d, gain=%d, border=%d)\r\n",
               (u32)film_count(), (u32)ok, (u32)FW_GAIN_NORMAL, (u32)global_border_override);
    (void)stock_overlay;
#endif
}
