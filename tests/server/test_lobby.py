"""Part 4: lobby and rooms - RoomsMsg, JoinMsg, LeaveMsg, ReadyMsg, ReadyCancelMsg, CorrectQuitMsg."""
import pytest

ACK = "PKR;AckMsg"
ERR_FORMAT = "PKR;ErrorMsg;1;invalid message format"
ERR_STATE = "PKR;ErrorMsg;2;message not allowed in this state"
ROOMS = "2000 3 10 20\n1000 2 5 10\n"  # room 1: max 3 players, room 2: max 2 players


@pytest.fixture
def lobby(server, tmp_path):
    """Server with the two rooms from ROOMS."""
    rooms = tmp_path / "rooms.conf"
    rooms.write_text(ROOMS)
    return server("--rooms-file", rooms)


def join(c, room_id):
    c.send(f"PKR;JoinMsg;{room_id}\n".encode())
    assert c.recv_msg() == ACK


def info(room_id, *seats):
    return f"PKR;RoomInfoMsg;{room_id};" + ",".join(seats)


def test_room_list_shows_rooms_and_player_counts(lobby):
    a = lobby.login("ann")
    a.send(b"PKR;RoomsMsg\n")
    assert a.recv_msg() == "PKR;RoomListMsg;1:0:3:WAIT:2000:10:20,2:0:2:WAIT:1000:5:10"
    join(a, 1)
    assert a.recv_msg() == info(1, "ann:0")
    a.send(b"PKR;RoomsMsg\n")
    assert a.recv_msg() == "PKR;RoomListMsg;1:1:3:WAIT:2000:10:20,2:0:2:WAIT:1000:5:10"


def test_lobby_msgs_require_login(lobby):
    c = lobby.connect()
    for msg in [b"PKR;RoomsMsg\n", b"PKR;JoinMsg;1\n"]:
        c.send(msg)
        assert c.recv_msg() == ERR_STATE


def test_join_sends_room_info_to_everyone_in_room(lobby):
    a, b = lobby.login("ann"), lobby.login("bob")
    join(a, 1)
    assert a.recv_msg() == info(1, "ann:0")
    join(b, 1)
    assert b.recv_msg() == info(1, "ann:0", "bob:0")
    assert a.recv_msg() == info(1, "ann:0", "bob:0")


@pytest.mark.parametrize("room_id, error", [
    ("abc", ERR_FORMAT),
    ("01", ERR_FORMAT),          # leading zero
    ("-1", ERR_FORMAT),          # sign
    ("", ERR_FORMAT),
    ("1234567890", ERR_FORMAT),  # more than 9 digits
    ("0", "PKR;ErrorMsg;4;room not found"),
    ("3", "PKR;ErrorMsg;4;room not found"),
])
def test_invalid_join_is_rejected(lobby, room_id, error):
    a = lobby.login("ann")
    a.send(f"PKR;JoinMsg;{room_id}\n".encode())
    assert a.recv_msg() == error


def test_full_room_rejects_join(lobby):
    a, b, c = lobby.login("ann"), lobby.login("bob"), lobby.login("cid")
    join(a, 2)
    join(b, 2)
    c.send(b"PKR;JoinMsg;2\n")
    assert c.recv_msg() == "PKR;ErrorMsg;4;room is full"


def test_join_only_without_room(lobby):
    a = lobby.login("ann")
    join(a, 1)
    assert a.recv_msg() == info(1, "ann:0")
    a.send(b"PKR;JoinMsg;2\n")
    assert a.recv_msg() == ERR_STATE


def test_leave_keeps_seat_order(lobby):
    a, b, c = lobby.login("ann"), lobby.login("bob"), lobby.login("cid")
    for player in (a, b, c):
        join(player, 1)
    a.send(b"PKR;LeaveMsg\n")
    # ann: ann / ann,bob / ann,bob,cid, then the answer to LeaveMsg
    assert [a.recv_msg() for _ in range(4)][-1] == ACK
    join(a, 1)  # ann comes back to the last seat
    expected = info(1, "bob:0", "cid:0", "ann:0")
    assert a.recv_msg() == expected
    # bob: ann,bob / ann,bob,cid / bob,cid / bob,cid,ann
    assert [b.recv_msg() for _ in range(4)] == [
        info(1, "ann:0", "bob:0"), info(1, "ann:0", "bob:0", "cid:0"),
        info(1, "bob:0", "cid:0"), expected,
    ]

    a.send(b"PKR;LeaveMsg\n")
    assert a.recv_msg() == ACK
    a.send(b"PKR;LeaveMsg\n")  # no room any more
    assert a.recv_msg() == ERR_STATE


def test_ready_and_cancel(lobby):
    a = lobby.login("ann")
    a.send(b"PKR;ReadyMsg\n")  # not in a room
    assert a.recv_msg() == ERR_STATE
    join(a, 1)
    assert a.recv_msg() == info(1, "ann:0")

    a.send(b"PKR;ReadyMsg\n")
    assert a.recv_msg() == ACK
    assert a.recv_msg() == info(1, "ann:1")
    # LOBBY_READY: only ReadyCancelMsg (and PongMsg) are allowed
    for msg in [b"PKR;ReadyMsg\n", b"PKR;LeaveMsg\n"]:
        a.send(msg)
        assert a.recv_msg() == ERR_STATE
    a.send(b"PKR;PongMsg\n")  # valid, but does not reset the counter (2 errors so far)

    a.send(b"PKR;ReadyCancelMsg\n")
    assert a.recv_msg() == ACK
    assert a.recv_msg() == info(1, "ann:0")
    a.send(b"PKR;ReadyCancelMsg\n")  # LOBBY_WAITING again
    assert a.recv_msg() == ERR_STATE


def test_all_players_ready_is_detected(lobby):
    a, b = lobby.login("ann"), lobby.login("bob")
    join(a, 2)
    join(b, 2)
    for player in (a, b):
        player.send(b"PKR;ReadyMsg\n")
    lobby.wait_for_log("room 2: all 2 players ready")


def test_disconnect_in_room_frees_seat_and_nick(lobby):
    a, b = lobby.login("ann"), lobby.login("bob")
    join(a, 1)
    join(b, 1)
    b.send(b"PKR;ReadyMsg\n")
    assert b.recv_msg() == info(1, "ann:0", "bob:0")
    assert b.recv_msg() == ACK
    b.close()
    # ann: ann:0 / ann,bob / bob ready / bob gone
    assert [a.recv_msg() for _ in range(4)][-1] == info(1, "ann:0")
    lobby.wait_for_log("player 'bob' logged out")
    lobby.login("bob")


def test_correct_quit_leaves_room_and_closes(lobby):
    a, b = lobby.login("ann"), lobby.login("bob")
    join(a, 1)
    join(b, 1)
    assert b.recv_msg() == info(1, "ann:0", "bob:0")
    b.send(b"PKR;CorrectQuitMsg\n")
    assert b.recv_msg() == ACK
    assert b.wait_closed(timeout=2)
    assert [a.recv_msg() for _ in range(3)][-1] == info(1, "ann:0")
    lobby.wait_for_log("correct quit")


def test_correct_quit_only_when_logged_in(lobby):
    c = lobby.connect()
    c.send(b"PKR;CorrectQuitMsg\n")
    assert c.recv_msg() == ERR_STATE
    c.send(b"PKR;NicknameMsg;ann\n")
    assert c.recv_msg() == "PKR;NicknameOkMsg"
    c.send(b"PKR;CorrectQuitMsg\n")
    assert c.recv_msg() == ACK
    assert c.wait_closed(timeout=2)
