#ifndef HELPER_H
#define HELPER_H

/* Converts the whole string to a number in <min, max>. Returns 0 on success. */
int parse_number_range(const char *s, long min, long max, long *out);

#endif /* HELPER_H */