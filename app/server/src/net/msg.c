#include <stdio.h>
#include <string.h>

#include "net/msg.h"

const char *check_msg(const char *s, size_t len, int complete) {
    if (!complete && len > 0 && s[len - 1] == '\r')
        len--;

    for (size_t i = 0; i < len; i++) {
        if (s[i] < 0x20 || s[i] > 0x7E)
            return "invalid data: non-printable character";
    }

    const size_t cmp_len = len < PREFIX_LEN ? len : PREFIX_LEN;
    if (memcmp(s, MSG_PREFIX, cmp_len) != 0 || (complete && len < PREFIX_LEN))
        return "invalid data: missing " MSG_PREFIX " prefix";

    return NULL;
}