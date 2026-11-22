#ifndef HELPER_H
#define HELPER_H

#include <stdint.h>

/* Converts the whole string to a number in <min, max>. Returns 0 on success. */
int parse_number_range(const char *s, long min, long max, long *out);

/* Monotonic time in milliseconds (not affected by changes of the system clock). */
int64_t time_now_ms(void);

/* Number of set bits. */
int bit_count(unsigned x);

#endif /* HELPER_H */