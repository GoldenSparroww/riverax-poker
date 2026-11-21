/*
 * session.h - session automaton of one connection: msg dispatching and responses.
 */

#ifndef SESSION_H
#define SESSION_H

#include "net/net.h"

/* States of the session automaton (state_machine.puml), more come with the lobby and game. */
typedef enum {
    ST_CONNECTED,        // TCP connection without a logged-in player
    ST_LOBBY_WAITING,    // logged in, in a room or without one (player->room)
    ST_LOBBY_READY,      // in a room, ready for the game
    ST_COUNT             // 3 = number of states (a trick: the last item counts the ones above)
} sess_state_t;

/*
 * Handles one msg from the client (without "\r\n"; prefix and charset already checked).
 * The msg is modified in place (split into fields).
 */
void session_on_msg(conn_t *c, char *msg);

/* Called after the connection was closed. The connection must not be used for sending. */
void session_on_close(conn_t *c);

/* Queues "PKR;" + formatted msg (without '\n') for sending. */
#ifdef __GNUC__
__attribute__((format(printf, 2, 3)))
#endif
void session_send(conn_t *c, const char *fmt, ...);

/*
 * Sends ErrorMsg and counts the invalid msg. The third one in a row closes the connection
 * after the ErrorMsg is sent. Returns -1, so handlers can write "return session_reject(...)".
 */
int session_reject(conn_t *c, int code, const char *text);

#endif /* SESSION_H */
