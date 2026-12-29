/* Charmera Firmware Studio — freestanding SDK runtime library. */
#include <stdarg.h>
#include "fw.h"

static char log_buf[3072];
static int log_len;
static int patched_total;

static char cfg_buf[4096];
static int cfg_len, cfg_cut;
static char cfg_path_is_studio;

static u8 dat_buf[4096];
static int dat_len;

void log_printf(const char *fmt, ...)
{
    va_list ap;
    u32 a, b, c, d;
    if (log_len > (int)sizeof(log_buf) - 160) return;
    va_start(ap, fmt);
    a = va_arg(ap, u32);
    b = va_arg(ap, u32);
    c = va_arg(ap, u32);
    d = va_arg(ap, u32);
    va_end(ap);
    log_len += fw_sprintf(log_buf + log_len, fmt, a, b, c, d);
}

void log_flush(void)
{
    int fd = fw_open("C:\\HACKLOG.TXT", O_CREATE_TRUNC_RW);
    if (fd < 0) return;
    fw_write(fd, log_buf, log_len);
    fw_delay(5);
    fw_close(fd);
}

int patch32(u32 addr, u32 expect, u32 value)
{
    u32 cur = RAM32(addr);
    if (cur != expect) {
        log_printf("  skip 0x%05x: exp 0x%08x got 0x%08x\r\n", addr, expect, cur);
        return 0;
    }
    RAM32(addr) = value;
    patched_total++;
    return 1;
}

int patch_count(void) { return patched_total; }

void cfg_load(void)
{
    int fd = fw_open("C:\\STUDIO.INI", O_RDONLY);
    if (fd >= 0) {
        cfg_path_is_studio = 1;
    } else {
        fd = fw_open("C:\\HACK.INI", O_RDONLY);
        cfg_path_is_studio = 0;
    }
    if (fd < 0) {
        log_printf("no STUDIO.INI/HACK.INI, using defaults\r\n");
        return;
    }
    cfg_len = fw_read(fd, cfg_buf, (int)sizeof(cfg_buf) - 1);
    fw_close(fd);
    if (cfg_len < 0) cfg_len = 0;
    cfg_buf[cfg_len] = 0;
    if (cfg_len == (int)sizeof(cfg_buf) - 1) cfg_cut = 1;
    log_printf("read %s (%d bytes)\r\n",
               cfg_path_is_studio ? (u32)"STUDIO.INI" : (u32)"HACK.INI", (u32)cfg_len);
}

static int is_space(char c) { return c == ' ' || c == '\t'; }
static int lower(char c) { return (c >= 'A' && c <= 'Z') ? (c + 32) : c; }

static int word_is(const char *s, const char *word)
{
    while (*word && lower(*s) == *word) { s++; word++; }
    return !*word && (!*s || is_space(*s) || *s == '\r' || *s == '\n' || *s == '#');
}

static const char *cfg_find(const char *name)
{
    const char *p = cfg_buf, *end = cfg_buf + cfg_len;
    while (p < end) {
        const char *line = p, *n = name;
        while (p < end && *p != '\n') p++;
        p++;
        while (is_space(*line)) line++;
        while (*n && lower(*line) == *n) { line++; n++; }
        if (*n) continue;
        while (is_space(*line)) line++;
        if (*line++ != '=') continue;
        while (is_space(*line)) line++;
        return line;
    }
    return 0;
}

static int parse_num(const char **s, int *out)
{
    const char *p = *s;
    int neg = (*p == '-');
    int v = 0;
    if (neg || *p == '+') p++;
    if (*p < '0' || *p > '9') return 0;
    while (*p >= '0' && *p <= '9') v = v * 10 + (*p++ - '0');
    *out = neg ? -v : v;
    *s = p;
    return 1;
}

int cfg_int(const char *name, int def)
{
    const char *line = cfg_find(name);
    int v;
    if (!line) return def;
    if (word_is(line, "on") || word_is(line, "yes") || word_is(line, "true")) return 1;
    if (word_is(line, "off") || word_is(line, "no") || word_is(line, "false")) return 0;
    return parse_num(&line, &v) ? v : def;
}

int cfg_word(const char *name, const char *words, int stride, int n, int def)
{
    const char *line = cfg_find(name);
    int i, v;
    if (!line) return def;
    for (i = 0; i < n; i++) {
        if (word_is(line, words + i * stride)) return i;
    }
    return parse_num(&line, &v) ? v : def;
}

int cfg_ints(const char *name, int *out, int n)
{
    const char *line = cfg_find(name);
    int i = 0;
    if (!line) return 0;
    while (i < n) {
        while (is_space(*line) || *line == ',') line++;
        if (!parse_num(&line, &out[i])) break;
        i++;
    }
    return i;
}

static void move_bytes(char *dst, const char *src, int n)
{
    if (dst < src) {
        while (n-- > 0) *dst++ = *src++;
    } else {
        dst += n;
        src += n;
        while (n-- > 0) *--dst = *--src;
    }
}

static char *cfg_line(const char *name, int commented, char **end)
{
    char *p = cfg_buf, *stop = cfg_buf + cfg_len;
    while (p < stop) {
        char *line = p, *q = p;
        const char *n = name;
        while (p < stop && *p != '\n') p++;
        while (is_space(*q)) q++;
        if (commented && *q++ != '#') { p++; continue; }
        while (*n && lower(*q) == *n) { q++; n++; }
        if (!*n && (is_space(*q) || *q == '=')) {
            *end = (p > line && p[-1] == '\r') ? (p - 1) : p;
            return line;
        }
        p++;
    }
    return 0;
}

int cfg_set(const char *name, const char *value)
{
    char text[96], *end, *line;
    int len, fd;
    if (cfg_cut) return 0;
    len = fw_sprintf(text, "%s = %s", name, value);
    line = cfg_line(name, 0, &end);
    if (!line) line = cfg_line(name, 1, &end);
    if (line) {
        int delta = len - (int)(end - line);
        if (cfg_len + delta >= (int)sizeof(cfg_buf)) return 0;
        move_bytes(end + delta, end, cfg_buf + cfg_len - end);
        memcpy(line, text, (unsigned)len);
        cfg_len += delta;
    } else {
        if (cfg_len + len + 2 >= (int)sizeof(cfg_buf)) return 0;
        if (cfg_len && cfg_buf[cfg_len - 1] != '\n') cfg_buf[cfg_len++] = '\n';
        memcpy(cfg_buf + cfg_len, text, (unsigned)len);
        cfg_len += len;
        cfg_buf[cfg_len++] = '\n';
    }
    cfg_buf[cfg_len] = 0;

    fd = fw_open(cfg_path_is_studio ? "C:\\STUDIO.INI" : "C:\\HACK.INI", O_CREATE_TRUNC_RW);
    if (fd < 0) return 0;
    fw_write(fd, cfg_buf, cfg_len);
    fw_delay(5);
    fw_close(fd);
    return 1;
}

int studio_dat_load(void)
{
    int fd = fw_open("C:\\STUDIO.DAT", O_RDONLY);
    if (fd < 0) {
        dat_len = 0;
        return 0;
    }
    dat_len = fw_read(fd, dat_buf, (int)sizeof(dat_buf));
    fw_close(fd);
    if (dat_len < 32 ||
        dat_buf[0] != 'S' || dat_buf[1] != 'T' || dat_buf[2] != 'D' || dat_buf[3] != 'T') {
        log_printf("STUDIO.DAT invalid or missing\r\n");
        dat_len = 0;
        return 0;
    }
    log_printf("read STUDIO.DAT (%d bytes, v%d)\r\n", (u32)dat_len, (u32)(dat_buf[4] | (dat_buf[5] << 8)));
    return dat_len;
}

const u8 *studio_dat_ptr(void) { return dat_buf; }
int studio_dat_len(void) { return dat_len; }

void *memset(void *s, int c, unsigned n)
{
    u8 *p = (u8 *)s;
    while (n--) *p++ = (u8)c;
    return s;
}

void *memcpy(void *d, const void *s, unsigned n)
{
    u8 *dp = (u8 *)d;
    const u8 *sp = (const u8 *)s;
    while (n--) *dp++ = *sp++;
    return d;
}
