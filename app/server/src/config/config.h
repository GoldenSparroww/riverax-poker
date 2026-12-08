#ifndef CONFIG_H
#define CONFIG_H

#include <arpa/inet.h>

// Constants for .h declarations
#define MAX_ROOMS 8
#define CONFIG_PATH_LEN 256
#define CONFIG_TEXT_IP_LEN INET_ADDRSTRLEN  // IPv4 4B VS. text IPv4 is 15 + \0 = 16B = INET_ADDRSTRLEN

// Constants for setting configuration
// Limits
#define BUY_IN_BB 100  // buy_in is always the maximum, i.e. BUY_IN_BB * bb
#define MIN_ROOM_PLAYERS 2
#define MAX_ROOM_PLAYERS 9
#define MIN_SB 1
#define MAX_SB 500
#define MIN_BB 2
#define MAX_BB 1000
#define LIMIT_CONFIG_F_ROOM_LINE 256
#define LIMIT_MAX_PLAYERS_TOTAL 1024
#define LIMIT_GENERAL_TIMEOUT 3600
// Defaults
#define DEFAULT_IP4 "0.0.0.0"
#define DEFAULT_PORT 10000
#define DEFAULT_MAX_PLAYERS_TOTAL (MAX_ROOMS * MAX_ROOM_PLAYERS)
#define DEFAULT_PING_INTERVAL 5
#define DEFAULT_SILENCE_TIMEOUT 15
#define DEFAULT_TURN_TIMEOUT 30
#define DEFAULT_RECONNECT_TIMEOUT 60
#define DEFAULT_HAND_PAUSE 3

// Configuration of one room
typedef struct {
    int buy_in;
    int max_players;
    int sb;
    int bb;
} room_cfg_t;

static const room_cfg_t DEFAULT_ROOMS[] = {
    {1000, 2, 5, 10},
    {1000, 4, 5, 10},
    {2000, 6, 10, 20},
    {5000, 4, 25, 50},
    {10000, 9, 50, 100},
};

// General server config struct
typedef struct {
    char ip4[CONFIG_TEXT_IP_LEN]; // Where the server listens on
    int port;
    
    int max_players_total;  // player limit of the whole server

    room_cfg_t rooms[MAX_ROOMS];
    int room_count;
    char rooms_file[CONFIG_PATH_LEN]; // empty = built-in default set

    char log_file[CONFIG_PATH_LEN];   // empty = console only

    int ping_interval;     // how often the server sends PingMsg
    int silence_timeout;   // silence longer than this = connection lost
    int turn_timeout;      // time limit per turn
    int reconnect_timeout; // how long to wait for a returning player
    int hand_pause;        // pause between hands

    unsigned int seed;     // shuffle seed (only if seed_set)
    int seed_set;

    int check_only;        // --check-config: validate the configuration and exit

    // test modes of the engine (pytest, debug module), they print the result and exit
    const char *debug_eval_hand; // --debug-eval-hand CARDS: evaluates 5-7 cards, NULL = off
    int debug_print_deck;        // --debug-print-deck: prints one shuffled deck
} config_t;

typedef enum {
    CONFIG_OK,
    CONFIG_HELP,  // --help (successful exit)
    CONFIG_ERROR 
} config_result_t;

/* Default rooms, used when --rooms-file is not given. */
void config_set_defaults(config_t *cfg);

/* Loads rooms from a file into cfg. Blank lines and lines starting with '#' are skipped. */
int config_load_rooms_file(config_t *cfg, const char *path);

/* Checks the room against the game rules. Returns NULL if OK, else an error description. */
const char *config_rooms_validate(const room_cfg_t *room);

/* Logs the effective configuration (including rooms). */
void config_log(const config_t *cfg);

#endif /* CONFIG_H */
