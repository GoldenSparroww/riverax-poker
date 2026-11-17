#ifndef MSG_H
#define MSG_H

#include <stddef.h>

#define MSG_PREFIX "PKR;"
#define PREFIX_LEN (sizeof MSG_PREFIX - 1)

#define MSG_PING MSG_PREFIX "PingMsg"
#define MSG_SERVER_FULL MSG_PREFIX "ErrorMsg;5;server is full\n"

/*
 * Checks a msg or its beginning. A complete msg has "\r\n" already removed, an incomplete
 * one may end with '\r' that waits for its '\n'. Returns NULL if OK, else the reason.
 */
const char *check_msg(const char *s, size_t len, int complete);

#endif /* MSG_H */