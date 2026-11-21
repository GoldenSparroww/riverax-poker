/*
 * lobby.h - rooms: storage, seats and RoomInfoMsg. The lobby msgs are in lobby/handlers.h.
 */

#ifndef LOBBY_H
#define LOBBY_H

#include "config/config.h"
#include "session/player.h"

typedef enum {
    ROOM_WAIT,  // players are joining, "WAIT" in RoomListMsg
    ROOM_GAME   // a game is running, "GAME" in RoomListMsg (set from part 6 on)
} room_status_t;

typedef struct room {
    int id;                                 // 1..room_count, order in the configuration
    room_cfg_t cfg;                         // fixed properties (buy-in, max players, blinds)
    room_status_t status;
    player_t *players[MAX_ROOM_PLAYERS];    // seats in the order of joining (order matters)
    int player_count;
} room_t;

/* Creates the rooms from the configuration, all empty and waiting. */
void lobby_init(const config_t *cfg);

/* Number of rooms, ids are 1..lobby_room_count(). */
int lobby_room_count(void);

/* Returns the room with the id, or NULL if there is no such room. */
room_t *lobby_find_room(int id);

/* Seats the player at the end of the room. The caller checks that the room has space. */
void lobby_join_room(player_t *p, room_t *r);

/*
 * Removes the player from its room (no-op without a room), a ready player becomes
 * LOBBY_WAITING. The players left in the room get RoomInfoMsg. Player without room is noop.
 */
void lobby_leave_room(player_t *p);

/* Sends RoomInfoMsg (nick:ready of every seat) to all players in the room. */
void lobby_send_room_info(const room_t *r);

/* Returns 1 if the room has enough players and all of them are ready. */
int lobby_all_ready(const room_t *r);

#endif /* LOBBY_H */
