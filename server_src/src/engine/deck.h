#ifndef DECK_H
#define DECK_H

#include "engine/cards.h"

#define DECK_SIZE 52

typedef struct {
    card_t cards[DECK_SIZE];
    int next;                 // index of the next card to deal
} deck_t;

void deck_seed(unsigned int seed);

/* Fills the deck with all 52 cards and shuffles it (Fisher-Yates). */
void deck_shuffle(deck_t *d);

/* Deals the next card. The caller never deals more than DECK_SIZE cards from one deck. */
card_t deck_deal(deck_t *d);

#endif /* DECK_H */