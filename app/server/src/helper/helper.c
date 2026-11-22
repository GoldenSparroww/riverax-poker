#include <errno.h>
#include <stdlib.h>
#include <time.h>

#include "helper/helper.h"

int parse_number_range(const char *s, long min, long max, long *out) {
    char *end;
    long v;

    if (s == NULL || *s == '\0')
        return -1;
    errno = 0;
    v = strtol(s, &end, 10);
    if (errno != 0 || *end != '\0' || v < min || v > max)
        return -1;
    *out = v;
    return 0;
}

int64_t time_now_ms(void) {
    struct timespec ts;

    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (int64_t)ts.tv_sec * 1000 + ts.tv_nsec / 1000000;
}

/* Number of set bits. */
int bit_count(unsigned x) {
    int count = 0;

    for (; x != 0; x >>= 1)
        count += (int)(x & 1u);
    return count;
}
