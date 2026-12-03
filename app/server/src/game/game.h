/*
 * game.h - one game in a room: hands, betting rounds, showdown, game end and timers.
 * The game msgs from the client are in game/handlers.h.
 */

#ifndef GAME_H
#define GAME_H

#include <stdint.h>

#include "config/config.h"
#include "engine/cards.h"
#include "engine/deck.h"
#include "net/msg.h"

#define HOLE_CARDS 2   // own cards of a player
#define BOARD_CARDS 5  // flop 3 + turn 1 + river 1

struct player;  // defined by the session layer
struct room;    // defined by the lobby module

/* Status of a seat in the hand (protocol type "stav"; DISC = seated player without a connection). */
typedef enum {
    SEAT_ACTIVE,  // in the hand, can act
    SEAT_FOLDED,  // folded, its chips stay in the pot
    SEAT_ALLIN,   // no chips left, does not act, still plays for the pots
    SEAT_OUT      // busted or left the game, not dealt any more
} seat_status_t;

typedef struct {
    struct player *player;        // NULL = the player left the game
    char nick[NICK_MAX_LEN + 1];  // kept after the player left (logs, msgs)
    seat_status_t status;
    int stack;                    // chips in front of the player
    int bet;                      // chips put in during the current betting round
    int total;                    // chips put in during the whole hand (for the pots)
    int acted;                    // acted since the last full raise, may not raise again
    card_t hole[HOLE_CARDS];
} seat_t;

typedef enum {
    STREET_PREFLOP,
    STREET_FLOP,
    STREET_TURN,
    STREET_RIVER
} street_t;

typedef enum {
    PHASE_BETTING,  // a hand is running
    PHASE_PAUSE     // after HandEndMsg, waiting for NewHandMsg or GameEndMsg
} game_phase_t;

typedef struct {
    seat_t seats[MAX_ROOM_PLAYERS];  // in the order of joining, seats never move
    int seat_count;
    int dealer;                      // seat of the dealer
    int turn;                        // seat on turn, -1 = nobody
    street_t street;
    game_phase_t phase;
    deck_t deck;
    card_t board[BOARD_CARDS];
    int board_count;
    int high_bet;                    // highest bet in the current betting round
    int last_raise;                  // size of the last full raise (at least the big blind)
    int64_t deadline_ms;             // end of the turn or of the pause, 0 = no timer
} game_t;

typedef enum {
    ACT_FOLD,
    ACT_CHECK,
    ACT_CALL,
    ACT_RAISE,
    ACT_COUNT
} action_t;

/* Converts the protocol name of an action. Returns 0 on success, -1 if s is not an action. */
int action_from_str(const char *s, action_t *out);

/* Stores the timers of the game (turn timeout, pause between hands). */
void game_init(const config_t *cfg);

/* Starts a game with all players of the room (they are all ready): GameStartMsg, blinds. */
void game_start(struct room *r);

/* Protocol name of the action ("FOLD", ...). */
const char *game_action_name(action_t a);

/*
 * Checks the action of the player on turn. Returns NULL if it is valid, else the text for
 * ActionErrorMsg (the player stays on turn). amount is used only for ACT_RAISE.
 */
const char *game_action_check(const struct player *p, action_t a, int amount);

/* Performs a valid action of the player on turn and continues the hand. */
void game_action(struct player *p, action_t a, int amount);

/*
 * Removes the player from the running game: its cards are folded, its chips in the pot stay
 * and the rest of its stack is lost. The others get PlayerRemovedMsg.
 */
void game_remove_player(struct player *p);

/*
 * The player lost its connection (DISCONNECTED, it keeps its seat and plays on): the others
 * get DisconnectMsg. If it is on turn, the turn timer stops, the game waits for it.
 */
void game_player_disconnected(struct player *p);

/*
 * The DISCONNECTED player is back (already bound to the new connection): StateMsg to it,
 * ReconnectedMsg to the others and, if it is on turn, YourTurnMsg with the full turn timer.
 */
void game_player_reconnected(struct player *p);

/* Handles the expired timers of all games (auto check / fold, end of the pause). */
void game_on_tick(int64_t now_ms);

/* The nearest timer of all games (monotonic ms), 0 if no game has a timer. */
int64_t game_next_event_deadline_ms(void);

#endif /* GAME_H */
