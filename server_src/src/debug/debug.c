#include <stdio.h>
#include <string.h>

#include "debug/debug.h"
#include "engine/cards.h"
#include "engine/hand.h"
#include "engine/deck.h"
#include "log/log.h"

int debug_eval_hand(const char *list) {
    card_t cards[HAND_MAX_CARDS];
    char buf[HAND_MAX_CARDS * CARD_STR_LEN];  // "AS," per card, the last ',' is the '\0'
    int n = 0;

    if (strlen(list) >= sizeof buf) {
        LOG_ERROR("--debug-eval-hand: too many cards");
        return 1;
    }
    strcpy(buf, list);

    for (char *s = buf; s != NULL; n++) {
        char *const comma = strchr(s, ',');
        if (comma != NULL)
            *comma = '\0';

        if (n == HAND_MAX_CARDS || card_from_str(s, &cards[n]) != 0) {
            LOG_ERROR("--debug-eval-hand: invalid card '%s'", s);
            return 1;
        }
        for (int j = 0; j < n; j++) {
            if (cards[j].rank == cards[n].rank && cards[j].suit == cards[n].suit) {
                LOG_ERROR("--debug-eval-hand: duplicate card '%s'", s);
                return 1;
            }
        }
        s = comma != NULL ? comma + 1 : NULL;
    }

    if (n < HAND_MIN_CARDS) {
        LOG_ERROR("--debug-eval-hand: %d to %d cards expected", HAND_MIN_CARDS, HAND_MAX_CARDS);
        return 1;
    }

    const int score = hand_score(cards, n);
    printf("%d %s\n", score, hand_category_to_str(hand_category_from_score(score)));
    return 0;
}

void debug_print_deck(void) {
    deck_t deck;

    deck_shuffle(&deck);
    for (int i = 0; i < DECK_SIZE; i++) {
        char card[CARD_STR_LEN];
        card_to_str(deck_deal(&deck), card);
        printf("%s%s", i > 0 ? "," : "", card);
    }
    printf("\n");
}
