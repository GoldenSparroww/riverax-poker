#include <stdarg.h>
#include <stdio.h>
#include <string.h>

#include "session/session.h"
#include "config/config.h"
#include "helper/helper.h"
#include "log/log.h"
#include "net/msg.h"

#define MAX_INVALID_MSGS 3  // the third invalid msg in a row closes the connection

// Converts the numerical status index s into a bitmask where only the s-th bit has a value of 1.
#define STATE_BIT(s) (1u << (s))
// Bit mask of 1 for all valid states (1u << 4 -> 10000; 10000 - 1 = 01111)
#define ALL_STATES ((1u << ST_COUNT) - 1)

/* States of the session automaton (state_machine.puml), more come with the lobby and game. */
typedef enum {
    ST_CONNECTED,        // TCP connection without a logged-in player
    ST_LOBBY_WAITING,
    ST_COUNT             // 2 = number of states (a trick: the last item counts the ones above)
} sess_state_t;

static const char *const g_state_names[] = {
    [ST_CONNECTED] = "CONNECTED",
    [ST_LOBBY_WAITING] = "LOBBY_WAITING",
};

typedef struct player {
    sess_state_t state;            // never ST_CONNECTED, that is a connection without a player
    char nick[NICK_MAX_LEN + 1];   // "" = free slot
    conn_t *conn;
} player_t;

static player_t g_players[LIMIT_MAX_PLAYERS_TOTAL];

// TODO, to msg 
/* Description of one client msg: what it looks like and where it is allowed. */
typedef struct {
    const char *name;
    int argc;                               // exact number of arguments
    unsigned allowed;                       // STATE_BIT() mask of states where the msg is valid
    int (*handle)(conn_t *c, char **args);  // 0 if the msg was valid, else the result of reject()
} msg_def_t;

/* Returns the logged-in player with the nick, or NULL. */
static player_t *player_find(const char *nick) {
    for (int i = 0; i < LIMIT_MAX_PLAYERS_TOTAL; i++) {
        if (strcmp(g_players[i].nick, nick) == 0)
            return &g_players[i];
    }
    return NULL;
}

/* Returns a free player slot, or NULL. (by default static g_players contains "" items) */
static player_t *player_alloc(void) {
    return player_find("");
}

/* Current state of the connection in the session automaton. */
static sess_state_t conn_state(const conn_t *c) {
    return c->player != NULL ? c->player->state : ST_CONNECTED;
}

/* Queues "PKR;" + formatted msg for sending. */
#ifdef __GNUC__
__attribute__((format(printf, 2, 3)))
#endif
static void send_msg(conn_t *c, const char *fmt, ...) {
    char buf[NET_MAX_OUT_MSG];
    va_list ap;

    memcpy(buf, MSG_PREFIX, PREFIX_LEN);
    va_start(ap, fmt);
    const int n = vsnprintf(buf + PREFIX_LEN, sizeof buf - PREFIX_LEN, fmt, ap);
    va_end(ap);

    if (n < 0 || (size_t)n >= sizeof buf - PREFIX_LEN) {
        LOG_ERROR("conn #%d: outgoing msg too long, dropped", c->id);
        return;
    }
    net_to_send_buf(c, buf);
}

/*
 * Sends ErrorMsg and counts the invalid msg. The third one in a row closes the connection
 * after the ErrorMsg is sent. Returns -1, so handlers can write "return reject(...)".
 */
static int reject(conn_t *c, int code, const char *text) {
    c->invalid_count++;
    LOG_INFO(
        "conn #%d: invalid msg in %s (%d/%d): %s",
        c->id, g_state_names[conn_state(c)], c->invalid_count, MAX_INVALID_MSGS, text
    );
    send_msg(c, "ErrorMsg;%d;%s", code, text);
    if (c->invalid_count >= MAX_INVALID_MSGS)
        net_set_preclosing_flag(c, "too many invalid msgs");
    return -1;
}

static int handle_pong(conn_t *c, char **args) {
    (void)c;
    (void)args;
    return 0;
}

static int handle_nickname(conn_t *c, char **args) {
    const char *const nick = args[0];

    if (!msg_is_valid_nick(nick))
        return reject(c, 3, "invalid nickname");
    if (player_find(nick) != NULL)
        return reject(c, 3, "nickname taken");

    player_t *const p = player_alloc();
    if (p == NULL) {
        // cannot happen now: there are more player slots than connections
        LOG_ERROR("no free player slot");
        return reject(c, 5, "server is full");
    }

    snprintf(p->nick, sizeof p->nick, "%s", nick);
    p->state = ST_LOBBY_WAITING;
    p->conn = c;
    c->player = p;
    LOG_INFO("conn #%d: logged in as '%s'", c->id, p->nick);
    send_msg(c, "NicknameOkMsg");
    return 0;
}

// TODO, to msg and rename 
static const msg_def_t g_msg_defs[] = {
    { "PongMsg",     0, ALL_STATES,              handle_pong },
    { "NicknameMsg", 1, STATE_BIT(ST_CONNECTED), handle_nickname },
};

// TODO, to msg and rename 
/* Returns the description of the msg with the name, or NULL if the name is unknown. */
static const msg_def_t *find_msg_def(const char *name) {
    for (size_t i = 0; i < sizeof g_msg_defs / sizeof g_msg_defs[0]; i++) {
        if (strcmp(g_msg_defs[i].name, name) == 0)
            return &g_msg_defs[i];
    }
    return NULL;
}

void session_on_msg(conn_t *c, char *msg) {
    char *fields[MSG_MAX_FIELDS];

    LOG_DEBUG("conn #%d: received '%s'", c->id, msg);

    // checks in the order: name -> number of args -> state (ErrorMsg 2 only for a well-formed msg)
    const int n = msg_split(msg + PREFIX_LEN, fields, MSG_MAX_FIELDS);
    const msg_def_t *const def = n < 0 ? NULL : find_msg_def(fields[0]);

    if (def == NULL || n - 1 != def->argc) {
        reject(c, 1, "invalid message format");
        return;
    }
    if ((def->allowed & STATE_BIT(conn_state(c))) == 0) {
        reject(c, 2, "message not allowed in this state");
        return;
    }
    if (def->handle(c, fields + 1) != 0) // fields[1] -> msg's args
        return;

    // only valid msgs count as activity (protocol.md, section 7)
    c->last_activity_ms = time_now_ms();
    // Every valid msg resets the coutner, excluding ping, it would hide a client sending garbage
    if (def->handle != handle_pong)
        c->invalid_count = 0;
}

void session_on_close(conn_t *c) {
    player_t *const p = c->player;

    if (p == NULL)
        return;

    // outside a game the session ends with the connection (protocol.md, section 7)
    LOG_INFO("player '%s' logged out", p->nick);
    p->nick[0] = '\0';
    p->conn = NULL;
    c->player = NULL;
}
