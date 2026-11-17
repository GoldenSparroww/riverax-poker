#include "session/session.h"
#include "log/log.h"

// Placeholder until the protocol parser exists (part 3): msgs are only logged.
void session_on_msg(conn_t *c, const char *msg) {
    LOG_DEBUG("conn #%d: received '%s'", c->id, msg);
}

void session_on_close(conn_t *c) {
    (void)c;
}
