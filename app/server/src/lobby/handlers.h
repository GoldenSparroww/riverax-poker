/*
 * handlers.h - handlers of the lobby msgs (room list, join, leave, ready).
 */

#ifndef LOBBY_HANDLERS_H
#define LOBBY_HANDLERS_H

#include "net/net.h"

/* RoomsMsg: RoomListMsg with all rooms. */
int lobby_handle_rooms_list(conn_t *c, char **args);

/* JoinMsg;roomId: enter a room (only without a room), AckMsg + RoomInfoMsg to the room. */
int lobby_handle_join(conn_t *c, char **args);

/* LeaveMsg: leave the room, AckMsg + RoomInfoMsg to the rest of the room. */
int lobby_handle_leave(conn_t *c, char **args);

/* ReadyMsg: LOBBY_WAITING -> LOBBY_READY (only in a room), AckMsg + RoomInfoMsg. */
int lobby_handle_ready(conn_t *c, char **args);

/* ReadyCancelMsg: LOBBY_READY -> LOBBY_WAITING, AckMsg + RoomInfoMsg. */
int lobby_handle_ready_cancel(conn_t *c, char **args);

#endif /* LOBBY_HANDLERS_H */
