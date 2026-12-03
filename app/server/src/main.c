#include <signal.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#include "config/config.h"
#include "log/log.h"
#include "arg/arg.h"
#include "debug/debug.h"
#include "engine/cards.h"
#include "engine/deck.h"
#include "game/game.h"
#include "lobby/lobby.h"
#include "net/net.h"
#include "session/session.h"

static volatile sig_atomic_t g_stop = 0;

/* SIGINT/SIGTERM handler, asks the server loop to finish. */
static void on_stop_signal(int sig) {
    (void)sig; // handler must have int arg, suppress warinings (unused)
    g_stop = 1;
}

/* Setup signal handlers and actions */
static void setup_signals(void) {
    // writing to a closed client socket must not kill the server with a signal recieved
    // C std, does not tell what happens after "handling", POSIX functions do
    // With SIG_IGN it does not matter
    // TODO, try it without / how it would look with POSIX instead C11?
    signal(SIGPIPE, SIG_IGN);

    // Ctrl+C / kill stop the loop: poll() returns EINTR and the loop checks g_stop
    // (Linux never restarts poll(), the flags are cleared mainly for recv()/send())
    // TODO, dig more into `struct sigaction sa`
    struct sigaction sa;
    memset(&sa, 0, sizeof sa);
    sa.sa_handler = on_stop_signal;
    // Dont ignore other signals
    sigemptyset(&sa.sa_mask);
    sigaction(SIGINT, &sa, NULL);
    sigaction(SIGTERM, &sa, NULL);
}

int main(int argc, char **argv) {
    config_t cfg;

    switch (arg_set_config(&cfg, argc, argv)) {
    case CONFIG_HELP:
        config_print_usage(argv[0]);
        return 0;
    case CONFIG_ERROR:
        fprintf(stderr, "Try '%s --help' for usage.\n", argv[0]);
        return 1;
    case CONFIG_OK:
        break;
    }

    // without --seed every run shuffles differently, the seed is logged to repeat a run
    if (!cfg.seed_set)
        cfg.seed = (unsigned int)time(NULL) ^ (unsigned int)getpid();
    deck_seed(cfg.seed);

    if (cfg.debug_eval_hand != NULL)
        return debug_eval_hand(cfg.debug_eval_hand);
    if (cfg.debug_print_deck) {
        debug_print_deck();
        return 0;
    }

    if (log_init(cfg.log_file[0] != '\0' ? cfg.log_file : NULL) != 0)
        return 1;

    LOG_INFO("server starting");
    config_log(&cfg);

    if (cfg.check_only) {
        LOG_INFO("configuration OK");
        log_close();
        return 0;
    }

    setup_signals();

    lobby_init(&cfg);
    game_init(&cfg);
    session_init(&cfg);
    const int result = net_run(&cfg, &g_stop);
    
    LOG_INFO("server stopped");

    log_close();
    return result == 0 ? 0 : 1;
}
