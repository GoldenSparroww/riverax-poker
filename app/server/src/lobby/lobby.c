#include <stdio.h>
#include <string.h>

#include "lobby/lobby.h"
#include "log/log.h"
#include "net/msg.h"
#include "session/session.h"

static room_t g_rooms[MAX_ROOMS];
static int g_room_count = 0;

void lobby_init(const config_t *cfg) {
    g_room_count = cfg->room_count;
    for (int i = 0; i < g_room_count; i++) {
        g_rooms[i] = (room_t){ .id = i + 1, .cfg = cfg->rooms[i], .status = ROOM_WAIT };
    }
}

int lobby_room_count(void) {
    return g_room_count;
}

room_t *lobby_find_room(int id) {
    if (id < 1 || id > g_room_count)
        return NULL;
    return &g_rooms[id - 1];
}

void lobby_join_room(player_t *p, room_t *r) {
    r->players[r->player_count++] = p;
    p->room = r;
    LOG_INFO("player '%s' joined room %d", p->nick, r->id);
}

void lobby_drop_player(player_t *p) {
    room_t *const r = p->room;

    // shift the following seats down, the order of joining stays
    int i = 0;
    while (r->players[i] != p)
        i++;
        
    memmove(
        &r->players[i], &r->players[i + 1],
        (size_t)(r->player_count - i - 1) * sizeof r->players[0]
    );
    r->player_count--;
    p->room = NULL;
}

void lobby_leave_room(player_t *p) {
    room_t *const r = p->room;

    if (r == NULL)
        return;

    lobby_drop_player(p);
    if (p->state == ST_LOBBY_READY)
        p->state = ST_LOBBY_WAITING;

    LOG_INFO("player '%s' left room %d", p->nick, r->id);
}

void lobby_broadcast_room_info(const room_t *r) {
    // per seat at most "," + nick + ":1"
    char list[MAX_ROOM_PLAYERS * (NICK_MAX_LEN + 3) + 1];
    size_t len = 0;

    list[0] = '\0';
    for (int i = 0; i < r->player_count; i++) {
        const player_t *const p = r->players[i];
        len += (size_t)snprintf(
            list + len, sizeof list - len, "%s%s:%d",
            i > 0 ? "," : "", p->nick, p->state == ST_LOBBY_READY
        );
    }

    for (int i = 0; i < r->player_count; i++) {
        if (r->players[i]->conn != NULL)
            session_send(r->players[i]->conn, MSG_ROOM_INFO ";%d;%s", r->id, list);
    }
}

int lobby_all_ready(const room_t *r) {
    if (r->player_count < MIN_ROOM_PLAYERS)
        return 0;

    for (int i = 0; i < r->player_count; i++) {
        if (r->players[i]->state != ST_LOBBY_READY)
            return 0;
    }
    
    return 1;
}

void lobby_end_game(room_t *r) {
    for (int i = 0; i < r->player_count; i++) {
        player_t *const p = r->players[i];

        // outside a game a lost connection ends the session (protocol.md, section 7)
        if (player_is_disconnected(p)) {
            LOG_INFO("player '%s' logged out (disconnected at the game end)", p->nick);
            player_remove(p);
            continue;
        }
        p->room = NULL;
        p->state = ST_LOBBY_WAITING;
    }
    r->player_count = 0;
    r->status = ROOM_WAIT;
}
