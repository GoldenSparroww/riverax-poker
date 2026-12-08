#include <string.h>

#include "engine/cards.h"

// index = rank (2..14) / suit (suit_t)
static const char RANK_CHARS[] = "??23456789TJQKA";
static const char SUIT_CHARS[] = "SHDC";

void card_to_str(card_t c, char *out) {
    out[0] = RANK_CHARS[c.rank];
    out[1] = SUIT_CHARS[c.suit];
    out[2] = '\0';
}

int card_from_str(const char *s, card_t *out) {
    if (strlen(s) != 2 || s[0] == '?')
        return -1;

    const char *const rank = strchr(RANK_CHARS, s[0]);
    const char *const suit = strchr(SUIT_CHARS, s[1]);
    if (rank == NULL || suit == NULL)
        return -1;

    // position of the char in the table = its value
    out->rank = (uint8_t)(rank - RANK_CHARS);
    out->suit = (uint8_t)(suit - SUIT_CHARS);
    return 0;
}
