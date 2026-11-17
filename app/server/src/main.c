#include <signal.h>
#include <stdio.h>

#include "config/config.h"
#include "log/log.h"
#include "arg/arg.h"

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

    if (log_init(cfg.log_file[0] != '\0' ? cfg.log_file : NULL) != 0)
        return 1;

    LOG_INFO("server starting");
    config_log(&cfg);

    if (cfg.check_only) {
        LOG_INFO("configuration OK");
        log_close();
        return 0;
    }

    // writing to a closed socket must not kill the server with a signal 
    signal(SIGPIPE, SIG_IGN);

    LOG_INFO("networking is not implemented yet, exiting");

    log_close();
    return 0;
}
