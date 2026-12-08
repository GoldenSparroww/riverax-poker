#include <ctype.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <arpa/inet.h>

#include "config/config.h"
#include "log/log.h"

int config_load_rooms_file(config_t *cfg, const char *path) {
    FILE *f = fopen(path, "r");
    char line[LIMIT_CONFIG_F_ROOM_LINE];
    
    
    if (f == NULL) {
        LOG_ERROR("cannot open rooms file '%s'", path);
        return -1;
    }
    
    int line_no = 0, rooms_cnt = 0;
    room_cfg_t rooms[MAX_ROOMS];
    while (fgets(line, sizeof line, f) != NULL) {
        line_no++;
        size_t len = strcspn(line, "\n");

        if (line[len] != '\n' && !feof(f)) {
            LOG_ERROR("%s:%d: line too long", path, line_no);
            fclose(f);
            return -1;
        }

        // skip blank and comment lines
        const char *p = line;
        while (isspace((unsigned char)*p)) p++;
        if (*p == '\0' || *p == '#') continue;

        int buy_in = 0, max_players = 0, sb = 0, bb = 0, used = 0;
        int filled = sscanf(p, "%d %d %d %d %n", &buy_in, &max_players, &sb, &bb, &used);
        if (filled != 4 || p[used] != '\0') {
            LOG_ERROR("%s:%d: expected 'buy_in max_players sb bb'", path, line_no);
            fclose(f);
            return -1;
        }

        room_cfg_t room = {buy_in, max_players, sb, bb};
        const char *err = config_rooms_validate(&room);
        if (err != NULL) {
            LOG_ERROR("%s:%d: %s", path, line_no, err);
            fclose(f);
            return -1;
        }

        if (rooms_cnt >= MAX_ROOMS) {
            LOG_ERROR("%s:%d: too many rooms (max %d)", path, line_no, MAX_ROOMS);
            fclose(f);
            return -1;
        }

        rooms[rooms_cnt++] = room;
    }
    fclose(f);

    if (rooms_cnt == 0) {
        LOG_ERROR("rooms file '%s' contains no rooms", path);
        return -1;
    }
    
    cfg->room_count = rooms_cnt;
    for (int i = 0; i < rooms_cnt; i++) {
        cfg->rooms[i] = rooms[i];
    }

    return 0;
}

const char *config_rooms_validate(const room_cfg_t *room) {
    if (room->max_players < MIN_ROOM_PLAYERS || room->max_players > MAX_ROOM_PLAYERS)
        return "max_players out of range";
    if (room->sb < MIN_SB || room->sb > MAX_SB) return "sb out of range";
    if (room->bb < MIN_BB || room->bb > MAX_BB) return "bb out of range";
    if (room->sb >= room->bb) return "sb must be less than bb";
    if (room->buy_in != BUY_IN_BB * room->bb) return "buy_in must be BUY_IN_BB * bb";
    return NULL;
}

void config_set_defaults(config_t *cfg) {
    const size_t n = sizeof DEFAULT_ROOMS / sizeof DEFAULT_ROOMS[0];

    memset(cfg, 0, sizeof *cfg);
    snprintf(cfg->ip4, sizeof cfg->ip4, DEFAULT_IP4);
    cfg->port = DEFAULT_PORT;
    cfg->max_players_total = DEFAULT_MAX_PLAYERS_TOTAL;
    cfg->ping_interval = DEFAULT_PING_INTERVAL;
    cfg->silence_timeout = DEFAULT_SILENCE_TIMEOUT;
    cfg->turn_timeout = DEFAULT_TURN_TIMEOUT;
    cfg->reconnect_timeout = DEFAULT_RECONNECT_TIMEOUT;
    cfg->hand_pause = DEFAULT_HAND_PAUSE;

    memcpy(cfg->rooms, DEFAULT_ROOMS, sizeof DEFAULT_ROOMS);
    cfg->room_count = (int)n;
}

void config_log(const config_t *cfg) {
    LOG_INFO(
        "listen: %s:%d, player limit: %d",
         cfg->ip4, cfg->port, cfg->max_players_total
    );
    LOG_INFO(
        "timers: ping %d s, silence %d s, turn %d s, reconnect %d s, hand pause %d s",
        cfg->ping_interval, cfg->silence_timeout, cfg->turn_timeout,
        cfg->reconnect_timeout, cfg->hand_pause
    );

    LOG_INFO("shuffle seed: %u%s", cfg->seed, cfg->seed_set ? "" : " (random)");

    LOG_INFO(
        "rooms: %d (%s)", cfg->room_count,
        cfg->rooms_file[0] != '\0' ? cfg->rooms_file : "built-in defaults"
    );

    for (int i = 0; i < cfg->room_count; i++) {
        const room_cfg_t *r = &cfg->rooms[i];
        LOG_INFO(
            "room %d: buy_in=%d max_players=%d sb=%d bb=%d",
            i + 1, r->buy_in, r->max_players, r->sb, r->bb
        );
    }
}
