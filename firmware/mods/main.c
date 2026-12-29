/* Charmera Firmware Studio — HACK.BIN entry point.
 *
 * Non-negotiable safety guard: checks FW_IS_TARGET() before logging or touching ANY firmware
 * address. If run on the wrong hardware revision, returns immediately with 0 patches applied.
 */
#include "mods.h"

StudioDatView g_dat;

static void parse_studio_dat(void)
{
    int len = studio_dat_load();
    const u8 *raw = studio_dat_ptr();
    const StudioDatHeader *hdr;
    int off = (int)sizeof(StudioDatHeader);

    memset(&g_dat, 0, sizeof(g_dat));
    if (len < (int)sizeof(StudioDatHeader)) return;

    hdr = (const StudioDatHeader *)raw;
    if (hdr->version != STUDIO_DAT_VERSION) {
        log_printf("STUDIO.DAT unsupported version %d\r\n", (u32)hdr->version);
        return;
    }

    g_dat.film_count = clampi((int)hdr->film_count, 0, MAX_STUDIO_FILMS);
    g_dat.palette_count = clampi((int)hdr->palette_count, 0, MAX_STUDIO_PALETTES);
    g_dat.kodak_frame_count = clampi((int)hdr->kodak_frame_count, 0, MAX_STUDIO_KODAK_FRAMES);
    g_dat.custom_frame_count = clampi((int)hdr->custom_frame_count, 0, MAX_STUDIO_CUSTOM_FRAMES);
    g_dat.theme_enabled = hdr->theme_enabled;
    g_dat.default_stamp_mode = hdr->default_stamp_mode;
    g_dat.theme_bg = hdr->custom_theme_bg;
    g_dat.theme_accent = hdr->custom_theme_accent;
    g_dat.theme_text = hdr->custom_theme_text;
    g_dat.theme_panel = hdr->custom_theme_panel;

    if (off + g_dat.film_count * (int)sizeof(StudioFilmLook) <= len) {
        g_dat.films = (const StudioFilmLook *)(raw + off);
        off += g_dat.film_count * (int)sizeof(StudioFilmLook);
    } else g_dat.film_count = 0;

    if (off + g_dat.palette_count * (int)sizeof(StudioPalette) <= len) {
        g_dat.palettes = (const StudioPalette *)(raw + off);
        off += g_dat.palette_count * (int)sizeof(StudioPalette);
    } else g_dat.palette_count = 0;

    if (off + g_dat.kodak_frame_count * (int)sizeof(StudioKodakFrame) <= len) {
        g_dat.kodak_frames = (const StudioKodakFrame *)(raw + off);
        off += g_dat.kodak_frame_count * (int)sizeof(StudioKodakFrame);
    } else g_dat.kodak_frame_count = 0;

    if (off + g_dat.custom_frame_count * (int)sizeof(StudioCustomFrameMeta) <= len) {
        g_dat.custom_frames = (const StudioCustomFrameMeta *)(raw + off);
    } else g_dat.custom_frame_count = 0;

    g_dat.valid = 1;
    log_printf("STUDIO.DAT: %d films, %d palettes, %d kodak, %d custom\r\n",
               (u32)g_dat.film_count, (u32)g_dat.palette_count,
               (u32)g_dat.kodak_frame_count, (u32)g_dat.custom_frame_count);
}

int main(u32 load_base)
{
    /* HARD SAFETY GUARD: wrong hardware revision -> exit immediately, 0 memory modified */
    if (!FW_IS_TARGET()) return 0;

    log_printf("Charmera Firmware Studio %s (%s / %s) @ 0x%08x\r\n",
               (u32)STUDIO_VERSION, (u32)FW_BUILD_NAME, (u32)FW_SENSOR_NAME, load_base);

    /* Factory restore path: write nothing to SD card (power-off does not flush FS) */
    if (restore_apply()) return 0;

    cfg_load();
    parse_studio_dat();

    kodak_frame_apply();
    custom_frames_apply();
    pixel_apply();
    themes_apply();
    film_apply();
    ux_tweaks_apply();
    menu_osd_apply();

    log_printf("applied %d verified patches\r\n", (u32)patch_count());
    log_flush();
    return 1;
}
