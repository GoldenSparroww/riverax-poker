/*
 * player.h - storage of logged-in players.
 */

#ifndef PLAYER_H
#define PLAYER_H

#include <stdint.h>

#include "net/msg.h"
#include "net/net.h"
#include "session/session.h"

struct room;  // defined by the lobby module

typedef struct player {
    sess_state_t state;            // never ST_CONNECTED, that is a connection without a player;
                                   // while DISCONNECTED the sub-state to return to (IN_GAME[H])
    char nick[NICK_MAX_LEN + 1];   // "" = free slot
    conn_t *conn;                  // NULL = DISCONNECTED (only in a running game)
    struct room *room;             // LOBBY_WAITING attribute: room the player is in, NULL = no room
    int64_t reconnect_deadline_ms; // DISCONNECTED: when the player is removed (monotonic)
} player_t;

/* Returns the logged-in player with the nick, or NULL. */
player_t *player_find(const char *nick);

/*
 * Creates a player with the nick in a free slot and binds it to the connection
 * (p->conn and c->player), without a room. The caller sets the state. Returns NULL if no
 * slot is free.
 */
player_t *player_add(const char *nick, conn_t *c);

/* Unbinds the player from its connection and frees the slot, the nick becomes free. */
void player_remove(player_t *p);

/* Returns 1 if the player lost its connection in a game and waits for ReconnectMsg. */
int player_is_disconnected(const player_t *p);

/* DISCONNECTED: unbinds the player from its connection, it waits until deadline_ms. */
void player_disconnect(player_t *p, int64_t deadline_ms);

/* Binds a DISCONNECTED player to the new connection (p->conn and c->player). */
void player_reconnect(player_t *p, conn_t *c);

/* A DISCONNECTED player whose reconnect timeout expired at now_ms, or NULL. */
player_t *player_find_expired(int64_t now_ms);

/* The nearest reconnect timeout of all DISCONNECTED players (monotonic ms), 0 if none. */
int64_t player_next_deadline_ms(void);

#endif /* PLAYER_H */
