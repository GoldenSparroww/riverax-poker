#include <stdarg.h>
#include <stdio.h>
#include <time.h>

#include "log/log.h"

static FILE *g_file = NULL;

static const char *level_to_str(log_level_t level) {
    switch (level) {
        case LOG_LVL_DEBUG: return "DEBUG";
        case LOG_LVL_INFO:  return "INFO";
        case LOG_LVL_WARN:  return "WARN";
        case LOG_LVL_ERROR: return "ERROR";
    }
    return "?";
}

int log_init(const char *path) {
    if (path == NULL)
        return 0;
    g_file = fopen(path, "a");
    if (g_file == NULL) {
        LOG_ERROR("cannot open log file '%s'", path);
        return -1;
    }
    return 0;
}

void log_close(void) {
    if (g_file != NULL) {
        fclose(g_file);
        g_file = NULL;
    }
}

/* Writes one line to a stream and flushes it immediately (for pipes and tests). */
static void emit(
    FILE *out, const char *stamp, const char *level, const char *fmt, va_list args
) {
    fprintf(out, "%s [%s] ", stamp, level);
    vfprintf(out, fmt, args);
    fputc('\n', out);
    fflush(out);
}

void log_write(log_level_t level, const char *fmt, ...) {
    char stamp[32];
    const time_t now = time(NULL);
    const struct tm *const tm_now = localtime(&now);
    va_list args;

    if (tm_now == NULL || strftime(stamp, sizeof stamp, "%Y-%m-%d %H:%M:%S", tm_now) == 0)
        snprintf(stamp, sizeof stamp, "?");

    FILE *const console =(level >= LOG_LVL_WARN) ? stderr : stdout;

    va_start(args, fmt);
    emit(console, stamp, level_to_str(level), fmt, args);
    va_end(args);

    if (g_file != NULL) {
        va_start(args, fmt);
        emit(g_file, stamp, level_to_str(level), fmt, args);
        va_end(args);
    }
}
