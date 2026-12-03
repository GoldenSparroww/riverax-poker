#include <stdio.h>

#include "lobby/handlers.h"
#include "game/game.h"
#include "lobby/lobby.h"
#include "log/log.h"
#include "net/msg.h"
#include "session/player.h"
#include "session/session.h"

int lobby_handle_rooms_list(conn_t *c, char **args) {
    // per room at most "," + 7 numbers and a status, 64 is plenty
    char list[MAX_ROOMS * 64];
    size_t len = 0;

    (void)args;
    list[0] = '\0';
    for (int id = 1; id <= lobby_room_count(); id++) {
        const room_t *const r = lobby_find_room(id);
        len += (size_t)snprintf(
            list + len, sizeof list - len, "%s%d:%d:%d:%s:%d:%d:%d",
            id > 1 ? "," : "", r->id, r->player_count, r->cfg.max_players,
            r->status == ROOM_GAME ? "GAME" : "WAIT", r->cfg.buy_in, r->cfg.sb, r->cfg.bb
        );
    }
    session_send(c, "RoomListMsg;%s", list);
    return 0;
}

int lobby_handle_join(conn_t *c, char **args) {
    player_t *const p = c->player;
    int id;

    // checks in the same order as the dispatcher: format -> state -> value
    if (msg_parse_uint(args[0], &id) != 0)
        return session_reject(c, ERR_FORMAT, ERR_TXT_FORMAT);
    if (p->room != NULL)
        return session_reject(c, ERR_STATE, ERR_TXT_STATE);

    room_t *const r = lobby_find_room(id);
    if (r == NULL)
        return session_reject(c, ERR_ROOM, ERR_TXT_ROOM_NOT_FOUND);
    if (r->status == ROOM_GAME)
        return session_reject(c, ERR_ROOM, ERR_TXT_GAME_RUNNING);
    if (r->player_count >= r->cfg.max_players)
        return session_reject(c, ERR_ROOM, ERR_TXT_ROOM_FULL);

    lobby_join_room(p, r);
    session_send(c, "AckMsg");
    lobby_broadcast_room_info(r);
    return 0;
}

int lobby_handle_leave(conn_t *c, char **args) {
    room_t *const r = c->player->room;
    (void)args;
    if (c->player->room == NULL)
        return session_reject(c, ERR_STATE, ERR_TXT_STATE);

    lobby_leave_room(c->player);
    session_send(c, "AckMsg");
    lobby_broadcast_room_info(r);
    return 0;
}

int lobby_handle_ready(conn_t *c, char **args) {
    player_t *const p = c->player;
    room_t *const r = p->room;

    (void)args;
    if (r == NULL)
        return session_reject(c, ERR_STATE, ERR_TXT_STATE);

    p->state = ST_LOBBY_READY;
    LOG_INFO("player '%s' is ready in room %d", p->nick, r->id);
    session_send(c, "AckMsg");
    lobby_broadcast_room_info(r);

    if (lobby_all_ready(r)) {
        LOG_INFO("room %d: all %d players ready", r->id, r->player_count);
        game_start(r);
    }
    return 0;
}

int lobby_handle_ready_cancel(conn_t *c, char **args) {
    player_t *const p = c->player;

    (void)args;
    p->state = ST_LOBBY_WAITING;
    LOG_INFO("player '%s' is not ready in room %d", p->nick, p->room->id);
    session_send(c, "AckMsg");
    lobby_broadcast_room_info(p->room);
    return 0;
}
