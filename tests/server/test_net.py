"""Part 2: networking layer - framing, invalid data, ping, silence timeout, player limit."""
import signal
import socket
import time

import pytest

PING = "PKR;PingMsg"


def test_ping_is_sent_and_pong_keeps_connection(server):
    srv = server("--ping-interval", "1", "--silence-timeout", "2")
    c = srv.connect()
    # four pings take longer than the silence timeout, answering keeps the connection alive
    for _ in range(4):
        assert c.recv_msg(timeout=3) == PING
        c.send(b"PKR;PongMsg\n")
    assert not c.wait_closed(timeout=0.3)


def test_silent_client_is_disconnected(server):
    srv = server("--ping-interval", "1", "--silence-timeout", "2")
    c = srv.connect()
    start = time.monotonic()
    assert c.recv_msg(timeout=3) == PING
    assert c.wait_closed(timeout=3)
    assert time.monotonic() - start >= 1.5
    srv.wait_for_log("silence timeout")


def test_fragmented_and_batched_msgs(server):
    srv = server()
    c = srv.connect()
    # one msg split into parts, '\r' and '\n' in different parts, several msgs in one part
    parts = [b"PKR;Po", b"ngMsg\r", b"\nPKR;Nickname", b"Msg;hon", b"za\r", b"\nPKR;NicknameMsg;petr\nPK", b"R;PongMsg\n"]
    for part in parts:
        c.send(part)
        time.sleep(0.05)
    assert c.recv_msg() == "PKR;NicknameOkMsg"
    assert c.recv_msg() == "PKR;ErrorMsg;2;message not allowed in this state"  # already logged in
    srv.wait_for_log("received 'PKR;PongMsg'")
    assert srv.log_text().count("received 'PKR;PongMsg'") == 2
    assert not c.wait_closed(timeout=0.3)


def test_longest_allowed_msg_is_accepted(server):
    srv = server()
    c = srv.connect()
    msg = b"PKR;" + b"A" * (512 - 5) + b"\n"  # 512 bytes including '\n'
    assert len(msg) == 512
    c.send(msg)
    # passes the network layer, the parser does not know the msg name
    assert c.recv_msg() == "PKR;ErrorMsg;1;invalid message format"
    assert not c.wait_closed(timeout=0.3)


@pytest.mark.parametrize("data", [
    b"GET / HTTP/1.1\r\n",               # foreign protocol
    b"PKX;PongMsg\n",                    # wrong prefix
    b"\n",                               # empty msg
    b"PKR\n",                            # incomplete prefix
    b"PKR;Pong\xffMsg\n",                # non-ASCII byte
    b"PKR;Pong\tMsg\n",                  # control character
    b"PKR;Po\rngMsg\n",                  # '\r' not right before '\n'
    b"PKR;" + b"A" * (512 - 4) + b"\n",  # 513 bytes including '\n'
    b"PKR;" + b"A" * 600,                # too long without '\n'
    b"XYZ",                              # wrong prefix detected before '\n' arrives
    b"PKR;PongMsg\nPKR;A\nGARBAGE\n",    # valid msgs followed by garbage
])
def test_invalid_data_disconnects_immediately(server, data):
    srv = server()  # default ping 5 s, silence 15 s - closing within 2 s is not a timeout
    c = srv.connect()
    c.send(data)
    assert c.wait_closed(timeout=2)
    srv.wait_for_log("invalid data")


def test_server_full_rejects_with_error(server):
    srv = server("--max-players", "2")
    c1, c2 = srv.connect(), srv.connect()
    srv.wait_for_log("conn #2")
    c3 = srv.connect()
    assert c3.recv_msg() == "PKR;ErrorMsg;5;server is full"
    assert c3.wait_closed(timeout=2)

    # a freed slot can be used again
    c1.close()
    srv.wait_for_log("conn #1 (127.0.0.1")
    srv.wait_for_log("closed by peer")
    c4 = srv.connect()
    c4.send(b"PKR;PongMsg\n")
    assert not c4.wait_closed(timeout=0.3)
    assert not c2.wait_closed(timeout=0.1)


def test_slow_reader_is_disconnected(server):
    """A client that never reads fills its output buffer and is closed, the others go on."""
    srv = server()
    ann = srv.login("ann")

    # slow asks for the room list again and again, but never reads the answers
    slow = socket.socket()
    slow.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
    slow.connect(("127.0.0.1", srv.port))
    slow.sendall(b"PKR;NicknameMsg;slow\n")
    srv.wait_for_log("logged in as 'slow'")
    try:
        for _ in range(500):
            slow.sendall(b"PKR;RoomsMsg\n" * 1000)
            if "output buffer full" in srv.log_text():
                break
    except OSError:
        pass  # the server closed the connection in the middle of sending
    srv.wait_for_log("closed: output buffer full (client does not read)")
    srv.wait_for_log("player 'slow' logged out")
    slow.close()

    # the server still serves the others
    ann.send(b"PKR;RoomsMsg\n")
    assert ann.recv_msg().startswith("PKR;RoomListMsg;")


def test_sigterm_stops_server_cleanly(server):
    srv = server()
    c = srv.connect()
    srv.wait_for_log("conn #1")
    srv.proc.send_signal(signal.SIGTERM)
    assert srv.proc.wait(timeout=5) == 0
    assert c.wait_closed(timeout=2)
    log = srv.log_text()
    assert "server shutdown" in log
    assert "server stopped" in log
