#include <ctype.h>
#include <stdio.h>
#include <string.h>

#include "net/msg.h"

const char *msg_check(const char *s, size_t len, int complete) {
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

int msg_split(char *s, char **fields, int max) {
    int n = 0;

    for (;;) {
        if (n == max)
            return -1;
        fields[n++] = s;

        char *const sep = strchr(s, ';');
        if (sep == NULL)
            return n;
        *sep = '\0';
        s = sep + 1;
    }
}

int msg_is_valid_nick(const char *s) {
    const size_t len = strlen(s);

    if (len < NICK_MIN_LEN || len > NICK_MAX_LEN)
        return 0;
    for (size_t i = 0; i < len; i++) {
        if (!isalnum((unsigned char)s[i]) && s[i] != '_')
            return 0;
    }
    return 1;
}

int msg_parse_uint(const char *s, int *out) {
    const size_t len = strlen(s);
    int value = 0;

    if (len == 0 || len > UINT_MAX_DIGITS || (s[0] == '0' && len > 1))
        return -1;
    for (size_t i = 0; i < len; i++) {
        if (!isdigit((unsigned char)s[i]))
            return -1;
        value = value * 10 + (s[i] - '0');
    }
    *out = value;
    return 0;
}
