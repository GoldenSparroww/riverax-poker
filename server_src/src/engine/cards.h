/*
 * cards.h - cards, deck and deterministic shuffling.
 */

#ifndef CARDS_H
#define CARDS_H

#include <stdint.h>

#define CARD_STR_LEN 3  // "AS" + '\0'

#define RANK_MIN 2      // '2'
#define RANK_MAX 14     // 'A' (T = 10, J = 11, Q = 12, K = 13)

typedef enum {
    SUIT_SPADES,
    SUIT_HEARTS,
    SUIT_DIAMONDS,
    SUIT_CLUBS,
    SUIT_COUNT
} suit_t;

typedef struct {
    uint8_t rank;  // RANK_MIN..RANK_MAX
    uint8_t suit;  // suit_t
} card_t;

/* Writes the card in the protocol form ("AS", "TH") into out[CARD_STR_LEN]. */
void card_to_str(card_t c, char *out);

/* Parses a card in the protocol form. Returns 0 on success, -1 if s is not a card. */
int card_from_str(const char *s, card_t *out);

#endif /* CARDS_H */
