/*
 * handlers.h - handlers of the game msgs (actions of the player on turn).
 */

#ifndef GAME_HANDLERS_H
#define GAME_HANDLERS_H

#include "net/net.h"

/*
 * ActionMsg;action[;amount]: the move of the player on turn (HAND_DECISION). AckMsg, then
 * PlayerActionMsg to everyone. An invalid move gets ActionErrorMsg, the player stays on turn.
 */
int game_handle_action(conn_t *c, char **args);

/*
 * ForcedQuitMsg: leaves the running game (any IN_GAME sub-state), AckMsg. Its cards are
 * folded, its stack is lost, the others get PlayerRemovedMsg; the player is in LOBBY_WAITING
 * without a room.
 */
int game_handle_forced_quit(conn_t *c, char **args);

#endif /* GAME_HANDLERS_H */
