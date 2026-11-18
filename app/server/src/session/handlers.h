/*
 * handlers.h - handlers of the session msgs (login, ping).
 */

#ifndef HANDLERS_H
#define HANDLERS_H

#include "net/net.h"

/* PongMsg: nothing to do, the dispatcher refreshes the activity. */
int handle_pong(conn_t *c, char **args);

/* NicknameMsg;nick: login, CONNECTED -> LOBBY_WAITING. */
int handle_nickname(conn_t *c, char **args);

#endif /* HANDLERS_H */
