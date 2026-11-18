/*
 * player.h - storage of logged-in players.
 */

#ifndef PLAYER_H
#define PLAYER_H

#include "net/msg.h"
#include "net/net.h"
#include "session/session.h"

typedef struct player {
    sess_state_t state;            // never ST_CONNECTED, that is a connection without a player
    char nick[NICK_MAX_LEN + 1];   // "" = free slot
    conn_t *conn;
} player_t;

/* Returns the logged-in player with the nick, or NULL. */
player_t *player_find(const char *nick);

/*
 * Creates a player with the nick in a free slot and binds it to the connection
 * (p->conn and c->player). The caller sets the state. Returns NULL if no slot is free.
 */
player_t *player_add(const char *nick, conn_t *c);

/* Unbinds the player from its connection and frees the slot, the nick becomes free. */
void player_remove(player_t *p);

#endif /* PLAYER_H */
