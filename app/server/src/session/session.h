#ifndef SESSION_H
#define SESSION_H

#include "net/net.h"

/*
 * Handles one msg from the client (without "\r\n"; prefix and charset already checked).
 * The msg is modified in place (split into fields).
 */
void session_on_msg(conn_t *c, char *msg);

/* Called after the connection was closed. The connection must not be used for sending. */
void session_on_close(conn_t *c);

#endif /* SESSION_H */
