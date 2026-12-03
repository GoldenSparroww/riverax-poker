"""Part 7: DISCONNECTED, ReconnectMsg / StateMsg, the reconnect timeout and ForcedQuitMsg.

All tests play heads-up in room 1 with --seed 7: ann is the dealer (small blind) and on turn
first, ann has 6S,4C, bob 5H,QD (see test_game.py).
"""
import socket

import pytest

from test_game import ACK, game, opening  # noqa: F401 (game is a fixture)

# no PingMsg during the tests, a silent client is not closed
QUIET = ("--ping-interval", "30", "--silence-timeout", "60")
STATE_PREFLOP = "1;10;20;ann;ann;30;;{cards};ann:1990:10:{ann},bob:1980:20:{bob}"


def reconnect(t, nick):
    """A new connection of the player sends ReconnectMsg, returns the StateMsg it gets."""
    c = t.srv.connect()
    c.send(f"PKR;ReconnectMsg;{nick}\n".encode())
    t.clients[nick] = c
    return t.next(nick)


def test_reconnect_restores_the_state(game):
    t = game(1, ["ann", "bob"], *QUIET)
    opening(t)

    # bob (not on turn) loses the connection, the game goes on
    t.clients.pop("bob").close()
    assert t.next("ann") == "PKR;DisconnectMsg;bob"

    assert reconnect(t, "bob") == "PKR;StateMsg;" + STATE_PREFLOP.format(
        cards="5H,QD", ann="ACTIVE", bob="ACTIVE"
    )
    assert t.next("ann") == "PKR;ReconnectedMsg;bob"
    # bob plays on with the new connection
    assert t.act("ann", "CALL") == "PKR;PlayerActionMsg;ann;CALL;20;1980;40"
    assert t.all_next() == "PKR;YourTurnMsg;bob;0;40;30"
    t.act("bob", "CHECK")


def test_game_waits_for_disconnected_player_on_turn(game):
    t = game(1, ["ann", "bob"], "--turn-timeout", "1", *QUIET)
    opening(t, timeout=1)

    # ann is on turn: no auto fold while she is away
    t.clients.pop("ann").close()
    assert t.next("bob") == "PKR;DisconnectMsg;ann"
    with pytest.raises(socket.timeout):
        t.clients["bob"].recv_msg(timeout=1.5)

    # bob reconnects too: ann is DISC (still on turn), there is no YourTurnMsg for bob
    t.clients.pop("bob").close()
    t.srv.wait_for_log("'bob' disconnected")
    assert reconnect(t, "bob") == "PKR;StateMsg;" + STATE_PREFLOP.format(
        cards="5H,QD", ann="DISC", bob="ACTIVE"
    )

    # ann is back, everyone gets a new YourTurnMsg with the full turn timer
    state = reconnect(t, "ann")
    assert state == "PKR;StateMsg;" + STATE_PREFLOP.format(
        cards="6S,4C", ann="ACTIVE", bob="ACTIVE"
    )
    assert t.next("bob") == "PKR;ReconnectedMsg;ann"
    assert t.all_next() == "PKR;YourTurnMsg;ann;10;40;1"
    # the timer runs again
    assert t.all_next() == "PKR;PlayerActionMsg;ann;FOLD;10;1990;30"


def test_reconnect_in_the_pause_between_hands(game):
    t = game(1, ["ann", "bob"], "--hand-pause", "2", *QUIET)
    opening(t)

    # bob is away, ann folds: bob wins the blinds, the pause between hands starts
    t.clients.pop("bob").close()
    assert t.next("ann") == "PKR;DisconnectMsg;bob"
    t.act("ann", "FOLD")
    assert t.next("ann") == "PKR;HandEndMsg;0;bob:30;"

    # back in the pause: pot and bets are 0 (the client goes to HAND_FINISH), nobody on turn
    assert reconnect(t, "bob") == (
        "PKR;StateMsg;1;10;20;ann;;0;;5H,QD;ann:1990:0:FOLDED,bob:2010:0:ACTIVE"
    )
    assert t.next("ann") == "PKR;ReconnectedMsg;bob"
    # after the pause the next hand comes as usual (HAND_FINISH -> HAND_WAITING)
    for nick in t.clients:
        assert t.next(nick).startswith("PKR;NewHandMsg;bob;ann:1990,bob:2010;")


def test_reconnect_timeout_removes_the_player(game):
    t = game(1, ["ann", "bob"], "--reconnect-timeout", "1", *QUIET)
    opening(t)

    t.clients.pop("bob").close()
    assert t.next("ann") == "PKR;DisconnectMsg;bob"
    assert t.next("ann") == "PKR;PlayerRemovedMsg;bob"
    assert t.next("ann") == "PKR;HandEndMsg;0;ann:30;"
    assert t.next("ann") == "PKR;GameEndMsg;ann"
    assert t.next("ann") == "PKR;GameEndedMsg"
    t.srv.wait_for_log("'bob' did not reconnect in time")

    # too late to reconnect, the nick is free again
    assert reconnect(t, "bob") == "PKR;ErrorMsg;6;nothing to reconnect"
    t.srv.login("bob")


def test_invalid_reconnect_and_forced_quit(game):
    t = game(1, ["ann", "bob"], *QUIET)
    opening(t)
    t.clients.pop("bob").close()
    assert t.next("ann") == "PKR;DisconnectMsg;bob"

    # nobody to reconnect: unknown nick, invalid nick, a connected player
    for nick in ["cid", "a", "ann"]:
        c = t.srv.connect()
        c.send(f"PKR;ReconnectMsg;{nick}\n".encode())
        assert c.recv_msg() == "PKR;ErrorMsg;6;nothing to reconnect"

    # the nick of a DISCONNECTED player is taken
    c = t.srv.connect()
    c.send(b"PKR;NicknameMsg;bob\n")
    assert c.recv_msg() == "PKR;ErrorMsg;3;nickname taken"

    # ForcedQuitMsg only in a game
    cid = t.srv.login("cid")
    cid.send(b"PKR;ForcedQuitMsg\n")
    assert cid.recv_msg() == "PKR;ErrorMsg;2;message not allowed in this state"


def test_forced_quit_returns_to_the_lobby(game):
    t = game(1, ["ann", "bob"], *QUIET)
    opening(t)

    # bob (not on turn) quits: ann wins the hand and the game
    t.send("bob", "ForcedQuitMsg")
    assert t.next("bob") == ACK
    assert t.next("ann") == "PKR;PlayerRemovedMsg;bob"
    assert t.next("ann") == "PKR;HandEndMsg;0;ann:30;"
    assert t.next("ann") == "PKR;GameEndMsg;ann"
    assert t.next("ann") == "PKR;GameEndedMsg"

    # bob got nothing more from the game and is in the lobby (RoomsMsg is allowed there)
    t.send("bob", "RoomsMsg")
    assert t.next("bob").startswith("PKR;RoomListMsg;")


def test_disconnected_player_is_logged_out_at_the_game_end(game):
    t = game(1, ["ann", "bob"], *QUIET)
    opening(t)
    t.clients.pop("bob").close()
    assert t.next("ann") == "PKR;DisconnectMsg;bob"

    # ann quits, the game ends with only the DISCONNECTED bob left
    t.send("ann", "ForcedQuitMsg")
    assert t.next("ann") == ACK
    t.srv.wait_for_log("'bob' logged out (disconnected at the game end)")
    t.srv.login("bob")
