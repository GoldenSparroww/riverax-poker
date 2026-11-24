/*
 * pot.h - splitting the chips of a hand into the main pot and side pots.
 */

#ifndef POT_H
#define POT_H

/*
 * Splits the chips the n seats put in during the hand (total[i]) into pots and pays them.
 * score[i] is the hand score of seat i, a negative score = the seat does not compete (folded
 * or left). Every pot goes to the best score among the competing seats that put into it,
 * a tie splits it evenly and the odd chips go to the first winner left of the dealer.
 * An unmatched part of a bet goes back to its owner as its own pot. won[i] gets the chips
 * paid to seat i.
 */
void pot_split(int n, const int total[], const int score[], int dealer, int won[]);

#endif /* POT_H */
