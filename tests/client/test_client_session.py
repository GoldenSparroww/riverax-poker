"""Client part 2: sessions without a window play against the real server (or a fake one)."""
import random
import socket
import threading
import time

import pytest

from connection import EVENT_LOST, ConnectionEvent
from session import Session, State, find_login_input_error

ROOMS = "2000 2 10 20\n1000 3 5 10\n"  # room 1: heads-up, room 2: three players


def run_sessions_until(sessions, condition, timeout=10):
    """Does what the GUI does: lets the sessions process events until condition() is true."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for session in sessions:
            session.process_connection_events()
        if condition():
            return
        time.sleep(0.005)
    raise AssertionError(f"not reached, states: {[(s.nick, s.state, s.notice) for s in sessions]}")


def simulate_lost_connection(session):
    old_connection = session.connection
    old_connection.close_connection()
    old_connection.thread.join()
    session.events.put(ConnectionEvent(old_connection, EVENT_LOST, reason="test"))


@pytest.fixture
def play(server, tmp_path):
    """Starts a server and logs the players in, in the given room they are ready = the game runs."""
    rooms = tmp_path / "rooms.conf"
    rooms.write_text(ROOMS)
    sessions = []

    def start(nicks, *server_args, room_id=None):
        srv = server("--rooms-file", rooms, "--seed", "7", "--hand-pause", "0", *server_args)
        for nick in nicks:
            session = Session()
            sessions.append(session)
            session.start_login("127.0.0.1", srv.port, nick)
            run_sessions_until([session], lambda: len(session.rooms) == 2)
        if room_id is not None:
            start_game_in_room(sessions, room_id)
        return srv, sessions

    yield start
    for session in sessions:
        session.close_for_exit()


def start_game_in_room(sessions, room_id):
    for session in sessions:
        session.request_join_room(room_id)
        run_sessions_until(sessions, lambda: any(n == session.nick for n, _ in session.room_members))
    for session in sessions:
        session.request_ready()
    run_sessions_until(sessions, lambda: all(s.game and s.game.nick_on_turn for s in sessions))


def test_hand_and_return_to_the_lobby(play):
    _, (ann, bob) = play(["ann", "bob"], "--hand-pause", "1", room_id=1)
    assert ann.state == State.HAND_DECISION and bob.state == State.HAND_WAITING
    assert ann.game.my_cards == ["6S", "4C"] and bob.game.my_cards == ["5H", "QD"]
    assert ann.game.list_my_allowed_actions() == ["FOLD", "CALL", "RAISE"]
    assert ann.game.find_raise_amount_error("39") and not ann.game.find_raise_amount_error("40")
    assert ann.game.find_raise_amount_error("2001") and not ann.game.find_raise_amount_error("2000")

    # not on turn: nothing is sent
    bob.request_action("CALL")
    assert not bob.pending_requests

    # the state changes after the confirmation, not by the click
    ann.request_action("RAISE", 60)
    assert ann.state == State.HAND_DECISION and not ann.can_send_request("ActionMsg")
    run_sessions_until([ann, bob], lambda: bob.state == State.HAND_DECISION)
    assert bob.game.pot == 80 and bob.game.to_call == 40

    bob.request_action("FOLD")
    run_sessions_until([ann, bob], lambda: ann.state == bob.state == State.HAND_FINISH)
    for session in (ann, bob):
        assert [p.stack for p in session.game.players.values()] == [2020, 1980]

    bob.request_leave_game()
    run_sessions_until([ann, bob], lambda: ann.state == bob.state == State.LOBBY_WAITING)
    assert ann.notice == "Game over, you won!" and ann.room_id is None


def test_random_games_without_any_error(play):
    """Everything the client offers must be accepted, two games in a row without a restart."""
    _, sessions = play(["ann", "bob", "cid"], room_id=2)
    rng = random.Random(1)

    for game_number in range(2):
        if game_number > 0:
            start_game_in_room(sessions, 2)

        def play_random_action_until_game_ends():
            for s in sessions:
                assert s.invalid_message_count == 0 and "Invalid action" not in s.notice
                if s.can_send_request("ActionMsg"):
                    action = rng.choice(s.game.list_my_allowed_actions())
                    lowest, highest = s.game.my_lowest_raise, s.game.my_all_in_amount
                    s.request_action(
                        action, rng.randint(lowest, highest) if action == "RAISE" else None
                    )
            return all(s.state == State.LOBBY_WAITING for s in sessions)

        run_sessions_until(sessions, play_random_action_until_game_ends, timeout=60)
        assert sum(s.notice == "Game over, you won!" for s in sessions) == 1
        run_sessions_until(sessions, lambda: not any(s.pending_requests for s in sessions))


def test_lost_connection_in_a_game_is_restored(play):
    _, (ann, bob) = play(["ann", "bob"], room_id=1)
    old_game = ann.game
    simulate_lost_connection(ann)
    run_sessions_until([ann, bob], lambda: ann.state == State.DISCONNECTED)
    run_sessions_until([ann, bob], lambda: ann.state == State.HAND_DECISION)
    assert ann.game is not old_game
    assert ann.game.my_cards == ["6S", "4C"] and ann.game.pot == 30
    assert bob.game.event_log[-2:] == ["ann lost the connection", "ann is back"]
    ann.request_action("CALL")
    run_sessions_until([ann, bob], lambda: bob.state == State.HAND_DECISION)


def test_crashed_client_comes_back_with_the_same_nick(play):
    srv, (ann, bob) = play(["ann", "bob"], room_id=1)
    ann.close_for_exit()
    run_sessions_until([bob], lambda: bob.game.players["ann"].is_disconnected)
    new_ann = Session()
    new_ann.start_login("127.0.0.1", srv.port, "ann")
    run_sessions_until([new_ann, bob], lambda: new_ann.state == State.HAND_DECISION)
    assert new_ann.game.my_cards == ["6S", "4C"]
    new_ann.close_for_exit()


def test_lost_connection_after_the_game_is_over_leads_to_the_lobby(play):
    srv, (ann, bob) = play(["ann", "bob"], "--reconnect-timeout", "1", room_id=1)
    simulate_lost_connection(ann)
    run_sessions_until([bob], lambda: bob.state == State.LOBBY_WAITING)
    run_sessions_until([ann], lambda: ann.state == State.LOBBY_WAITING)
    assert "already over" in ann.notice


def test_lost_connection_in_the_lobby_is_restored(play):
    _, (ann,) = play(["ann"])
    simulate_lost_connection(ann)
    run_sessions_until([ann], lambda: ann.state == State.DISCONNECTED)
    run_sessions_until([ann], lambda: ann.state == State.LOBBY_WAITING)


def test_used_nick_and_stopped_server(play):
    srv, (ann,) = play(["ann"])
    other = Session()
    other.start_login("127.0.0.1", srv.port, "ann")
    run_sessions_until([other], lambda: other.state == State.OFFLINE)
    assert "already used" in other.notice

    ann.recovery_timeout_s = 0.5
    srv.proc.terminate()
    run_sessions_until([ann], lambda: ann.state == State.OFFLINE)
    assert "long time" in ann.notice


@pytest.mark.parametrize("data", [
    bytes(range(256)) * 20,                       # foreign data
    b"PKR;AckMsg\nPKR;HelloMsg\nPKR;BustedMsg\n",  # 3x invalid: wrong reply, format, state
])
def test_invalid_server_is_disconnected(data):
    with socket.create_server(("127.0.0.1", 0)) as listener:
        session_closed = threading.Event()

        def send_data_and_wait():
            conn, _ = listener.accept()
            with conn:
                conn.sendall(data)
                session_closed.wait(timeout=10)

        threading.Thread(target=send_data_and_wait, daemon=True).start()
        session = Session()
        session.start_login("127.0.0.1", listener.getsockname()[1], "ann")
        run_sessions_until([session], lambda: session.state == State.OFFLINE)
        session_closed.set()
        assert "invalid" in session.notice


@pytest.mark.parametrize("host, port, nick", [
    ("", "10000", "ann"), ("my host", "10000", "ann"), ("localhost", "0", "ann"),
    ("localhost", "65536", "ann"), ("localhost", "-1", "ann"), ("localhost", "x", "ann"),
    ("localhost", "10000", "an"), ("localhost", "10000", "a;b;c"),
    ("localhost", "10000", "žofie"),
])
def test_invalid_login_inputs(host, port, nick):
    assert find_login_input_error(host, port, nick) is not None
    assert find_login_input_error("localhost", "10000", "ann_1") is None
