/*
 * handlers.h - handlers of the session msgs (login, ping).
 */

#ifndef SESSION_HANDLERS_H
#define SESSION_HANDLERS_H

#include "net/net.h"

/* PongMsg: nothing to do, the dispatcher refreshes the activity. */
int session_handle_pong(conn_t *c, char **args);

/* NicknameMsg;nick: login, CONNECTED -> LOBBY_WAITING. */
int session_handle_nickname(conn_t *c, char **args);

/* CorrectQuitMsg: leaves the room (if any), AckMsg, then the connection is closed. */
int session_handle_correct_quit(conn_t *c, char **args);

#endif /* SESSION_HANDLERS_H */
