#include "engine/hand.h"
#include "helper/helper.h"

// in pack(...), one rank fits into RANK_BITS -> fits into one hex value 0-F 
// compouinding a hex number like decimal (e.g. 23 * 10 + 7 = 237) is done by "<< 4"
#define RANK_BITS 4
// When we have our hand score
#define CATEGORY_SHIFT (5 * RANK_BITS)

static const char *const g_category_names[] = {
    [HAND_HIGH_CARD] = "high card",
    [HAND_PAIR] = "pair",
    [HAND_TWO_PAIR] = "two pair",
    [HAND_THREE_OF_A_KIND] = "three of a kind",
    [HAND_STRAIGHT] = "straight",
    [HAND_FLUSH] = "flush",
    [HAND_FULL_HOUSE] = "full house",
    [HAND_FOUR_OF_A_KIND] = "four of a kind",
    [HAND_STRAIGHT_FLUSH] = "straight flush",
};

/* Packs the category and five ranks into a one value = total hand score. */
static int pack(hand_category_t category, const int ranks_ordered[5]) {
    int score = (int)category;

    for (int i = 0; i < 5; i++)
        score = (score << RANK_BITS) | ranks_ordered[i];
    return score;
}

/* Score of exactly five cards. */
static int score_five(const card_t *c) {
    // How many times are ranks present?
    int rank_counts[RANK_MAX + 1] = {0};
    int flush = 1;

    for (int i = 0; i < 5; i++) {
        rank_counts[c[i].rank]++;
        if (c[i].suit != c[0].suit)
            flush = 0;
    }

    // ranks ordered by importance: bigger groups first, smaller last
    // e.g. K 7 A 7 K -> K K 7 7 A, 3 K 3 K 3 -> 3 3 3 K K
    // because the rank of bigger gourp decides
    // e.g. 3 3 3 K K is better than 4 4 4 2 2
    int ranks_ordered[5];
    int k = 0;
    for (int size = 4; size >= 1; size--) {
        for (int r = RANK_MAX; r >= RANK_MIN; r--) {
            if (rank_counts[r] == size) {
                for (int j = 0; j < size; j++)
                    // Which values are there in rank_counts Nx? write them Nx
                    ranks_ordered[k++] = r;
            }
        }
    }

    // are these cards straight?
    int straight = 0;
    // Are all of them different? 
    // (1. trick: we know, the first left group is the biggest, if it contains one card = no straigt)
    if (rank_counts[ranks_ordered[0]] == 1) { 
        // (2. trick: fist - last = 4; we know, they are ordered
        // e.g. "K Q J T 9 (13 12 11 10 9)" = 13 − 9 = 4 straight)
        if (ranks_ordered[0] - ranks_ordered[4] == 4) {
            straight = 1;
        // Special occasion, wheel, A is in role of one: A 2 3 4 5, but A is first in order A 5 4 3 2
        } else if (ranks_ordered[0] == RANK_MAX && ranks_ordered[1] == 5) {
            straight = 1;
            // NOTE: we are setting value 1, which is lower than RANK_MIN, but only in local variable
            const int wheel[5] = { 5, 4, 3, 2, 1 };  // the ace counts as 1, we have to fix it
            for (int i = 0; i < 5; i++)
                ranks_ordered[i] = wheel[i];
        }
    }

    // size of the biggest group
    const int first_sz = rank_counts[ranks_ordered[0]];  
    // size of the next group
    const int second_sz = rank_counts[ranks_ordered[first_sz]];  
    // e.g. full house: ranks_ordered = 3 3 3 K K; first = 3 → ranks[3] = K → second = 2

    if (straight && flush)
        return pack(HAND_STRAIGHT_FLUSH, ranks_ordered);
    if (first_sz == 4)
        return pack(HAND_FOUR_OF_A_KIND, ranks_ordered);
    if (first_sz == 3 && second_sz == 2)
        return pack(HAND_FULL_HOUSE, ranks_ordered);
    if (flush)
        return pack(HAND_FLUSH, ranks_ordered);
    if (straight)
        return pack(HAND_STRAIGHT, ranks_ordered);
    if (first_sz == 3)
        return pack(HAND_THREE_OF_A_KIND, ranks_ordered);
    if (first_sz == 2 && second_sz == 2)
        return pack(HAND_TWO_PAIR, ranks_ordered);
    if (first_sz == 2)
        return pack(HAND_PAIR, ranks_ordered);
    return pack(HAND_HIGH_CARD, ranks_ordered);
}

int hand_score(const card_t *cards, int n) {
    int best = -1;

    // Test every subset of five from n (5..=7)
    // we are interested in iterations where mask has five ones
    // 1u << n is 2^n, thus cycle from 0 to 2^n - 1
    // e.g. with 7 cards, its 128 and five bits contains 21 of it
    for (unsigned mask = 0; mask < (1u << n); mask++) {
        // We are selecting only masks with five selected cards (five bits)
        if (bit_count(mask) != 5)
            continue;

        // get card_t of each of those five
        card_t five[5];
        int k = 0;
        for (int i = 0; i < n; i++) {
            if ((mask & (1u << i)) != 0)
                five[k++] = cards[i];
        }

        const int score = score_five(five);
        if (score > best)
            best = score;
    }
    return best;
}

hand_category_t hand_category_from_score(int score) {
    return (hand_category_t)(score >> CATEGORY_SHIFT);
}

const char *hand_category_to_str(hand_category_t category) {
    return g_category_names[category];
}
