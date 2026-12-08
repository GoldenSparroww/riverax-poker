#include <stdlib.h>
#include <limits.h>
#include <string.h>
#include <stdio.h>
#include <stdint.h>

#include "config/config.h"
#include "arg/arg.h"
#include "log/log.h"
#include "helper/helper.h"

/*
 * Returns the arg value as char* (argv[*i+1]), or NULL if it is missing.
 * On success advances *i past the consumed value.
 */
static const char *arg_get_str_value(int argc, char **argv, int *i) {
    if (*i + 1 >= argc) {
        LOG_ERROR("option '%s' needs a value", argv[*i]);
        return NULL;
    }
    (*i)++;
    return argv[*i];
}

/* Reads an integer option value and places into *out parameter. Returns 0 on success. */
static int arg_get_int_value(int argc, char **argv, int *i, long min, long max, int *out) {
    const char *const name = argv[*i];
    const char *const value = arg_get_str_value(argc, argv, i);
    long v;

    if (value == NULL)
        return -1;
    if (parse_number_range(value, min, max, &v) != 0) {
        LOG_ERROR(
            "invalid value '%s' for %s (expected number %ld..%ld)",
            value, name, min, max
        );
        return -1;
    }
    *out = (int)v;
    return 0;
}

static int arg_copy(char *dst, size_t size, const char *name, const char *value) {
    if (strlen(value) >= size) {
        LOG_ERROR("value of %s is too long", name);
        return -1;
    }
    strcpy(dst, value);
    return 0;
}

config_result_t arg_set_config(config_t *cfg, int argc, char **argv) {
    int rooms_from_file = 0;

    config_set_defaults(cfg);

    for (int i = 1; i < argc; i++) {
        const char *arg = argv[i];
        const char *value;

        if (strcmp(arg, "--help") == 0 || strcmp(arg, "-h") == 0) {
            return CONFIG_HELP;
        } else if (strcmp(arg, "--check-config") == 0) {
            cfg->check_only = 1;
        } else if (strcmp(arg, "--debug-eval-hand") == 0) {
            if ((cfg->debug_eval_hand = arg_get_str_value(argc, argv, &i)) == NULL)
                return CONFIG_ERROR;
        } else if (strcmp(arg, "--debug-print-deck") == 0) {
            cfg->debug_print_deck = 1;
        } else if (strcmp(arg, "--ip4") == 0) {
            struct in_addr tmp;
            if ((value = arg_get_str_value(argc, argv, &i)) == NULL)
                return CONFIG_ERROR;
            if (inet_pton(AF_INET, value, &tmp) != 1) {
                LOG_ERROR("invalid IPv4 address '%s'", value);
                return CONFIG_ERROR;
            }
            if (arg_copy(cfg->ip4, sizeof cfg->ip4, arg, value) != 0)
                return CONFIG_ERROR;
        } else if (strcmp(arg, "--port") == 0) {
            if (arg_get_int_value(argc, argv, &i, 1, UINT16_MAX, &cfg->port) != 0)
                return CONFIG_ERROR;
        } else if (strcmp(arg, "--max-players") == 0) {
            if (arg_get_int_value(argc, argv, &i, 1, LIMIT_MAX_PLAYERS_TOTAL, &cfg->max_players_total) != 0)
                return CONFIG_ERROR;
        } else if (strcmp(arg, "--rooms-file") == 0) {
            if ((value = arg_get_str_value(argc, argv, &i)) == NULL)
                return CONFIG_ERROR;
            if (arg_copy(cfg->rooms_file, sizeof cfg->rooms_file, arg, value) != 0)
                return CONFIG_ERROR;
            rooms_from_file = 1;
        } else if (strcmp(arg, "--log-file") == 0) {
            if ((value = arg_get_str_value(argc, argv, &i)) == NULL)
                return CONFIG_ERROR;
            if (arg_copy(cfg->log_file, sizeof cfg->log_file, arg, value) != 0)
                return CONFIG_ERROR;
        } else if (strcmp(arg, "--ping-interval") == 0) {
            if (arg_get_int_value(argc, argv, &i, 1, LIMIT_GENERAL_TIMEOUT, &cfg->ping_interval) != 0)
                return CONFIG_ERROR;
        } else if (strcmp(arg, "--silence-timeout") == 0) {
            if (arg_get_int_value(argc, argv, &i, 1, LIMIT_GENERAL_TIMEOUT, &cfg->silence_timeout) != 0)
                return CONFIG_ERROR;
        } else if (strcmp(arg, "--turn-timeout") == 0) {
            if (arg_get_int_value(argc, argv, &i, 1, LIMIT_GENERAL_TIMEOUT, &cfg->turn_timeout) != 0)
                return CONFIG_ERROR;
        } else if (strcmp(arg, "--reconnect-timeout") == 0) {
            if (arg_get_int_value(argc, argv, &i, 1, LIMIT_GENERAL_TIMEOUT, &cfg->reconnect_timeout) != 0)
                return CONFIG_ERROR;
        } else if (strcmp(arg, "--hand-pause") == 0) {
            if (arg_get_int_value(argc, argv, &i, 0, LIMIT_GENERAL_TIMEOUT, &cfg->hand_pause) != 0)
                return CONFIG_ERROR;
        } else if (strcmp(arg, "--seed") == 0) {
            int seed;
            if (arg_get_int_value(argc, argv, &i, 0, INT_MAX, &seed) != 0)
                return CONFIG_ERROR;
            cfg->seed = (unsigned int)seed;
            cfg->seed_set = 1;
        } else {
            LOG_ERROR("unknown argument '%s'", arg);
            return CONFIG_ERROR;
        }
    }

    if (cfg->silence_timeout <= cfg->ping_interval) {
        LOG_ERROR(
            "--silence-timeout (%d) must be greater than --ping-interval (%d)",
            cfg->silence_timeout, cfg->ping_interval
        );
        return CONFIG_ERROR;
    }

    if (rooms_from_file && config_load_rooms_file(cfg, cfg->rooms_file) != 0)
        return CONFIG_ERROR;

    return CONFIG_OK;
}

void config_print_usage(const char *prog) {
    printf(
        "Usage: %s [options]\n"
        "\n"
        "Options:\n"
        "  --ip4 ADDR                IPv4 address to listen on (default %s)\n"
        "  --port N                  TCP port (default %d)\n"
        "  --max-players N           total player limit of the server (default %d)\n"
        "  --rooms-file FILE         rooms definition, one room per line:\n"
        "                            'buy_in max_players sb bb'\n"
        "  --log-file FILE           also append the log to FILE\n"
        "  --ping-interval S         seconds between pings (default %d)\n"
        "  --silence-timeout S       seconds of silence = connection lost (default %d)\n"
        "  --turn-timeout S          seconds per turn (default %d)\n"
        "  --reconnect-timeout S     seconds to wait for a returning player (default %d)\n"
        "  --hand-pause S            pause between hands (default %d)\n"
        "  --seed N                  deterministic shuffling (for tests)\n"
        "  --check-config            validate the configuration and exit\n"
        "  --debug-eval-hand CARDS   evaluate 5-7 cards, e.g. AS,KS,QS,JS,TS (for tests)\n"
        "  --debug-print-deck        print one shuffled deck, see --seed (for tests)\n"
        "  --help                    show this help\n",
        prog,
        DEFAULT_IP4,
        DEFAULT_PORT,
        DEFAULT_MAX_PLAYERS_TOTAL,
        DEFAULT_PING_INTERVAL,
        DEFAULT_SILENCE_TIMEOUT,
        DEFAULT_TURN_TIMEOUT,
        DEFAULT_RECONNECT_TIMEOUT,
        DEFAULT_HAND_PAUSE
    );
}
