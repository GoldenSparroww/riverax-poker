#include <stdarg.h>
#include <stdio.h>
#include <string.h>

#include "session/session.h"
#include "helper/helper.h"
#include "log/log.h"
#include "net/msg.h"
#include "game/game.h"
#include "game/handlers.h"
#include "lobby/handlers.h"
#include "lobby/lobby.h"
#include "session/handlers.h"
#include "session/player.h"

#define MAX_INVALID_MSGS 3  // the third invalid msg in a row closes the connection

// Converts the numerical status index s into a bitmask where only the s-th bit has a value of 1.
#define STATE_BIT(s) (1u << (s))
// Bit mask of 1 for all valid states (1u << 4 -> 10000; 10000 - 1 = 01111)
#define ALL_STATES ((1u << ST_COUNT) - 1)
// all sub-states of IN_GAME
#define IN_GAME_STATES ( \
    STATE_BIT(ST_HAND_WAITING) | STATE_BIT(ST_HAND_DECISION) | STATE_BIT(ST_HAND_FOLDED) | \
    STATE_BIT(ST_HAND_FINISH) | STATE_BIT(ST_GAME_LOST) | STATE_BIT(ST_GAME_WON) \
)

static int g_reconnect_timeout_s = DEFAULT_RECONNECT_TIMEOUT;

static const char *const g_state_names[] = {
    [ST_CONNECTED] = "CONNECTED",
    [ST_LOBBY_WAITING] = "LOBBY_WAITING",
    [ST_LOBBY_READY] = "LOBBY_READY",
    [ST_HAND_WAITING] = "HAND_WAITING",
    [ST_HAND_DECISION] = "HAND_DECISION",
    [ST_HAND_FOLDED] = "HAND_FOLDED",
    [ST_HAND_FINISH] = "HAND_FINISH",
    [ST_GAME_LOST] = "GAME_LOST",
    [ST_GAME_WON] = "GAME_WON",
};

/* Description of one client msg: what it looks like and where it is allowed. */
typedef struct {
    const char *name;
    int min_args;                           // number of arguments, min_args == max_args unless
    int max_args;                           // an argument is optional (ActionMsg)
    unsigned allowed;                       // STATE_BIT() mask of states where the msg is valid
    int (*handle)(conn_t *c, char **args);  // 0 if the msg was valid, else session_reject();
                                            // args end with NULL (like argv)
} msg_def_t;

/*
 * All msgs from the client (protocol.md, section 3). The state mask is a coarse check,
 * finer conditions (e.g. JoinMsg only without a room) are checked by the handler.
 */
static const msg_def_t g_msg_defs[] = {
    // session (session/handlers.c)
    { MSG_PONG,         0, 0, ALL_STATES,                   session_handle_pong },
    { MSG_NICKNAME,     1, 1, STATE_BIT(ST_CONNECTED),      session_handle_nickname },
    { MSG_RECONNECT,    1, 1, STATE_BIT(ST_CONNECTED),      session_handle_reconnect },
    { MSG_CORRECT_QUIT, 0, 0, STATE_BIT(ST_LOBBY_WAITING),  session_handle_correct_quit },
    // lobby (lobby/handlers.c)
    { MSG_ROOMS,        0, 0, STATE_BIT(ST_LOBBY_WAITING),  lobby_handle_rooms_list },
    { MSG_JOIN,         1, 1, STATE_BIT(ST_LOBBY_WAITING),  lobby_handle_join },
    { MSG_LEAVE,        0, 0, STATE_BIT(ST_LOBBY_WAITING),  lobby_handle_leave },
    { MSG_READY,        0, 0, STATE_BIT(ST_LOBBY_WAITING),  lobby_handle_ready },
    { MSG_READY_CANCEL, 0, 0, STATE_BIT(ST_LOBBY_READY),    lobby_handle_ready_cancel },
    // game (game/handlers.c)
    { MSG_ACTION,       1, 2, STATE_BIT(ST_HAND_DECISION),  game_handle_action },
    { MSG_FORCED_QUIT,  0, 0, IN_GAME_STATES,               game_handle_forced_quit },
};

/* Current state of the connection in the session automaton. */
static sess_state_t conn_state(const conn_t *c) {
    return c->player != NULL ? c->player->state : ST_CONNECTED;
}

void session_send(conn_t *c, const char *fmt, ...) {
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

/* Counts an invalid msg (already answered), the third one in a row closes the connection. */
static int count_invalid(conn_t *c, const char *text) {
    c->invalid_count++;
    LOG_INFO(
        "conn #%d: invalid msg in %s (%d/%d): %s",
        c->id, g_state_names[conn_state(c)], c->invalid_count, MAX_INVALID_MSGS, text
    );
    if (c->invalid_count >= MAX_INVALID_MSGS)
        net_set_preclosing_flag(c, "too many invalid msgs");
    return -1;
}

int session_reject(conn_t *c, int code, const char *text) {
    session_send(c, MSG_ERROR ";%d;%s", code, text);
    return count_invalid(c, text);
}

int session_reject_action(conn_t *c, const char *text) {
    session_send(c, MSG_ACTION_ERROR ";%s", text);
    return count_invalid(c, text);
}

/* Returns the description of the msg with the name, or NULL if the name is unknown. */
static const msg_def_t *find_msg_def(const char *name) {
    for (size_t i = 0; i < sizeof g_msg_defs / sizeof g_msg_defs[0]; i++) {
        if (strcmp(g_msg_defs[i].name, name) == 0)
            return &g_msg_defs[i];
    }
    return NULL;
}

void session_on_msg(conn_t *c, char *msg) {
    char *fields[MSG_MAX_FIELDS + 1];  // + NULL after the last field

    LOG_DEBUG("conn #%d: received '%s'", c->id, msg);

    // Is the message name defined?
    const int n = msg_split(msg + PREFIX_LEN, fields, MSG_MAX_FIELDS);
    if (n >= 0)
        fields[n] = NULL;
    const msg_def_t *const def = n < 0 ? NULL : find_msg_def(fields[0]);

    // are msg's args correct?
    if (def == NULL || n - 1 < def->min_args || n - 1 > def->max_args) {
        session_reject(c, ERR_FORMAT, ERR_TXT_FORMAT);
        return;
    }

    // is this msg's allowed in this state?
    if ((def->allowed & STATE_BIT(conn_state(c))) == 0) {
        session_reject(c, ERR_STATE, ERR_TXT_STATE);
        return;
    }

    if (def->handle(c, fields + 1) != 0) // fields[1] -> msg's args
        return;

    // only valid msgs count as activity (protocol.md, section 7)
    c->last_activity_ms = time_now_ms();
    // Every valid msg resets the coutner, excluding ping, it would hide a client sending garbage
    if (def->handle != session_handle_pong)
        c->invalid_count = 0;
}

void session_on_close(conn_t *c) {
    player_t *const p = c->player;

    if (p == NULL)
        return;

    // in a game the player becomes DISCONNECTED: keeps its seat and waits for ReconnectMsg
    if (p->room != NULL && p->room->status == ROOM_GAME) {
        player_disconnect(p, time_now_ms() + (int64_t)g_reconnect_timeout_s * 1000);
        LOG_INFO("player '%s' disconnected, waiting %d s to reconnect", p->nick, g_reconnect_timeout_s);
        game_player_disconnected(p);
        return;
    }

    // outside a game the session ends with the connection (protocol.md, section 7)
    room_t *const r = p->room;
    lobby_leave_room(p);
    if (r != NULL)
        lobby_broadcast_room_info(r);
    LOG_INFO("player '%s' logged out", p->nick);
    player_remove(p);
}

void session_init(const config_t *cfg) {
    g_reconnect_timeout_s = cfg->reconnect_timeout;
}

void session_on_tick(int64_t now_ms) {
    player_t *p;

    // DISCONNECTED players that did not come back in time leave the game and are logged out
    while ((p = player_find_expired(now_ms)) != NULL) {
        LOG_INFO("player '%s' did not reconnect in time", p->nick);
        game_remove_player(p);
        LOG_INFO("player '%s' logged out", p->nick);
        player_remove(p);
    }
    game_on_tick(now_ms);
}

int64_t session_next_deadline_ms(void) {
    const int64_t game = game_next_event_deadline_ms();
    const int64_t reconnect = player_next_deadline_ms();

    if (game == 0 || (reconnect != 0 && reconnect < game))
        return reconnect;
    return game;
}
