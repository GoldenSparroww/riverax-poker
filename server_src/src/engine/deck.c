#include "engine/cards.h"
#include "engine/deck.h"

static uint64_t g_rng_state = 0;

/*
 * splitmix64: small, fast generator with good statistical quality. 
 * Own implementation for predictability.
 */
static uint64_t rng_next(void) {
    uint64_t z = (g_rng_state += UINT64_C(0x9E3779B97F4A7C15));

    z = (z ^ (z >> 30)) * UINT64_C(0xBF58476D1CE4E5B9);
    z = (z ^ (z >> 27)) * UINT64_C(0x94D049BB133111EB);
    return z ^ (z >> 31);
}
 
void deck_seed(unsigned int seed) {
    g_rng_state = seed;
}

void deck_shuffle(deck_t *d) {
    int k = 0;

    // Two cycles for all of 4 × 13 = 52 cards, now set in ordered row
    for (int suit = 0; suit < SUIT_COUNT; suit++) {
        for (int rank = RANK_MIN; rank <= RANK_MAX; rank++)
            d->cards[k++] = (card_t){ .rank = (uint8_t)rank, .suit = (uint8_t)suit };
    }

    // Fisher-Yates: swap every position with a random one at or before it; the modulo bias
    // is negligible (at most 52 / 2^64)
    // e.g. from 52 (idx 0-51) select one, set on last (51); from 51 (0-50), set one on last (50)...
    for (int i = DECK_SIZE - 1; i > 0; i--) {
        const int j = (int)(rng_next() % (uint64_t)(i + 1));
        const card_t tmp = d->cards[i];
        d->cards[i] = d->cards[j];
        d->cards[j] = tmp;
    }
    d->next = 0;
}

card_t deck_deal(deck_t *d) {
    return d->cards[d->next++];
}