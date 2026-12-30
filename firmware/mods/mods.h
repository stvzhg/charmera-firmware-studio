/* Shared module interfaces for Charmera Firmware Studio. */
#ifndef MODS_H
#define MODS_H

#include "fw.h"
#include "studio_dat.h"

#define PREVIEW_W  160
#define PREVIEW_H  80
#define PREVIEW_X0 24
#define PREVIEW_X1 136

/* Compile-time feature flags (default all on when built standalone) */
#ifndef FEAT_FILM_LOOKS
#define FEAT_FILM_LOOKS 1
#endif
#ifndef FEAT_PIXEL_FX
#define FEAT_PIXEL_FX 1
#endif
#ifndef FEAT_KODAK_FRAMES
#define FEAT_KODAK_FRAMES 1
#endif
#ifndef FEAT_CUSTOM_FRAMES
#define FEAT_CUSTOM_FRAMES 1
#endif
#ifndef FEAT_MENU_OSD
#define FEAT_MENU_OSD 1
#endif
#ifndef FEAT_THEMES
#define FEAT_THEMES 1
#endif
#ifndef FEAT_UX_TWEAKS
#define FEAT_UX_TWEAKS 1
#endif
#ifndef FEAT_RESTORE
#define FEAT_RESTORE 1
#endif

/* Active STUDIO.DAT view (initialized by main.c) */
extern StudioDatView g_dat;

/* Glyph helper (5x7 bitmap font, in kodak_frame.c or menu_osd.c) */
const u8 *studio_glyph(char c);

/* Restore (mods/restore.c) */
int restore_apply(void);

/* Film looks (mods/film_looks.c) */
void film_apply(void);
void film_select_mode(int mode);
int  film_current_mode(void);
int  film_count(void);
const char *film_current_name(void);
const char *film_name_at(int idx);
const StudioFilmLook *film_get(int idx);
void film_set_param(int param, int delta);
int  film_get_param(int param);
int  film_capture_dispatch(u8 *buf, int w, int h);
u32  film_preview_dispatch(u16 *frame);

/* Pixel FX, Color Lottery & Grain (mods/pixel_fx.c) */
void pixel_apply(void);
int  pixel_mode(void);
int  pixel_count(void);
void pixel_set_mode(int m);
const char *pixel_name(void);
void pixel_capture(u8 *buf, int w, int h);
void pixel_preview(u16 *frame);
int  grain_get(void);
void grain_set(int v);
int  lottery_get(void);
void lottery_set(int v);
void grain_and_lottery_capture(u8 *buf, int w, int h, char *note_out);
void lottery_preview(u16 *frame);

/* Procedural Kodak Film Frames, Pixel Frames & Random Stamper (mods/kodak_frame.c) */
void kodak_frame_apply(void);
int  kodak_frame_count(void);
int  kodak_frame_index(void);
void kodak_frame_set_index(int idx);
int  kodak_stamp_mode(void);
void kodak_stamp_set_mode(int mode);
const char *kodak_frame_name(int idx);
int  kodak_frame_draw_gp420(u8 *buf, int w, int h, int frame_idx, int seq_num);
void kodak_frame_draw_preview(u16 *frame, int frame_idx);
void kodak_draw_stamp_text(u8 *buf, int w, int h, const char *text, int x, int y, int scale,
                           u8 cy, u8 cu, u8 cv);
u32  kodak_last_number(void);
u32  kodak_last_batch(void);
const char *kodak_last_label(void);
void kodak_seed_set(u32 seed_override);

/* Built-in GP+ frames & unlimited custom SD .FRM frames (mods/custom_frames.c) */
void custom_frames_apply(void);
int  stock_frame_capture(u8 *buf, int w, int h, int f);
void stock_frame_preview(u16 *frame, int f);
const char *stock_frame_name(int f);
int  sd_frame_count(void);
int  sd_frame_capture(u8 *buf, int w, int h, int idx);
void sd_frame_preview(u16 *frame, int idx);

/* In-camera PLAY menu & OSD badges (mods/menu_osd.c) */
void menu_osd_apply(void);
int  menu_osd_handle_key(u32 msg);
void menu_osd_draw(u16 *frame);
int  menu_osd_is_open(void);
void menu_osd_notify(const char *text);

/* UI color themes (mods/themes.c) */
#define STUDIO_THEMES 14  /* 0..12 built-in + 13 custom from STUDIO.DAT */
void themes_apply(void);
void themes_set(int t);
int  themes_get(void);
const char *themes_name(void);
u16  themes_text_color(void);

/* UX tweaks (mods/ux_tweaks.c) */
void ux_tweaks_apply(void);
int  ux_flash_decide(const volatile u8 *dark_flag);
int  ux_burst_get(void);
void ux_burst_set(int on);
int  ux_keys_receive(void *q, u32 *msg, void *data, int size);

#endif
