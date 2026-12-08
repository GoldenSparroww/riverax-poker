#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <arpa/inet.h>
#include <netinet/in.h>
#include <sys/socket.h>

#include "net/net.h"
#include "helper/helper.h"
#include "log/log.h"
#include "session/session.h"
#include "net/msg.h"

#define POLL_MAX_WAIT_MS 1000

static conn_t *g_conns = NULL;
static int g_conn_cap = 0;
static int g_next_id = 1;

/* Returns a free connection slot, or NULL if the server is full. */
static conn_t *conn_alloc(void) {
    for (int i = 0; i < g_conn_cap; i++) {
        if (g_conns[i].state == CONN_FREE)
            return &g_conns[i];
    }
    return NULL;
}

/* Switches the descriptor to non-blocking mode. Returns 0 on success. */
static int set_sock_nonblocking(int fd) {
    const int flags = fcntl(fd, F_GETFL, 0);

    if (flags < 0)
        return -1;
    return fcntl(fd, F_SETFL, flags | O_NONBLOCK);
}

/* Creates a non-blocking listening socket on cfg->ip4:cfg->port. Returns fd or -1. */
static int listen_sock_open(const config_t *cfg) {
    struct sockaddr_in addr;
    const int fd = socket(AF_INET, SOCK_STREAM, 0);
    
    if (fd < 0) {
        LOG_ERROR("socket: %s", strerror(errno));
        return -1;
    }
    
    memset(&addr, 0, sizeof addr);
    addr.sin_family = AF_INET;
    addr.sin_port = htons((uint16_t)cfg->port);
    
    const int optval = 1;
    if (
        inet_pton(AF_INET, cfg->ip4, &addr.sin_addr) != 1
        || setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &optval, sizeof optval) != 0
        || bind(fd, (struct sockaddr *)&addr, sizeof addr) != 0
        || listen(fd, SOMAXCONN) != 0
        || set_sock_nonblocking(fd) != 0
    ) {
        LOG_ERROR("cannot listen on %s:%d: %s", cfg->ip4, cfg->port, strerror(errno));
        close(fd);
        return -1;
    }

    LOG_INFO("listening on %s:%d", cfg->ip4, cfg->port);
    return fd;
}

/* Reads available data, passes complete msgs to the session layer, checks the rest. */
static void conn_read(conn_t *c) {
    const ssize_t n = recv(c->fd, c->in + c->in_len, sizeof c->in - c->in_len, 0);

    if (n == 0) {
        net_close(c, "closed by peer (FIN)");
        return;
    }
    if (n < 0) {
        // Real error: ECONNRESET, ETIMEDOUT...; close and log it
        if (errno != EAGAIN && errno != EWOULDBLOCK && errno != EINTR)
            net_close(c, strerror(errno));
        // EINTR signal, EWOULDBLOCK/EAGAIN nothing to read (on nonblocking sock)
        // return back to poll, and wait for new data to come
        return;
    }
    c->in_len += (size_t)n;

    size_t start = 0;
    const char *nl;
    while (
        // session layer behind session_on_msg(...) could decide to close the connection
        c->state == CONN_OPEN
        && (nl = memchr(c->in + start, '\n', c->in_len - start)) != NULL
    ) {
        char *const msg = c->in + start;
        size_t len = (size_t)(nl - msg); // gives num of chars between (without \n)

        start += len + 1; // move after \n
        if (len > 0 && msg[len - 1] == '\r')
            len--;
        msg[len] = '\0';

        const char *const err = msg_check(msg, len, 1);
        if (err != NULL) {
            net_close(c, err);
            return;
        }

        // last_activity_ms is refreshed by the session layer, only valid msgs count
        session_on_msg(c, msg);
    }

    // the session layer may have closed the connection, the rest of the input is dropped
    // e.g.: after third incorrect msg
    if (c->state != CONN_OPEN)
        return;

    // clear in buffer from processed msgs 
    c->in_len -= start;
    memmove(c->in, c->in + start, c->in_len);

    // is the (potentially incomplete msg) rest trash?
    const char *const err = msg_check(c->in, c->in_len, 0);
    if (err != NULL)
        net_close(c, err);
    else if (c->in_len == sizeof c->in)
        // buffer has NET_MAX_IN_MSG B, if its bigger and no \n found -> msg too big
        net_close(c, "invalid data: msg too long");
}

/* Sends as much queued output as the kernel accepts. */
static void conn_send(conn_t *c) {
    // With POLLHUP | POLLERR is send call intentional, it will fail and error is printed
    // MSG_NOSIGNAL supress SIGPIPE if client closed connection
    const ssize_t n = send(c->fd, c->out, c->out_len, MSG_NOSIGNAL);

    if (n < 0) {
        if (errno != EAGAIN && errno != EWOULDBLOCK && errno != EINTR)
            net_close(c, strerror(errno));
        return;
    }
    c->out_len -= (size_t)n;
    memmove(c->out, c->out + n, c->out_len);
}

/* Accepts all pending connections. Over the player limit it sends ErrorMsg 5 and closes. */
static void accept_all(int listen_fd) {
    for (;;) {
        struct sockaddr_in addr;
        socklen_t addr_len = sizeof addr;
        char ip[INET_ADDRSTRLEN];
        const int fd = accept(listen_fd, (struct sockaddr *)&addr, &addr_len);

        if (fd < 0) {
            if (errno != EAGAIN && errno != EWOULDBLOCK && errno != EINTR)
                LOG_WARN("accept: %s", strerror(errno));
            return;
        }

        if (inet_ntop(AF_INET, &addr.sin_addr, ip, sizeof ip) == NULL)
            snprintf(ip, sizeof ip, "?");

        if (set_sock_nonblocking(fd) != 0) {
            LOG_WARN("connection from %s rejected: %s", ip, strerror(errno));
            close(fd);
            continue;
        }

        conn_t *const c = conn_alloc();
        if (c == NULL) {
            LOG_WARN("connection from %s:%d rejected: server full", ip, ntohs(addr.sin_port));
            // best effort, a fresh socket has an empty send buffer
            char msg[64];
            const int len = snprintf(
                msg, sizeof msg, MSG_PREFIX MSG_ERROR ";%d;%s\n", ERR_SERVER_FULL, ERR_TXT_SERVER_FULL
            );
            if (send(fd, msg, (size_t)len, MSG_NOSIGNAL) < 0)
                LOG_DEBUG("cannot send server-full error: %s", strerror(errno));
            close(fd);
            continue;
        }

        memset(c, 0, sizeof *c);
        c->state = CONN_OPEN;
        c->fd = fd;
        c->id = g_next_id++;
        c->last_activity_ms = time_now_ms();
        snprintf(c->addr, sizeof c->addr, "%s:%d", ip, ntohs(addr.sin_port));
        LOG_INFO("conn #%d (%s) connected", c->id, c->addr);
    }
}

/* Milliseconds until the nearest timer (ping, silence, game), at most POLL_MAX_WAIT_MS. */
static int poll_timeout(const config_t *cfg, int64_t next_ping_ms) {
    const int64_t now = time_now_ms();
    // time until the next ping (one shared timer for all connections).
    int64_t wait = next_ping_ms - now;

    // game timers (turn timeout, pause between hands)
    const int64_t deadline = session_next_deadline_ms();
    if (deadline != 0 && deadline - now < wait)
        wait = deadline - now;

    for (int i = 0; i < g_conn_cap; i++) {
        const conn_t *const c = &g_conns[i];

        // No specific need for timeout for this one
        if (c->state == CONN_FREE) continue;

        // CLOSING with nothing left to send: handle_other closes it, so do not sleep at all
        if (c->state == CONN_CLOSING && c->out_len == 0) return 0;

        const int64_t silence_left = c->last_activity_ms + (int64_t)cfg->silence_timeout * 1000 - now;
        
        // Lower timeout needed? lower timeout provided
        if (silence_left < wait) 
            wait = silence_left;
    }

    // e.g.: (seconds) now 1000; silence_left = (last act.) 970 + 15 = 985; 985 - 1000 = -15
    // Silence has passed
    // This wont happen, because handle_other would close it, in reality is 
    // a deadline (ping or silence) passed in the meantime (usually by a few ms): do not wait
    if (wait < 0) return 0;

    // e.g. now 1000 s, next ping 1005 s, last activity 995 s, silence 15 s:
    // wait = min(1005 - 1000, 995 + 15 - 1000) = min(5, 10) = 5 s = 5000 ms > 1000 ms -> 1000 ms
    return (wait > POLL_MAX_WAIT_MS) ? POLL_MAX_WAIT_MS : ((int)wait);
}

/*
 * Goes through all connections and looks does 3 things remaining in order:
 * 1) Close clients silent longer than silence_timeout
 * 2) Close clients whose connection is marked as CLOSING and out buf is empty
 * 3) Send pings to all
 */
static void handle_other(const config_t *cfg, int64_t *next_ping_ms) {
    const int64_t now = time_now_ms();
    const int ping_due = now >= *next_ping_ms;

    if (ping_due)
        *next_ping_ms = now + (int64_t)cfg->ping_interval * 1000;

    for (int i = 0; i < g_conn_cap; i++) {
        conn_t *const c = &g_conns[i];

        if (c->state == CONN_FREE)
            continue;
        if (now - c->last_activity_ms >= (int64_t)cfg->silence_timeout * 1000) {
            net_close(c, "silence timeout");
            continue;
        }
        if (c->state == CONN_CLOSING && c->out_len == 0) {
            net_close(c, c->close_reason);
            continue;
        }
        if (ping_due)
            net_to_send_buf(c, MSG_PREFIX MSG_PING);
    }
}

void net_close(conn_t *c, const char *reason) {
    if (c->state == CONN_FREE) return;

    LOG_INFO("conn #%d (%s) closed: %s", c->id, c->addr, reason);
    close(c->fd);
    c->state = CONN_FREE;
    c->fd = -1;
    c->in_len = 0;
    c->out_len = 0;
    session_on_close(c);
}

void net_set_preclosing_flag(conn_t *c, const char *reason) {
    if (c->state != CONN_OPEN)
        return;
    c->state = CONN_CLOSING;
    c->close_reason = reason;
}

void net_to_send_buf(conn_t *c, const char *msg) {
    const size_t len = strlen(msg);

    if (c->state != CONN_OPEN)
        return;

    if (len + 1 > NET_MAX_OUT_MSG) {
        LOG_ERROR("conn #%d: outgoing msg too long (%zu bytes), dropped", c->id, len);
        return;
    }

    if (c->out_len + len + 1 > sizeof c->out) {
        // not closed right away: the caller may be iterating over players (e.g. sending
        // RoomInfoMsg to a room in lobby_broadcast_room_info) and closing would remove one of them; handle_other closes
        // it at the end of this loop iteration, the unsent output is dropped
        c->out_len = 0;
        net_set_preclosing_flag(c, "output buffer full (client does not read)");
        return;
    }

    memcpy(c->out + c->out_len, msg, len);
    c->out_len += len;
    c->out[c->out_len++] = '\n';
}

int net_run(const config_t *cfg, volatile sig_atomic_t *stop) {
    const int listen_fd = listen_sock_open(cfg);
    int result = 0;

    if (listen_fd < 0)
        return -1;

    g_conn_cap = cfg->max_players_total;
    // NOTE: calloc fills it with zeros, thus g_conns[i].state = 0 = CONN_FREE
    g_conns = calloc((size_t)g_conn_cap, sizeof *g_conns);

    // poll file descriptors = pfds (+1 is for listening socket (on pfds[0]))
    struct pollfd *const pfds = calloc((size_t)g_conn_cap + 1, sizeof *pfds);
    // Conversion table from the index in pfds to the index in g_conns
    int *const pfd_to_conn = calloc((size_t)g_conn_cap + 1, sizeof *pfd_to_conn);  

    if (g_conns == NULL || pfds == NULL || pfd_to_conn == NULL) {
        LOG_ERROR("out of memory");
        free(g_conns);
        free(pfds);
        free(pfd_to_conn);
        close(listen_fd);
        return -1;
    }

    int64_t next_ping_ms = time_now_ms() + (int64_t)cfg->ping_interval * 1000;

    while (!*stop) {
        nfds_t nfds = 0;

        pfds[nfds].fd = listen_fd;
        pfds[nfds].events = POLLIN;
        nfds++;

        // Ensure pfds consists only of active connections, and has no holes
        for (int i = 0; i < g_conn_cap; i++) {
            const conn_t *const c = &g_conns[i];

            if (c->state == CONN_FREE) continue;

            pfds[nfds].fd = c->fd;
            pfds[nfds].events = (short)(
                // server might have want to send something, this can be decided only
                // after some actions, meaning c->out_len > 0
                (c->state == CONN_OPEN ? POLLIN : 0) | (c->out_len > 0 ? POLLOUT : 0)
            );
            pfd_to_conn[nfds] = i;
            nfds++;
        }

        if (poll(pfds, nfds, poll_timeout(cfg, next_ping_ms)) < 0) {
            // Interrupted by a signal (e.g. SIGTERM), continue is engouh, checked by while(!*stop)
            if (errno == EINTR) continue; 
            // Error with poll itself
            LOG_ERROR("poll: %s", strerror(errno));
            result = -1;
            break;
        }

        for (nfds_t k = 1; k < nfds; k++) {
            conn_t *const c = &g_conns[pfd_to_conn[k]];
            const short revents = pfds[k].revents;
            
            // POLLHUP: conn finished, both FINs or RST from client
            // POLLERR: RST, connect() failed, ICMP unreachable
            
            // POLLIN: we can read(), or read()=0 (FIN recieved)
            if (c->state == CONN_OPEN && (revents & (POLLIN | POLLHUP | POLLERR)))
                conn_read(c);

            // conn_read() may have just closed the connection (CONN_FREE)
            // session layer, may have marked connection as CONN_CLOSING, which means
            // some data needs to be sent (c->out_len > 0), and cannot be closed automatically
            // by handle_other(...). 
            // POLLOUT: we can send()
            if (c->state != CONN_FREE && c->out_len > 0 && (revents & (POLLOUT | POLLHUP | POLLERR)))
                conn_send(c);
        }

        if (pfds[0].revents & POLLIN)
            accept_all(listen_fd);

        handle_other(cfg, &next_ping_ms);
        session_on_tick(time_now_ms());
    }

    // Loop broke, close all
    for (int i = 0; i < g_conn_cap; i++) {
        net_close(&g_conns[i], "server shutdown");
    }

    close(listen_fd);
    free(pfd_to_conn);
    free(pfds);
    free(g_conns);
    g_conns = NULL;
    g_conn_cap = 0;
    return result;
}
