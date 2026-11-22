/*
 * debug.h - test modes of the engine (pytest), they print the result and the server exits.
 */

#ifndef DEBUG_H
#define DEBUG_H

/* --debug-eval-hand: prints "score category" of the comma separated cards. Returns the exit code. */
int debug_eval_hand(const char *list);

/* --debug-print-deck: prints one shuffled deck in the protocol form ("AS,KD,..."). */
void debug_print_deck(void);

#endif /* DEBUG_H */
