/*
 * log.h - simple server logging.
 *
 * Every line has the form "YYYY-MM-DD HH:MM:SS [LEVEL] message". INFO and DEBUG go to
 * stdout, WARN and ERROR to stderr. If a file is given, all lines are written there too.
 * Logging before log_init() is fine (console only).
 */

#ifndef LOG_H
#define LOG_H

typedef enum {
    LOG_LVL_DEBUG,
    LOG_LVL_INFO,
    LOG_LVL_WARN,
    LOG_LVL_ERROR
} log_level_t;

/* Opens the log file (append). path == NULL = console only. Returns 0 on success. */
int log_init(const char *path);

/* Closes the log file. */
void log_close(void);

#ifdef __GNUC__
__attribute__((format(printf, 2, 3)))
#endif
void log_write(log_level_t level, const char *fmt, ...);

#define LOG_DEBUG(...) log_write(LOG_LVL_DEBUG, __VA_ARGS__)
#define LOG_INFO(...) log_write(LOG_LVL_INFO, __VA_ARGS__)
#define LOG_WARN(...) log_write(LOG_LVL_WARN, __VA_ARGS__)
#define LOG_ERROR(...) log_write(LOG_LVL_ERROR, __VA_ARGS__)

#endif /* LOG_H */
