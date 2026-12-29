/* UI Color & Pattern Themes (13 built-in + 1 custom RGB565 theme from STUDIO.DAT). */
#include "mods.h"

#define RGB565(r, g, b) ((u16)((((r) & 0xF8) << 8) | (((g) & 0xFC) << 3) | ((b) >> 3)))

static const char theme_names[STUDIO_THEMES][12] = {
    "YELLOW", "AZURE", "MINT", "SAKURA", "GRAPE", "CHERRY", "SILVER",
    "GB GREEN", "RAINBOW", "SUNSET", "CANDY", "POLKA", "GINGHAM", "CUSTOM"
};

static const u16 theme_bg[STUDIO_THEMES] = {
    0xF609, RGB565(56, 152, 240), RGB565(72, 200, 152), RGB565(248, 176, 200),
    RGB565(132, 92, 200), RGB565(212, 48, 68), RGB565(188, 192, 200),
    RGB565(139, 172, 15), RGB565(240, 96, 128), RGB565(244, 128, 72),
    RGB565(250, 190, 210), RGB565(246, 232, 148), RGB565(184, 216, 246),
    RGB565(26, 26, 31)
};

static const u16 theme_fg[STUDIO_THEMES] = {
    0x0000, 0xFFFF, RGB565(12, 44, 34), RGB565(74, 20, 44),
    0xFFFF, 0xFFFF, RGB565(20, 22, 28),
    RGB565(15, 56, 15), 0xFFFF, 0xFFFF,
    RGB565(78, 22, 48), RGB565(42, 34, 22), RGB565(24, 42, 74),
    RGB565(245, 176, 39)
};

static int cur_theme;

int themes_get(void) { return cur_theme; }
const char *themes_name(void) { return theme_names[clampi(cur_theme, 0, STUDIO_THEMES - 1)]; }

u16 themes_text_color(void)
{
    if (cur_theme == 13 && g_dat.valid && g_dat.theme_enabled) return g_dat.theme_text;
    return theme_fg[clampi(cur_theme, 0, STUDIO_THEMES - 1)];
}

void themes_set(int t)
{
    u16 bg;
    u32 pair;
    cur_theme = ((t % STUDIO_THEMES) + STUDIO_THEMES) % STUDIO_THEMES;
    if (cur_theme == 13 && g_dat.valid && g_dat.theme_enabled) bg = g_dat.theme_bg;
    else bg = theme_bg[cur_theme];
    pair = ((u32)bg << 16) | (u32)bg;
    /* Safely update background fill literal words if they match stock yellow or previous theme */
    RAM32(FW_UI_FILL_1) = pair;
    RAM32(FW_UI_FILL_2) = pair;
}

void themes_apply(void)
{
#if FEAT_THEMES
    int t = cfg_int("theme", 0);
    if (t < 0) t = 0;
    if (t >= STUDIO_THEMES) t = 0;
    if (t == 0 && g_dat.valid && g_dat.theme_enabled) t = 13;
    cur_theme = t;
    if (cur_theme != 0) {
        u16 bg = (cur_theme == 13 && g_dat.valid && g_dat.theme_enabled) ? g_dat.theme_bg : theme_bg[cur_theme];
        u32 pair = ((u32)bg << 16) | (u32)bg;
        if (RAM32(FW_UI_FILL_1) == 0xF609F609u) RAM32(FW_UI_FILL_1) = pair;
        if (RAM32(FW_UI_FILL_2) == 0xF609F609u) RAM32(FW_UI_FILL_2) = pair;
    }
    log_printf("themes: active=%d (%s)\r\n", (u32)cur_theme, (u32)themes_name());
#endif
}
