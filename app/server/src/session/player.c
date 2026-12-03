#include <stdio.h>
#include <string.h>

#include "session/player.h"
#include "config/config.h"

// static storage is zeroed: all nicks are "" = all slots free at start
static player_t g_players[LIMIT_MAX_PLAYERS_TOTAL];

player_t *player_find(const char *nick) {
    for (int i = 0; i < LIMIT_MAX_PLAYERS_TOTAL; i++) {
        if (strcmp(g_players[i].nick, nick) == 0)
            return &g_players[i];
    }
    return NULL;
}

player_t *player_add(const char *nick, conn_t *c) {
    // a free slot is a player with an empty nick (a real nick is never empty)
    player_t *const p = player_find("");

    if (p == NULL)
        return NULL;

    snprintf(p->nick, sizeof p->nick, "%s", nick);
    p->conn = c;
    p->room = NULL;
    c->player = p;
    return p;
}

void player_remove(player_t *p) {
    if (p->conn != NULL)
        p->conn->player = NULL;
    p->conn = NULL;
    p->room = NULL;
    p->reconnect_deadline_ms = 0;
    p->nick[0] = '\0';
}

int player_is_disconnected(const player_t *p) {
    return p->nick[0] != '\0' && p->conn == NULL;
}

void player_disconnect(player_t *p, int64_t deadline_ms) {
    if (p->conn != NULL)
        p->conn->player = NULL;
    p->conn = NULL;
    p->reconnect_deadline_ms = deadline_ms;
}

void player_reconnect(player_t *p, conn_t *c) {
    p->conn = c;
    p->reconnect_deadline_ms = 0;
    c->player = p;
}

player_t *player_find_expired(int64_t now_ms) {
    for (int i = 0; i < LIMIT_MAX_PLAYERS_TOTAL; i++) {
        player_t *const p = &g_players[i];
        if (player_is_disconnected(p) && now_ms >= p->reconnect_deadline_ms)
            return p;
    }
    return NULL;
}

int64_t player_next_deadline_ms(void) {
    int64_t next = 0;

    for (int i = 0; i < LIMIT_MAX_PLAYERS_TOTAL; i++) {
        const player_t *const p = &g_players[i];
        if (player_is_disconnected(p) && (next == 0 || p->reconnect_deadline_ms < next))
            next = p->reconnect_deadline_ms;
    }
    return next;
}
