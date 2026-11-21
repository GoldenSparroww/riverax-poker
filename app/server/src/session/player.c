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
    p->nick[0] = '\0';
}
