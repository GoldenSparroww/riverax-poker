#include "game/pot.h"
#include "config/config.h"

/* Pays the pot to the best score among the eligible seats (elig[i] != 0). */
static void pay_pot(int n, const int score[], const int elig[], int dealer, int pot, int won[]) {
    int best = -1;
    int winners = 0;

    for (int i = 0; i < n; i++) {
        if (elig[i] && score[i] > best)
            best = score[i];
    }
    for (int i = 0; i < n; i++) {
        if (elig[i] && score[i] == best)
            winners++;
    }
    if (winners == 0)
        return;  // nobody competes any more (everyone left), the chips are lost

    // seats from the left of the dealer, the first winner also gets the odd chips
    const int share = pot / winners;
    int odd = pot % winners;
    for (int k = 1; k <= n; k++) {
        const int i = (dealer + k) % n;
        if (elig[i] && score[i] == best) {
            won[i] += share + odd;
            odd = 0;
        }
    }
}

void pot_split(int n, const int total[], const int score[], int dealer, int won[]) {
    int left[MAX_ROOM_PLAYERS];  // chips of each seat not assigned to a pot yet

    for (int i = 0; i < n; i++) {
        // left[] is working copy of total[], how many chips are not assigned to anybody
        left[i] = total[i];
        won[i] = 0;
    }

    /*
     * The smallest contribution of a competing seat that is still left.
     * E.g. A all-in 100, B 300, C 300 (all competing): pot 1 = 3 x 100 for A, B, C,
     * pot 2 = 2 x 200 for B, C. A folded seat pays into the pots but never wins.
     */
    for (;;) {
        // Get the the smallest common contribution to the pot (only from playing (not folded) players)
        int min_share = 0;
        for (int i = 0; i < n; i++) {
            if (score[i] >= 0 && left[i] > 0 && (min_share == 0 || left[i] < min_share))
                min_share = left[i];
        }

        // Those who stayed in the game for the pot, have everything divided by now (winners)
        if (min_share == 0)
            break;

        int elig[MAX_ROOM_PLAYERS]; // players who, play, did not left, has a share in pot
        int pot = 0;
        int more = 0;  // will there be next pot?
        // Perform division of current side pot, with "min_share * players" size
        for (int i = 0; i < n; i++) {
            elig[i] = score[i] >= 0 && left[i] > 0;

            // NOTE: this might seem redudnt, we know min_share is, in fact, min share so why check again?
            // Do not forget, to take chips even from folded players, they still contributed
            // e.g. A 50 (folded), B 300, C 100 (all-in), D (300) => min_share = 100, but 50 < 100
            const int take = left[i] < min_share ? left[i] : min_share;
            pot += take;
            left[i] -= take;
            if (score[i] >= 0 && left[i] > 0)
                more = 1;
        }

        // the last pot also takes the rest of the folded seats (nobody else could win it)
        if (!more) {
            for (int i = 0; i < n; i++) {
                pot += left[i];
                left[i] = 0;
            }
        }
        pay_pot(n, score, elig, dealer, pot, won);
    }
}
