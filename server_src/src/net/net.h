/*
 * net.h - TCP networking layer.
 */

#ifndef NET_H
#define NET_H

#include <signal.h>
#include <stddef.h>
#include <stdint.h>
#include <arpa/inet.h>

#include "config/config.h"

#define NET_MAX_IN_MSG 512                       // client -> server, including '\n'
#define NET_MAX_OUT_MSG 4096                     // server -> client, including '\n'
#define NET_OUT_BUF_SIZE (16 * NET_MAX_OUT_MSG)  // pending output per connection
#define NET_ADDR_LEN (INET_ADDRSTRLEN + 6)        // "ip:port"

typedef enum {
    CONN_FREE,    // unused slot
    CONN_OPEN,
    CONN_CLOSING  // input is ignored, pending output is sent, then the socket is closed
} conn_state_t;

struct player;  // defined by the session layer, the net layer only stores the pointer

typedef struct {
    conn_state_t state;
    int fd;
    int id;                       // unique connection number, used in logs
    
    char addr[NET_ADDR_LEN];
    
    int64_t last_activity_ms;     // when the last valid msg arrived (monotonic)
    const char *close_reason;     // reason logged when a CLOSING connection is closed

    char in[NET_MAX_IN_MSG];     // incomplete msg received so far
    size_t in_len;
    char out[NET_OUT_BUF_SIZE];   // queued output not yet accepted by the kernel
    size_t out_len;

    // used only by the session layer, zeroed when the connection is accepted
    struct player *player;        // logged-in player, NULL = not logged in (CONNECTED)
    int invalid_count;            // invalid msgs in a row
} conn_t;

/* Runs the server until *stop becomes non-zero. Returns 0 on clean exit, -1 on error. */
int net_run(const config_t *cfg, volatile sig_atomic_t *stop);

/*
 * Queues one msg (without '\n') for sending. Ignored if the connection is not open.
 * If the output buffer is full (the client does not read), the connection is closed at the
 * end of the current loop iteration (never inside this call).
 */
void net_to_send_buf(conn_t *c, const char *msg);

/* Closes the connection after all queued output is sent. Further output is ignored. */
void net_set_preclosing_flag(conn_t *c, const char *reason);

/* Closes the connection immediately and notifies the session layer. */
void net_close(conn_t *c, const char *reason);

#endif /* NET_H */
