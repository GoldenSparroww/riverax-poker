#include <string.h>

#include "game/handlers.h"
#include "game/game.h"
#include "net/msg.h"
#include "session/player.h"
#include "session/session.h"

int game_handle_action(conn_t *c, char **args) {
    action_t a;
    int amount = 0;

    // a known action and the amount present, only (and always) with RAISE
    if (action_from_str(args[0], &a) != 0)
        return session_reject(c, ERR_FORMAT, ERR_TXT_FORMAT);
    if ((args[1] != NULL) != (a == ACT_RAISE))
        return session_reject(c, ERR_FORMAT, ERR_TXT_FORMAT);
    if (a == ACT_RAISE && msg_parse_uint(args[1], &amount) != 0)
        return session_reject(c, ERR_FORMAT, ERR_TXT_FORMAT);

    const char *const error = game_action_check(c->player, a, amount);
    if (error != NULL)
        return session_reject_action(c, error);

    session_send(c, "AckMsg");
    game_action(c->player, a, amount);
    return 0;
}
