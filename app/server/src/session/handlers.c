#include "session/handlers.h"
#include "game/game.h"
#include "lobby/lobby.h"
#include "log/log.h"
#include "net/msg.h"
#include "session/player.h"
#include "session/session.h"

int session_handle_pong(conn_t *c, char **args) {
    (void)c;
    (void)args;
    return 0;
}

int session_handle_nickname(conn_t *c, char **args) {
    const char *const nick = args[0];

    if (!msg_is_valid_nick(nick))
        return session_reject(c, ERR_NICK, ERR_TXT_NICK_INVALID);
    if (player_find(nick) != NULL)
        return session_reject(c, ERR_NICK, ERR_TXT_NICK_TAKEN);

    player_t *const p = player_add(nick, c);
    if (p == NULL) {
        // cannot happen now: there are more player slots than connections
        LOG_ERROR("no free player slot");
        return session_reject(c, ERR_SERVER_FULL, ERR_TXT_SERVER_FULL);
    }

    p->state = ST_LOBBY_WAITING;
    LOG_INFO("conn #%d: logged in as '%s'", c->id, p->nick);
    session_send(c, "NicknameOkMsg");
    return 0;
}

int session_handle_reconnect(conn_t *c, char **args) {
    const char *const nick = args[0];
    // an invalid nick cannot belong to any player (and "" would match a free slot)
    player_t *const p = msg_is_valid_nick(nick) ? player_find(nick) : NULL;

    if (p == NULL || !player_is_disconnected(p))
        return session_reject(c, ERR_RECONNECT, ERR_TXT_RECONNECT);

    player_reconnect(p, c);
    LOG_INFO("conn #%d: player '%s' reconnected", c->id, p->nick);
    game_player_reconnected(p);
    return 0;
}

int session_handle_correct_quit(conn_t *c, char **args) {
    (void)args;
    room_t *const r = c->player->room;
    lobby_leave_room(c->player);
    if (r != NULL)
        lobby_broadcast_room_info(r);
    session_send(c, "AckMsg");
    // the player is removed when the connection closes (session_on_close)
    net_set_preclosing_flag(c, "correct quit");
    return 0;
}
