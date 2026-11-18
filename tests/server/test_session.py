"""Part 3: protocol parser and session automaton - login, ErrorMsg 1/2/3, invalid msg counter."""
import time

import pytest

OK = "PKR;NicknameOkMsg"
ERR_FORMAT = "PKR;ErrorMsg;1;invalid message format"
ERR_STATE = "PKR;ErrorMsg;2;message not allowed in this state"
ERR_NICK = "PKR;ErrorMsg;3;invalid nickname"
ERR_TAKEN = "PKR;ErrorMsg;3;nickname taken"


def login(srv, nick):
    c = srv.connect()
    c.send(f"PKR;NicknameMsg;{nick}\n".encode())
    assert c.recv_msg() == OK
    return c


@pytest.mark.parametrize("nick", ["abc", "Honza_99", "a" * 16])
def test_valid_nickname_is_accepted(server, nick):
    login(server(), nick)


@pytest.mark.parametrize("nick", ["ab", "a" * 17, "ho nza", "honza!", ""])
def test_invalid_nickname_is_rejected(server, nick):
    c = server().connect()
    c.send(f"PKR;NicknameMsg;{nick}\n".encode())
    assert c.recv_msg() == ERR_NICK
    # still CONNECTED, a valid nick can be tried again
    c.send(b"PKR;NicknameMsg;honza\n")
    assert c.recv_msg() == OK


def test_taken_nickname_is_freed_after_logout(server):
    srv = server()
    c1 = login(srv, "honza")
    c2 = srv.connect()
    c2.send(b"PKR;NicknameMsg;honza\n")
    assert c2.recv_msg() == ERR_TAKEN
    c2.send(b"PKR;NicknameMsg;Honza\n")  # case-sensitive, a different nick
    assert c2.recv_msg() == OK

    c1.close()
    srv.wait_for_log("player 'honza' logged out")
    login(srv, "honza")


@pytest.mark.parametrize("msg", [
    b"PKR;FooMsg\n",                     # unknown name
    b"PKR;nicknamemsg;honza\n",          # names are case-sensitive
    b"PKR;NicknameMsg\n",                # missing argument
    b"PKR;NicknameMsg;honza;x\n",        # extra argument
    b"PKR;PongMsg;\n",                   # empty extra argument
    b"PKR;\n",                           # no name
    b"PKR;NicknameMsg;a;b;c;d;e;f\n",    # many fields
])
def test_invalid_format_gets_error_1(server, msg):
    c = server().connect()
    c.send(msg)
    assert c.recv_msg() == ERR_FORMAT


def test_msg_in_wrong_state_gets_error_2(server):
    c = login(server(), "honza")
    c.send(b"PKR;NicknameMsg;petr\n")
    assert c.recv_msg() == ERR_STATE
    # a malformed msg is a format error, not a state error
    c.send(b"PKR;NicknameMsg\n")
    assert c.recv_msg() == ERR_FORMAT


def test_third_invalid_msg_in_a_row_closes_connection(server):
    srv = server()
    c = srv.connect()
    c.send(b"PKR;FooMsg\nPKR;NicknameMsg;ab\nPKR;PongMsg\nPKR;NicknameMsg\nPKR;NicknameMsg;honza\n")
    assert c.recv_msg() == ERR_FORMAT
    assert c.recv_msg() == ERR_NICK
    # PongMsg is valid, but does not reset the counter
    assert c.recv_msg() == ERR_FORMAT
    # the last msg would be valid, but the connection is already closing
    assert c.recv_msg() is None
    srv.wait_for_log("too many invalid msgs")


def test_valid_msg_resets_invalid_counter(server):
    c = server().connect()
    c.send(b"PKR;FooMsg\nPKR;FooMsg\nPKR;NicknameMsg;honza\nPKR;FooMsg\nPKR;FooMsg\n")
    assert [c.recv_msg() for _ in range(5)] == [ERR_FORMAT, ERR_FORMAT, OK, ERR_FORMAT, ERR_FORMAT]
    assert not c.wait_closed(timeout=0.3)


def test_invalid_msgs_do_not_count_as_activity(server):
    srv = server("--ping-interval", "1", "--silence-timeout", "2")
    c = srv.connect()
    start = time.monotonic()
    for _ in range(2):  # two only, the third would close the connection
        time.sleep(0.7)
        c.send(b"PKR;FooMsg\n")
    assert c.wait_closed(timeout=2)
    assert time.monotonic() - start < 2.8  # silence counted from connecting, not from the msgs
    srv.wait_for_log("silence timeout")
