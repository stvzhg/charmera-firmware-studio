/* Safe zero-write SD factory restore trigger (MIT).
 * When a factory-stamped JH_5408202505201029_*.bin sits in the SD root, patch FW_LOADER_RESULT
 * so the stock updater runs cleanly without writing anything to the card beforehand.
 */
#include "mods.h"

int restore_apply(void)
{
#if FEAT_RESTORE
    typedef int (*findfirst_fn)(const char *pat, void *ent, int attr);
    findfirst_fn ff = (findfirst_fn)FW_FINDFIRST;
    if (ff("C:\\JH_5408202505201029_*.bin", (void *)FW_DIRENT, 0) >= 0) {
        u32 a;
        for (a = FW_LOADER; a + 8 <= FW_LOADER_END; a += 4) {
            if (RAM32(a) == 0xE3A00000u && RAM32(a + 4) == 0xE8BD8070u) {
                patch32(a, 0xE3A00000u, 0xE3A00001u); /* mov r0, #0 -> mov r0, #1 */
                return 1;
            }
        }
    }
#endif
    return 0;
}
