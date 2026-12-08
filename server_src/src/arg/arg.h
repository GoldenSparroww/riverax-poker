#ifndef ARG_H
#define ARG_H

/* Fills cfg with defaults and overrides them with the arguments. Errors go to the log. */
config_result_t arg_set_config(config_t *cfg, int argc, char **argv);

/* Prints the usage help. */
void config_print_usage(const char *prog);

#endif /* ARG_H */