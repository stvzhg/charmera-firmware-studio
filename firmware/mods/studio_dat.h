/* Shared binary schema for C:\STUDIO.DAT (must match studio/dat_format.py byte-for-byte). */
#ifndef STUDIO_DAT_H
#define STUDIO_DAT_H

#include "fw.h"

#define STUDIO_DAT_VERSION 1

#define MAX_STUDIO_FILMS          48
#define MAX_STUDIO_PALETTES       16
#define MAX_STUDIO_KODAK_FRAMES   16
#define MAX_STUDIO_CUSTOM_FRAMES  16

/* Procedural Kodak & pixel-art frame styles */
#define STYLE_NEG_AMBER       0
#define STYLE_NEG_DARK        1
#define STYLE_SLIDE           2
#define STYLE_BW              3
#define STYLE_PIXEL_KODAK     4
#define STYLE_PIXEL_HANDHELD  5

/* Dynamic random number stamp modes */
#define STAMP_NONE            0
#define STAMP_RANDOM_ROLL36   1
#define STAMP_RANDOM_RANGE    2
#define STAMP_SEQUENTIAL      3
#define STAMP_RETRO_DATE      4

#define KF_FLAG_DX_BARCODE    (1u << 0)
#define KF_FLAG_BATCH_CODE    (1u << 1)
#define KF_FLAG_RETRO_DATE    (1u << 2)
#define KF_FLAG_HALF_FRAME_A  (1u << 3)

typedef struct __attribute__((packed)) {
    char magic[4];
    u16  version;
    u16  flags;
    u8   film_count;
    u8   palette_count;
    u8   kodak_frame_count;
    u8   custom_frame_count;
    u8   theme_enabled;
    u8   default_stamp_mode;
    u8   reserved[2];
    u32  crc32;
    u16  custom_theme_bg;
    u16  custom_theme_accent;
    u16  custom_theme_text;
    u16  custom_theme_panel;
    u32  reserved2;
} StudioDatHeader;

typedef struct __attribute__((packed)) {
    char name[12];
    s8   u_off;
    s8   v_off;
    u8   u_gain;
    u8   v_gain;
    s8   contrast;
    u8   fade;
    u8   ev_step;
    u8   wb;
    s8   sharpness;
    u8   grain;
    u8   border_type; /* 0=off, 1=kodak_frame, 2=stock GP+ frame, 3=custom SD .FRM */
    u8   border_idx;
    u8   flags;
    u8   pixel_idx;   /* 0=off, 1..N=activate STUDIO.DAT pixel palette on mode select */
    u8   reserved[2];
} StudioFilmLook;

typedef struct __attribute__((packed)) {
    char name[12];
    u8   color_count;
    u8   block_scale;
    u8   bayer_size;
    u8   mono_mode;
    u8   rgb[8][3];
    u8   levels[4];
} StudioPalette;

typedef struct __attribute__((packed)) {
    char name[12];
    char emulsion[20];
    u8   style;
    u8   stamp_mode;
    u8   flags;
    u8   scale_hint;
    u16  rand_min;
    u16  rand_max;
    char prefix[4];
    char suffix[4];
} StudioKodakFrame;

typedef struct __attribute__((packed)) {
    char name[12];
    char filename[12];
    u8   stamp_mode;
    u8   flags;
    u16  reserved;
} StudioCustomFrameMeta;

/* Parsed view into studio_dat_ptr() */
typedef struct {
    int valid;
    int film_count;
    int palette_count;
    int kodak_frame_count;
    int custom_frame_count;
    int theme_enabled;
    u8  default_stamp_mode;
    u16 theme_bg, theme_accent, theme_text, theme_panel;
    const StudioFilmLook        *films;
    const StudioPalette         *palettes;
    const StudioKodakFrame      *kodak_frames;
    const StudioCustomFrameMeta *custom_frames;
} StudioDatView;

#endif
