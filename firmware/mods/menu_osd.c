/* In-camera PLAY quick-settings menu & compact RGB565 OSD badge. */
#include "mods.h"

#define MSG_SHUTTER 0x7001u
#define MSG_DOWN    0x7002u
#define MSG_UP      0x7003u
#define MSG_PLAY    0x7061u

#define MENU_ROWS 8
#define RGB565(r, g, b) ((u16)((((r) & 0xF8) << 8) | (((g) & 0xFC) << 3) | ((b) >> 3)))

static const char row_labels[MENU_ROWS][10] = {
    "FRAME", "STAMP", "PIXEL", "GRAIN", "EV", "CONTRAST", "LOTTERY", "THEME"
};

static int menu_open;
static int menu_row;
static char badge_text[24];
static int badge_ttl;

__attribute__((used)) int menu_osd_is_open(void) { return menu_open; }

void menu_osd_notify(const char *text)
{
    int i = 0;
    while (text && text[i] && i < 20) {
        badge_text[i] = text[i];
        i++;
    }
    badge_text[i] = 0;
    badge_ttl = 12;
}

void menu_osd_apply(void)
{
#if FEAT_MENU_OSD
    menu_open = 0;
    menu_row = 0;
    menu_osd_notify(film_current_name());
    log_printf("menu_osd: ready (%d rows)\r\n", (u32)MENU_ROWS);
#endif
}

static void adjust_row(int row, int delta)
{
    switch (row) {
        case 0: kodak_frame_set_index(kodak_frame_index() + delta); break;
        case 1: kodak_stamp_set_mode((kodak_stamp_mode() + delta + 5) % 5); break;
        case 2: pixel_set_mode((pixel_mode() + delta + (pixel_count() + 1)) % (pixel_count() + 1)); break;
        case 3: grain_set(grain_get() + delta * 4); break;
        case 4: film_set_param(0, delta); break;
        case 5: film_set_param(1, delta * 10); break;
        case 6: lottery_set((lottery_get() + delta + 4) % 4); break;
        case 7: themes_set(themes_get() + delta); break;
    }
}

int menu_osd_handle_key(u32 msg)
{
#if FEAT_MENU_OSD
    if (msg == MSG_PLAY) {
        if (!menu_open) {
            menu_open = 1;
            menu_row = 0;
        } else if (menu_row + 1 < MENU_ROWS) {
            menu_row++;
        } else {
            menu_open = 0;
            return 0; /* let last press fall through to gallery */
        }
        return 1;
    }
    if (!menu_open) return 0;
    if (msg == MSG_UP) { adjust_row(menu_row, 1); return 1; }
    if (msg == MSG_DOWN) { adjust_row(menu_row, -1); return 1; }
    if (msg == MSG_SHUTTER) { menu_open = 0; return 1; }
    return 0;
#else
    (void)msg;
    return 0;
#endif
}

static void pv_rect(u16 *frame, int x0, int y0, int x1, int y1, u16 c)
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

static void pv_text(u16 *frame, const char *s, int x, int y, u16 c)
{
    for (; *s; s++, x += 6) {
        const u8 *g = studio_glyph(*s);
        int r, col;
        for (r = 0; r < 7; r++) {
            for (col = 0; col < 5; col++) {
                if (g[r] & (0x10 >> col)) {
                    int px = x + col, py = y + r;
                    if (px >= PREVIEW_X0 && px < PREVIEW_X1 && py >= 0 && py < PREVIEW_H)
                        frame[py * PREVIEW_W + px] = c;
                }
            }
        }
    }
}

void menu_osd_draw(u16 *frame)
{
#if FEAT_MENU_OSD
    char line[24];
    u16 bg = RGB565(18, 20, 26);
    u16 fg = RGB565(255, 196, 62);
    u16 wh = RGB565(245, 245, 245);

    if (!frame) return;
    if (menu_open) {
        pv_rect(frame, PREVIEW_X0 + 4, 24, PREVIEW_X1 - 4, 56, bg);
        pv_rect(frame, PREVIEW_X0 + 4, 24, PREVIEW_X1 - 4, 25, fg);
        pv_rect(frame, PREVIEW_X0 + 4, 55, PREVIEW_X1 - 4, 56, fg);
        pv_text(frame, row_labels[menu_row], PREVIEW_X0 + 8, 29, fg);
        switch (menu_row) {
            case 0: fw_sprintf(line, "%s", (u32)kodak_frame_name(kodak_frame_index())); break;
            case 1: fw_sprintf(line, "M%d", (u32)kodak_stamp_mode()); break;
            case 2: fw_sprintf(line, "%s", (u32)pixel_name()); break;
            case 3: fw_sprintf(line, "%d", (u32)grain_get()); break;
            case 4: fw_sprintf(line, "%d", (u32)film_get_param(0)); break;
            case 5: fw_sprintf(line, "%d", (u32)film_get_param(1)); break;
            case 6: fw_sprintf(line, "%d", (u32)lottery_get()); break;
            case 7: fw_sprintf(line, "%s", (u32)themes_name()); break;
            default: line[0] = 0; break;
        }
        pv_text(frame, line, PREVIEW_X0 + 8, 42, wh);
    } else if (badge_ttl > 0 && badge_text[0]) {
        int len = 0;
        while (badge_text[len] && len < 16) len++;
        pv_rect(frame, PREVIEW_X0 + 2, 60, PREVIEW_X0 + 6 + len * 6, 72, bg);
        pv_text(frame, badge_text, PREVIEW_X0 + 4, 62, fg);
        badge_ttl--;
    }
#else
    (void)frame;
#endif
}
