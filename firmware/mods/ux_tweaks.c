/* UX Tweaks: Boot mode, sound mutes, flash override, burst shot, language lock & key receive hook. */
#include "mods.h"

#define SET(off) (*(volatile u8 *)(FW_SETTINGS + (off)))

#define MSG_SHUTTER 0x7001u
#define MSG_DOWN    0x7002u
#define MSG_UP      0x7003u
#define MSG_PLAY    0x7061u
#define MSG_POWER   0x7063u

static int flash_mode; /* 0 = auto, 1 = on, 2 = off */
static int (*fw_orig_receive)(void *q, u32 *msg, void *data, int size);

static u32 encode_bl(u32 from, u32 to)
{
    return 0xEB000000u | ((((to - from - 8u) >> 2)) & 0x00FFFFFFu);
}

int ux_flash_decide(const volatile u8 *dark_flag)
{
    if (flash_mode == 1) return 1;
    if (flash_mode == 2) return 0;
    return dark_flag ? (int)(*dark_flag) : 0;
}

int ux_burst_get(void) { return SET(0x14) != 0; }
void ux_burst_set(int on) { SET(0x14) = on ? 1u : 0u; }

int ux_keys_receive(void *q, u32 *msg, void *data, int size)
{
    int r = fw_orig_receive(q, msg, data, size);
    if (r == 0 && msg) {
        u32 m = *msg;
        if (menu_osd_handle_key(m)) {
            *msg = 0; /* swallow key handled by PLAY quick menu */
        } else if (m == MSG_UP) {
            film_select_mode(film_current_mode() + 1);
            menu_osd_notify(film_current_name());
        } else if (m == MSG_DOWN) {
            film_select_mode(film_current_mode() - 1);
            menu_osd_notify(film_current_name());
        }
    }
    return r;
}

void ux_tweaks_apply(void)
{
#if FEAT_UX_TWEAKS
    int boot_mode = cfg_int("boot_mode", 0); /* 0=menu(0x10d), 1=photo(0x102), 2=video(0x101) */
    int mute_click = cfg_int("mute_click", 1);
    int mute_shutter = cfg_int("mute_shutter", 0);
    int mute_power = cfg_int("mute_power", 0);
    int burst = cfg_int("burst", -1);
    int lang = cfg_int("language", -1);

    flash_mode = clampi(cfg_int("flash", 0), 0, 2);

    if (boot_mode == 1) patch32(FW_NEXT_STATE_LITERAL, 0x10Du, 0x102u);
    else if (boot_mode == 2) patch32(FW_NEXT_STATE_LITERAL, 0x10Du, 0x101u);

    if (burst >= 0) SET(0x14) = burst ? 1u : 0u;
    if (lang >= 0 && lang <= 10) SET(0x00) = (u8)(lang + 1);

    /* Optionally mute sound-table stores in photo mode */
    if (mute_click && (RAM32(FW_SOUND_CLICK_STORE) & 0x0E000000u) == 0x04000000u)
        patch32(FW_SOUND_CLICK_STORE, RAM32(FW_SOUND_CLICK_STORE), ARM_NOP);
    if (mute_shutter && (RAM32(FW_SOUND_SHUTTER_STORE) & 0x0E000000u) == 0x04000000u)
        patch32(FW_SOUND_SHUTTER_STORE, RAM32(FW_SOUND_SHUTTER_STORE), ARM_NOP);
    if (mute_power && (RAM32(FW_SOUND_POWEROFF_STORE) & 0x0E000000u) == 0x04000000u)
        patch32(FW_SOUND_POWEROFF_STORE, RAM32(FW_SOUND_POWEROFF_STORE), ARM_NOP);

    fw_orig_receive = (int (*)(void *, u32 *, void *, int))FW_RECEIVE;
    patch32(FW_RECEIVE_CALL, FW_WORD_RECEIVE_CALL,
            encode_bl(FW_RECEIVE_CALL, (u32)ux_keys_receive));

    log_printf("ux_tweaks: boot=%d flash=%d burst=%d mute_click=%d\r\n",
               (u32)boot_mode, (u32)flash_mode, (u32)ux_burst_get(), (u32)mute_click);
#else
    (void)fw_orig_receive;
#endif
}
