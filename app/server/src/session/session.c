#include <stdarg.h>
#include <stdio.h>
#include <string.h>

#include "session/session.h"
#include "helper/helper.h"
#include "log/log.h"
#include "net/msg.h"
#include "lobby/handlers.h"
#include "lobby/lobby.h"
#include "session/handlers.h"
#include "session/player.h"

#define MAX_INVALID_MSGS 3  // the third invalid msg in a row closes the connection

// Converts the numerical status index s into a bitmask where only the s-th bit has a value of 1.
#define STATE_BIT(s) (1u << (s))
// Bit mask of 1 for all valid states (1u << 4 -> 10000; 10000 - 1 = 01111)
#define ALL_STATES ((1u << ST_COUNT) - 1)

static const char *const g_state_names[] = {
    [ST_CONNECTED] = "CONNECTED",
    [ST_LOBBY_WAITING] = "LOBBY_WAITING",
    [ST_LOBBY_READY] = "LOBBY_READY",
};

/* Description of one client msg: what it looks like and where it is allowed. */
typedef struct {
    const char *name;
    int min_args;                           // number of arguments, min_args == max_args unless
    int max_args;                           // an argument is optional (ActionMsg)
    unsigned allowed;                       // STATE_BIT() mask of states where the msg is valid
    int (*handle)(conn_t *c, char **args);  // 0 if the msg was valid, else session_reject()
} msg_def_t;

/*
 * All msgs from the client (protocol.md, section 3). The state mask is a coarse check,
 * finer conditions (e.g. JoinMsg only without a room) are checked by the handler.
 */
static const msg_def_t g_msg_defs[] = {
    // session (session/handlers.c)
    { "PongMsg",        0, 0, ALL_STATES,                  session_handle_pong },
    { "NicknameMsg",    1, 1, STATE_BIT(ST_CONNECTED),     session_handle_nickname },
    { "CorrectQuitMsg", 0, 0, STATE_BIT(ST_LOBBY_WAITING), session_handle_correct_quit },
    // lobby (lobby/handlers.c)
    { "RoomsMsg",       0, 0, STATE_BIT(ST_LOBBY_WAITING), lobby_handle_rooms },
    { "JoinMsg",        1, 1, STATE_BIT(ST_LOBBY_WAITING), lobby_handle_join },
    { "LeaveMsg",       0, 0, STATE_BIT(ST_LOBBY_WAITING), lobby_handle_leave },
    { "ReadyMsg",       0, 0, STATE_BIT(ST_LOBBY_WAITING), lobby_handle_ready },
    { "ReadyCancelMsg", 0, 0, STATE_BIT(ST_LOBBY_READY),   lobby_handle_ready_cancel },
    // game (game/game.c, parts 6-8)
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

int session_reject(conn_t *c, int code, const char *text) {
    c->invalid_count++;
    LOG_INFO(
        "conn #%d: invalid msg in %s (%d/%d): %s",
        c->id, g_state_names[conn_state(c)], c->invalid_count, MAX_INVALID_MSGS, text
    );
    session_send(c, "ErrorMsg;%d;%s", code, text);
    if (c->invalid_count >= MAX_INVALID_MSGS)
        net_set_preclosing_flag(c, "too many invalid msgs");
    return -1;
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
    char *fields[MSG_MAX_FIELDS];

    LOG_DEBUG("conn #%d: received '%s'", c->id, msg);

    // checks in the order: name -> number of args -> state (ErrorMsg 2 only for a well-formed msg)
    const int n = msg_split(msg + PREFIX_LEN, fields, MSG_MAX_FIELDS);
    const msg_def_t *const def = n < 0 ? NULL : find_msg_def(fields[0]);

    if (def == NULL || n - 1 < def->min_args || n - 1 > def->max_args) {
        session_reject(c, ERR_FORMAT, ERR_TXT_FORMAT);
        return;
    }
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

    // outside a game the session ends with the connection (protocol.md, section 7)
    lobby_leave_room(p);
    LOG_INFO("player '%s' logged out", p->nick);
    player_remove(p);
}
