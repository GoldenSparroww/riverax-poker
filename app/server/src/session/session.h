/*
 * session.h - session automaton of one connection: msg dispatching and responses.
 */

#ifndef SESSION_H
#define SESSION_H

#include <stdint.h>

#include "config/config.h"
#include "net/net.h"

/*
 * States of the session automaton (state_machine.puml). DISCONNECTED is not a value: it is a
 * player without a connection (player_is_disconnected), its state is the sub-state to return to.
 */
typedef enum {
    ST_CONNECTED,        // TCP connection without a logged-in player
    ST_LOBBY_WAITING,    // logged in, in a room or without one (player->room)
    ST_LOBBY_READY,      // in a room, ready for the game
    // IN_GAME sub-states
    ST_HAND_WAITING,     // in the hand, not on turn (also all-in)
    ST_HAND_DECISION,    // on turn (after YourTurnMsg)
    ST_HAND_FOLDED,      // folded, waits for HandEndMsg
    ST_HAND_FINISH,      // after HandEndMsg, waits for NewHandMsg / BustedMsg / GameEndMsg
    ST_GAME_LOST,        // busted (spectator) or lost the game
    ST_GAME_WON,         // won the game, waits for GameEndedMsg
    ST_COUNT             // number of states (a trick: the last item counts the ones above)
} sess_state_t;

/*
 * Handles one msg from the client (without "\r\n"; prefix and charset already checked).
 * The msg is modified in place (split into fields).
 */
void session_on_msg(conn_t *c, char *msg);

/*
 * Called after the connection was closed. The connection must not be used for sending.
 * A player in a running game becomes DISCONNECTED, anywhere else the session ends.
 */
void session_on_close(conn_t *c);

/* Stores the reconnect timeout. */
void session_init(const config_t *cfg);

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

/* Like session_reject(), but sends ActionErrorMsg (an invalid move, the player stays on turn). */
int session_reject_action(conn_t *c, const char *text);

/* Handles the expired timers (reconnect timeouts, game timers), called every loop iteration. */
void session_on_tick(int64_t now_ms);

/* The nearest timer of the session layer (monotonic ms), 0 if there is none. */
int64_t session_next_deadline_ms(void);

#endif /* SESSION_H */
