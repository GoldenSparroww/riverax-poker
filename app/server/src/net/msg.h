#ifndef MSG_H
#define MSG_H

#include <stddef.h>

#define MSG_PREFIX "PKR;"
#define PREFIX_LEN (sizeof MSG_PREFIX - 1)

#define MSG_PING MSG_PREFIX "PingMsg"
#define MSG_SERVER_FULL MSG_PREFIX "ErrorMsg;5;server is full\n"

#define MSG_MAX_FIELDS 4  // name + at most 3 args, more is always an invalid format
#define NICK_MIN_LEN 3
#define NICK_MAX_LEN 16

/*
 * Checks a msg or its beginning. A complete msg has "\r\n" already removed, an incomplete
 * one may end with '\r' that waits for its '\n'. Returns NULL if OK, else the reason.
 */
const char *msg_check(const char *s, size_t len, int complete);

/*
 * Splits s (a msg without the prefix) by ';' in place, fields[0] is the msg name.
 * Empty fields are kept. Returns the number of fields, or -1 if there are more than max.
 */
int msg_split(char *s, char **fields, int max);

/* Returns 1 if s is a valid nick (NICK_MIN_LEN-NICK_MAX_LEN chars [A-Za-z0-9_]), else 0. */
int msg_is_valid_nick(const char *s);

#endif /* MSG_H */
