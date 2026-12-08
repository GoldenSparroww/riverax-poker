#include <stdarg.h>
#include <stdio.h>
#include <string.h>

#include "game/game.h"
#include "engine/hand.h"
#include "game/pot.h"
#include "helper/helper.h"
#include "lobby/lobby.h"
#include "log/log.h"
#include "session/player.h"
#include "session/session.h"
#include "net/msg.h"

// Macros for lenght of argument in messages
// for BoardMsg/GameStartMsg/NewHandMsg...
#define CARDS_LIST_LEN (BOARD_CARDS * CARD_STR_LEN)  
// for GameStartMsg/NewHandMsg (per seat at most "," + nick + ":" + uint (9 digits))
#define SEAT_LIST_LEN (MAX_ROOM_PLAYERS * (NICK_MAX_LEN + UINT_MAX_DIGITS + 2) + 1)
// for StateMsg (per seat at most "," + nick + ":" + stack + ":" + bet + ":" + "ACTIVE")
#define STATE_LIST_LEN (MAX_ROOM_PLAYERS * (NICK_MAX_LEN + 2 * UINT_MAX_DIGITS + 6 + 4) + 1)

static int g_turn_timeout_s = DEFAULT_TURN_TIMEOUT;
static int g_hand_pause_s = DEFAULT_HAND_PAUSE;

static const char *const g_action_names[] = {
    [ACT_FOLD] = "FOLD",
    [ACT_CHECK] = "CHECK",
    [ACT_CALL] = "CALL",
    [ACT_RAISE] = "RAISE",
};

// ===== FORWARD DECLARATIONS (to allow better functions readabilty/ordering) =====

static int seat_of(const game_t *g, const player_t *p);
static int pot_total(const game_t *g);
static void cards_to_list(const card_t *cards, int n, const char *sep, char *out);
static void put_chips(seat_t *s, int amount);
#ifdef __GNUC__
__attribute__((format(printf, 2, 3)))
#endif
static void broadcast(const game_t *g, const char *fmt, ...);
#ifdef __GNUC__
__attribute__((format(printf, 3, 4)))
#endif
static void broadcast_except(const game_t *g, int except, const char *fmt, ...);
static void give_turn(struct room *r, int seat);
static void advance(struct room *r, int from);
static void start_round(struct room *r, int from);
static void start_hand(struct room *r, const char *msg_name);
static void end_hand(struct room *r, int showdown);
static void end_pause(struct room *r);

// ===== SEATS =====

static int seat_is_not_out(const seat_t *s) {
    return s->status != SEAT_OUT;
}

static int seat_has_chips(const seat_t *s) {
    return s->stack > 0;
}

/* Seat predicate: is seat active? */
static int seat_is_active(const seat_t *s) {
    return s->status == SEAT_ACTIVE;
}

/* Still plays for the pot (did not fold, is not out). */
static int seat_is_in_hand(const seat_t *s) {
    return s->status == SEAT_ACTIVE || s->status == SEAT_ALLIN;
}

static int seat_count_pred(const game_t *g, int (*pred)(const seat_t *)) {
    int count = 0;

    for (int i = 0; i < g->seat_count; i++)
        count += pred(&g->seats[i]);
    return count;
}

/* The first seat after from (going around, from itself last) matching pred, -1 if none. */
static int seat_next_pred(const game_t *g, int from, int (*pred)(const seat_t *)) {
    for (int k = 1; k <= g->seat_count; k++) {
        const int i = (from + k) % g->seat_count;
        if (pred(&g->seats[i]))
            return i;
    }
    return -1;
}

/* Protocol "state" of the seat for StateMsg, DISC overrides the status of a seat in the hand. */
static const char *seat_state_to_str(const seat_t *s) {
    if (s->player != NULL && s->player->conn == NULL)
        return "DISC";
    switch (s->status) {
    case SEAT_ACTIVE:
        return "ACTIVE";
    case SEAT_FOLDED:
        return "FOLDED";
    case SEAT_ALLIN:
        return "ALLIN";
    case SEAT_OUT:
        break;
    }
    return "OUT";
}

// ===== PLAYER MANAGMENT =====

void game_remove_player(struct player *p) {
    struct room *const r = p->room;
    game_t *const g = &r->game;
    const int seat = seat_of(g, p);
    seat_t *const s = &g->seats[seat];
    const int was_on_turn = g->phase == PHASE_BETTING && g->turn == seat;

    LOG_INFO("room %d: '%s' removed from the game", r->id, s->nick);
    s->player = NULL;
    s->status = SEAT_OUT;  // its chips in the pot stay, it does not compete for them
    s->stack = 0;
    lobby_drop_player(p);

    if (r->player_count == 0) {
        // nobody is left to play or to watch
        LOG_INFO("room %d: game ended, all players left", r->id);
        *g = (game_t){ .turn = -1 };
        lobby_end_game(r);
        return;
    }

    broadcast(g, MSG_PLAYER_REMOVED ";%s", s->nick);
    if (g->phase != PHASE_BETTING)
        return;  // the pause ends with the game end if only one player has chips
    if (was_on_turn)
        advance(r, seat);
    else if (seat_count_pred(g, seat_is_in_hand) <= 1)
        end_hand(r, 0);
}

void game_player_disconnected(struct player *p) {
    struct room *const r = p->room;
    game_t *const g = &r->game;
    const int seat = seat_of(g, p);

    broadcast(g, MSG_DISCONNECT ";%s", p->nick);  // p has no connection, it gets nothing
    // the game waits for the player on turn: no auto move, the reconnect timeout decides
    if (g->phase == PHASE_BETTING && g->turn == seat)
        g->deadline_ms = 0;
}

void game_player_reconnected(struct player *p) {
    struct room *const r = p->room;
    game_t *const g = &r->game;
    const int seat = seat_of(g, p);
    const seat_t *const me = &g->seats[seat];
    const int pause = g->phase == PHASE_PAUSE;  // the pot is paid out, no bets until NewHandMsg

    char board[CARDS_LIST_LEN];
    cards_to_list(g->board, g->board_count, ",", board);

    char cards[CARDS_LIST_LEN] = "";
    if (me->status != SEAT_OUT)
        cards_to_list(me->hole, HOLE_CARDS, ",", cards);

    // e.g. ann:1940:60:ACTIVE,bob:1980:20:DISC
    char seats[STATE_LIST_LEN];
    size_t len = 0;
    seats[0] = '\0';
    for (int i = 0; i < g->seat_count; i++) {
        const seat_t *const s = &g->seats[i];
        len += (size_t)snprintf(
            seats + len, sizeof seats - len, "%s%s:%d:%d:%s",
            i > 0 ? "," : "", s->nick, s->stack, pause ? 0 : s->bet, seat_state_to_str(s)
        );
    }

    session_send(
        p->conn, MSG_STATE ";%d;%d;%d;%s;%s;%d;%s;%s;%s",
        r->id, r->cfg.sb, r->cfg.bb, g->seats[g->dealer].nick,
        g->turn >= 0 ? g->seats[g->turn].nick : "", pause ? 0 : pot_total(g), board, cards, seats
    );
    broadcast_except(g, seat, MSG_RECONNECTED ";%s", p->nick);

    // back on turn: a new YourTurnMsg to everyone with the full turn timer
    if (g->phase == PHASE_BETTING && g->turn == seat)
        give_turn(r, seat);
}

// ===== TIME AND EVENTS =====

void game_on_tick(int64_t now_ms) {
    for (int id = 1; id <= lobby_room_count(); id++) {
        struct room *const r = lobby_find_room(id);
        game_t *const g = &r->game;

        // If game not started OR game is waiting for player to recconect OR not yet deadline for next event
        if (r->status != ROOM_GAME || g->deadline_ms == 0 || now_ms < g->deadline_ms)
            continue;

        if (g->phase == PHASE_PAUSE) {
            end_pause(r);
        } else if (g->turn >= 0) {
            // turn timeout: check if possible, else fold
            seat_t *const s = &g->seats[g->turn];
            const action_t a = s->bet == g->high_bet ? ACT_CHECK : ACT_FOLD;
            LOG_INFO("room %d: '%s' turn timeout", r->id, s->nick);
            game_action(s->player, a, 0);
        }
    }
}

int64_t game_next_event_deadline_ms(void) {
    int64_t next = 0;

    for (int id = 1; id <= lobby_room_count(); id++) {
        const struct room *const r = lobby_find_room(id);
        const int64_t d = r->game.deadline_ms;

        if (r->status == ROOM_GAME && d != 0 && (next == 0 || d < next))
            next = d;
    }
    return next;
}

// ==== PUBLIC HELPERS =====

int action_from_str(const char *s, action_t *out) {
    for (int a = 0; a < ACT_COUNT; a++) {
        if (strcmp(s, game_action_name((action_t)a)) == 0) {
            *out = (action_t)a;
            return 0;
        }
    }
    return -1;
}

const char *game_action_name(action_t a) {
    return g_action_names[a];
}

// ===== LOCAL HELPERS =====

static int pot_total(const game_t *g) {
    int pot = 0;

    for (int i = 0; i < g->seat_count; i++)
        pot += g->seats[i].total;
    return pot;
}

/* Returns the seat index of the player. The player is always seated in its game. */
static int seat_of(const game_t *g, const player_t *p) {
    int i = 0;

    while (g->seats[i].player != p)
        i++;
    return i;
}

/* Sets state to seat_t */
static void set_player_state(seat_t *s, sess_state_t state) {
    if (s->player != NULL) s->player->state = state;
}

/* Writes n cards separated by sep ("" = glued) into out[CARDS_LIST_LEN]. */
static void cards_to_list(const card_t *cards, int n, const char *sep, char *out) {
    size_t len = 0;

    out[0] = '\0';
    for (int i = 0; i < n; i++) {
        char card[CARD_STR_LEN];
        card_to_str(cards[i], card);
        len += (size_t)snprintf(out + len, CARDS_LIST_LEN - len, "%s%s", i > 0 ? sep : "", card);
    }
}

/* Sends the msg to every connected player seated in the game except the seat (-1 = none). */
static void vbroadcast(const game_t *g, int except, const char *fmt, va_list ap) {
    char buf[NET_MAX_OUT_MSG];

    vsnprintf(buf, sizeof buf, fmt, ap);
    for (int i = 0; i < g->seat_count; i++) {
        const player_t *const p = g->seats[i].player;
        if (i != except && p != NULL && p->conn != NULL)
            session_send(p->conn, "%s", buf);
    }
}

/* Sends the msg to every player still seated in the game, the busted spectators included. */
#ifdef __GNUC__
__attribute__((format(printf, 2, 3)))
#endif
static void broadcast(const game_t *g, const char *fmt, ...) {
    va_list ap;

    va_start(ap, fmt);
    vbroadcast(g, -1, fmt, ap);
    va_end(ap);
}

/* Like broadcast(), but the player at the seat except does not get the msg. */
#ifdef __GNUC__
__attribute__((format(printf, 3, 4)))
#endif
static void broadcast_except(const game_t *g, int except, const char *fmt, ...) {
    va_list ap;

    va_start(ap, fmt);
    vbroadcast(g, except, fmt, ap);
    va_end(ap);
}

/* PlayerActionMsg of the seat to everyone, amount = the bet of the seat in this round. */
static void broadcast_action(const struct room *r, int seat, const char *action) {
    const game_t *const g = &r->game;
    const seat_t *const s = &g->seats[seat];
    const int pot = pot_total(g);

    LOG_INFO(
        "room %d: '%s' %s %d (stack %d, pot %d)", r->id, s->nick, action, s->bet, s->stack, pot
    );
    broadcast(g, MSG_PLAYER_ACTION ";%s;%s;%d;%d;%d", s->nick, action, s->bet, s->stack, pot);
}

// ===== PUBLIC PLAYER ACTION MANAGMENT =====

void game_action(struct player *p, action_t a, int amount) {
    struct room *const r = p->room;
    game_t *const g = &r->game;
    const int seat_idx = seat_of(g, p);
    seat_t *const s = &g->seats[seat_idx];

    switch (a) {
    case ACT_FOLD:
        s->status = SEAT_FOLDED;
        break;
    case ACT_CHECK:
        break;
    case ACT_CALL:
        put_chips(s, g->high_bet - s->bet);  // less than to call = all-in call
        break;
    case ACT_RAISE:
        // a full raise reopens the betting for everyone, a short all-in does not
        if (amount - g->high_bet >= g->last_raise) {
            g->last_raise = amount - g->high_bet;
            for (int i = 0; i < g->seat_count; i++)
                g->seats[i].acted = 0;
        }
        g->high_bet = amount;
        put_chips(s, amount - s->bet);
        break;
    case ACT_COUNT:
        return;
    }

    s->acted = 1;
    set_player_state(s, s->status == SEAT_FOLDED ? ST_HAND_FOLDED : ST_HAND_WAITING);
    broadcast_action(r, seat_idx, game_action_name(a));
    advance(r, seat_idx);
}

const char *game_action_check(const struct player *p, action_t a, int amount) {
    const game_t *const g = &p->room->game;
    const seat_t *const s = &g->seats[seat_of(g, p)];
    const int to_call = g->high_bet - s->bet;
    const int all_in = s->bet + s->stack;  // the biggest possible bet of the seat

    switch (a) {
    case ACT_FOLD:
        return NULL;
    case ACT_CHECK:
        return to_call > 0 ? "cannot check when there is a bet to call" : NULL;
    case ACT_CALL:
        return to_call == 0 ? "nothing to call" : NULL;
    case ACT_RAISE:
        if (amount > all_in)
            return "raise is bigger than your stack";
        // below the minimum only as all-in, and it must still be more than the current bet
        if (amount <= g->high_bet || (amount < g->high_bet + g->last_raise && amount != all_in))
            return "raise is below the minimum";
        if (s->acted)
            return "raise not allowed (a short all-in did not reopen the betting)";
        return NULL;
    case ACT_COUNT:
        break;
    }
    return "unknown action";
}

// ===== CHIPS MANAGMENT =====

/* 
 * Moves chips from the stack to the bet, at most the whole stack (then the seat is all-in
 * or player does not have enough 
 */
static void put_chips(seat_t *s, int amount) {
    if (amount > s->stack) amount = s->stack;

    s->stack -= amount;
    s->bet += amount;
    s->total += amount;

    if (s->stack == 0) s->status = SEAT_ALLIN;
}

// ===== ACTING HELPERS =====

/* 
 * Two possible situations for non-zero result:
 * 1. player is active and did not play this turn at all
 * 2. acted, but still has to call the higher bet
 */
static int needs_to_act(const game_t *g, const seat_t *s) {
    return s->status == SEAT_ACTIVE && (!s->acted || s->bet < g->high_bet);
}

/* The first seat after from that has to act in this round, -1 if the round is over. */
static int next_to_act(const game_t *g, int from) {
    for (int k = 1; k <= g->seat_count; k++) {
        const int i = (from + k) % g->seat_count;
        if (needs_to_act(g, &g->seats[i]))
            return i;
    }
    return -1;
}

static void give_turn(struct room *r, int seat) {
    game_t *const g = &r->game;
    seat_t *const s = &g->seats[seat];

    g->turn = seat;
    // a DISCONNECTED player has no turn timer, the game waits for it (or its reconnect timeout)
    g->deadline_ms = s->player->conn != NULL ? time_now_ms() + (int64_t)g_turn_timeout_s * 1000 : 0;
    set_player_state(s, ST_HAND_DECISION);
    broadcast(
        g, MSG_YOUR_TURN ";%s;%d;%d;%d",
        s->nick, g->high_bet - s->bet, g->high_bet + g->last_raise, g_turn_timeout_s
    );
}

// ===== HAND/ROUND MANAGEMENT =====

/* GameEndMsg + GameEndedMsg, everyone goes back to the lobby without a room. */
static void end_game(struct room *r) {
    game_t *const g = &r->game;
    const int winner = seat_next_pred(g, g->seat_count - 1, seat_has_chips);  // the only seat with chips

    for (int i = 0; i < g->seat_count; i++)
        set_player_state(&g->seats[i], i == winner ? ST_GAME_WON : ST_GAME_LOST);

    if (winner >= 0) {
        LOG_INFO("room %d: game ended, winner '%s'", r->id, g->seats[winner].nick);
        broadcast(g, MSG_GAME_END ";%s", g->seats[winner].nick);
    }
    broadcast(g, MSG_GAME_ENDED);

    *g = (game_t){ .turn = -1 };
    lobby_end_game(r);
}

/* After the pause: the busted seats are out (BustedMsg), then a new hand or the game end. */
static void end_pause(struct room *r) {
    game_t *const g = &r->game;

    g->deadline_ms = 0;
    if (seat_count_pred(g, seat_has_chips) < 2) {
        end_game(r);
        return;
    }

    for (int i = 0; i < g->seat_count; i++) {
        seat_t *const s = &g->seats[i];

        if (s->status == SEAT_OUT || s->stack > 0) continue;

        // A player who has been eliminated and disconnected gets “OUT” 
        // and will be set “GAME_LOST,” but without “BustedMsg”
        s->status = SEAT_OUT;
        LOG_INFO("room %d: '%s' busted", r->id, s->nick);
        if (s->player != NULL) {
            s->player->state = ST_GAME_LOST;
            if (s->player->conn != NULL)  // a DISCONNECTED one learns it from StateMsg (OUT)
                session_send(s->player->conn, MSG_BUSTED);
        }
    }

    g->dealer = seat_next_pred(g, g->dealer, seat_is_not_out);
    start_hand(r, MSG_NEW_HAND);
}

/* Ends the hand: pays the pots, HandEndMsg, then the pause before the next hand. */
static void end_hand(struct room *r, int showdown) {
    game_t *const g = &r->game;
    int score[MAX_ROOM_PLAYERS];
    int total[MAX_ROOM_PLAYERS];
    int won[MAX_ROOM_PLAYERS];
    
    for (int i = 0; i < g->seat_count; i++) {
        const seat_t *const s = &g->seats[i];

        total[i] = s->total;
        score[i] = -1;
        if (!seat_is_in_hand(s))
            continue;

        score[i] = 0;  // without a showdown only one seat is left, it needs no score
        if (showdown) {
            card_t cards[HOLE_CARDS + BOARD_CARDS];
            memcpy(cards, s->hole, sizeof s->hole);
            memcpy(cards + HOLE_CARDS, g->board, sizeof g->board);
            score[i] = hand_score(cards, HOLE_CARDS + BOARD_CARDS);
        }
    }

    pot_split(g->seat_count, total, score, g->dealer, won);

    char wins[SEAT_LIST_LEN];
    char shown[MAX_ROOM_PLAYERS * (NICK_MAX_LEN + 2 * HOLE_CARDS + 2) + 1];
    size_t wins_len = 0;
    size_t shown_len = 0;

    // list of wins (e.g. ann:300,bob:400)
    wins[0] = '\0';
    // list of shown cards in showdown (e.g. ann:6S4C,bob:5HQD)
    shown[0] = '\0';
    for (int i = 0; i < g->seat_count; i++) {
        seat_t *const s = &g->seats[i];

        s->stack += won[i];
        if (won[i] > 0) {
            wins_len += (size_t)snprintf(
                wins + wins_len, sizeof wins - wins_len, "%s%s:%d",
                wins_len > 0 ? "," : "", s->nick, won[i]
            );
        }
        if (showdown && seat_is_in_hand(s)) {
            char cards[CARDS_LIST_LEN];
            cards_to_list(s->hole, HOLE_CARDS, "", cards);
            shown_len += (size_t)snprintf(
                shown + shown_len, sizeof shown - shown_len, "%s%s:%s",
                shown_len > 0 ? "," : "", s->nick, cards
            );
            LOG_INFO(
                "room %d: '%s' shows %s (%s)",
                r->id, s->nick, cards, hand_category_to_str(hand_category_from_score(score[i]))
            );
        }
        if (s->player != NULL && s->player->state != ST_GAME_LOST)
            s->player->state = ST_HAND_FINISH;
    }

    LOG_INFO("room %d: hand ended, won: %s", r->id, wins);
    broadcast(g, MSG_HAND_END ";%d;%s;%s", showdown, wins, shown);

    g->phase = PHASE_PAUSE;
    g->turn = -1;
    g->deadline_ms = time_now_ms() + (int64_t)g_hand_pause_s * 1000;
}

/* The betting round is over: deals the next street (BoardMsg), or the showdown after river. */
static void end_round(struct room *r) {
    game_t *const g = &r->game;

    for (int i = 0; i < g->seat_count; i++)
        g->seats[i].bet = 0;
    
    
    g->high_bet = 0;
    // last_raise = size of the last full raise, the next raise must be at least that big;
    // at the start of a round it is the BB (the smallest allowed bet)
    g->last_raise = r->cfg.bb; 

    if (g->street == STREET_RIVER) {
        end_hand(r, 1);
        return;
    }

    g->street++;
    // deal board
    const int cards = g->street == STREET_FLOP ? 3 : 1;
    for (int k = 0; k < cards; k++)
        g->board[g->board_count++] = deck_deal(&g->deck);

    char board[CARDS_LIST_LEN];
    cards_to_list(g->board, g->board_count, ",", board);
    LOG_INFO("room %d: board %s", r->id, board);
    broadcast(g, MSG_BOARD ";%s", board);

    // after the flop the first seat after the dealer acts first
    start_round(r, g->dealer);
}

/* 
 * Dispatch the continuation of a hand. Every actions finishes here.
 * What is next? One player left, done? next to act?.
 */
static void advance(struct room *r, int from) {
    game_t *const g = &r->game;

    g->turn = -1;
    g->deadline_ms = 0;

    if (seat_count_pred(g, seat_is_in_hand) <= 1) {
        end_hand(r, 0);
        return;
    }

    const int next = next_to_act(g, from);
    if (next >= 0)
        give_turn(r, next);
    else
        end_round(r);
}

/*
 * Starts a betting round: everyone who can act has to act once. With fewer than two seats
 * that can act there is nobody to bet against, the last one only has to match a bigger bet.
 * `start_round` could be taken as "starting new betting round".
 */
static void start_round(struct room *r, int from) {
    game_t *const g = &r->game;
    const int no_betting = seat_count_pred(g, seat_is_active) < 2;

    for (int i = 0; i < g->seat_count; i++)
        g->seats[i].acted = no_betting;

    advance(r, from);
}

/* Deals a new hand: GameStartMsg / NewHandMsg with own cards, blinds, the first turn. */
static void start_hand(struct room *r, const char *msg_name) {
    game_t *const g = &r->game;

    // Prepare seats
    g->phase = PHASE_BETTING;
    g->street = STREET_PREFLOP;
    g->board_count = 0;
    g->high_bet = 0;
    g->last_raise = r->cfg.bb;
    for (int i = 0; i < g->seat_count; i++) {
        seat_t *const s = &g->seats[i];
        if (s->status != SEAT_OUT)
            s->status = SEAT_ACTIVE;  // busted seats are OUT, so every other one has chips
        s->bet = 0;
        s->total = 0;
    }

    // deal cards, one card at a time to every seat, starting left of the dealer
    deck_shuffle(&g->deck);
    for (int k = 0; k < HOLE_CARDS; k++) {
        for (int j = 1; j <= g->seat_count; j++) {
            seat_t *const s = &g->seats[(g->dealer + j) % g->seat_count];
            if (s->status == SEAT_ACTIVE)
                s->hole[k] = deck_deal(&g->deck);
        }
    }

    // compose text for GameStartMsg/NewHandMsg, e.g. ann:2000,bob:2000,cid:2000
    char seats[SEAT_LIST_LEN];
    size_t len = 0;
    seats[0] = '\0'; // good pracitce, wont happen, but if the cycle did not run at all
    for (int i = 0; i < g->seat_count; i++) {
        len += (size_t)snprintf(
            seats + len, sizeof seats - len, "%s%s:%d",
            i > 0 ? "," : "", g->seats[i].nick, g->seats[i].stack
        );
    }

    // Finally set internally players' FSM to SEAT_ACTIVE, and send them `msg_name`
    const char *const dealer = g->seats[g->dealer].nick;
    LOG_INFO("room %d: new hand, dealer '%s', seats %s", r->id, dealer, seats);
    for (int i = 0; i < g->seat_count; i++) {
        seat_t *const s = &g->seats[i];
        char cards[CARDS_LIST_LEN] = "";

        if (s->player == NULL) // left the game (can happen only when msg_name = NewHandMsg)
            continue;
        if (s->status == SEAT_ACTIVE) {
            cards_to_list(s->hole, HOLE_CARDS, ",", cards);
            s->player->state = ST_HAND_WAITING;
        }
        if (s->player->conn != NULL)  // DISCONNECTED: plays on, gets the cards in StateMsg
            session_send(s->player->conn, "%s;%s;%s;%s", msg_name, dealer, seats, cards);
    }

    // heads-up: the dealer is the small blind (and acts first before the flop)
    const int heads_up = seat_count_pred(g, seat_is_active) == 2;
    const int sb = heads_up ? g->dealer : seat_next_pred(g, g->dealer, seat_is_active);
    const int bb = seat_next_pred(g, sb, seat_is_active);

    // Do first mandatory action: put SB and BB
    put_chips(&g->seats[sb], r->cfg.sb);
    broadcast_action(r, sb, "SB");
    put_chips(&g->seats[bb], r->cfg.bb);
    broadcast_action(r, bb, "BB");
    // a short (all-in) big blind still sets the full big blind as the bet to call
    g->high_bet = r->cfg.bb;

    // before the flop the seat after the big blind acts first
    // From player perspective: THERE IS WHERE GAME/HAND STARTS
    start_round(r, bb);
}

// ===== (PUBLIC) GAME MANAGMENT =====

void game_start(struct room *r) {
    game_t *const g = &r->game;

    *g = (game_t){ .seat_count = r->player_count, .dealer = 0, .turn = -1 };
    for (int i = 0; i < r->player_count; i++) {
        seat_t *const s = &g->seats[i];
        s->player = r->players[i];
        snprintf(s->nick, sizeof s->nick, "%s", r->players[i]->nick);
        s->status = SEAT_ACTIVE;
        s->stack = r->cfg.buy_in;
    }
    r->status = ROOM_GAME;

    LOG_INFO("room %d: game started with %d players", r->id, g->seat_count);
    start_hand(r, MSG_GAME_START);
}

void game_init(const config_t *cfg) {
    g_turn_timeout_s = cfg->turn_timeout;
    g_hand_pause_s = cfg->hand_pause;
}