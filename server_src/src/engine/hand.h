/*
 * hand.h - evaluation of poker hands (best five of five to seven cards).
 */

#ifndef HAND_H
#define HAND_H

#include "engine/cards.h"

#define HAND_MIN_CARDS 5
#define HAND_MAX_CARDS 7  // 2 own + 5 board

typedef enum {
    HAND_HIGH_CARD,
    HAND_PAIR,
    HAND_TWO_PAIR,
    HAND_THREE_OF_A_KIND,
    HAND_STRAIGHT,
    HAND_FLUSH,
    HAND_FULL_HOUSE,
    HAND_FOUR_OF_A_KIND,
    HAND_STRAIGHT_FLUSH,   // includes the royal flush
    HAND_CATEGORY_COUNT
} hand_category_t;

/* Score of the best five of the n cards (HAND_MIN_CARDS..HAND_MAX_CARDS). */
int hand_score(const card_t *cards, int n);

/* Category of a score from hand_score(). */
hand_category_t hand_category_from_score(int score);

/* English name of the category, for logs. */
const char *hand_category_to_str(hand_category_t category);

#endif /* HAND_H */
