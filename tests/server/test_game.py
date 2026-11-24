"""Part 6: the game - start, blinds, actions, streets, showdown, side pots, timeouts, game end.

With --seed 7 the first deck is (see --debug-print-deck):
5H,6S,QD,4C,5D,JD,AC,7H,5C,8D,TH,...
The cards are dealt one at a time starting left of the dealer, the board follows (no burns).
"""
import pytest

ACK = "PKR;AckMsg"
ROOMS = "2000 2 10 20\n2000 3 10 20\n"  # room 1: heads-up, room 2: three players
SEED = "7"


class Table:
    """Players of one room, logged in and ready, the game has started."""

    def __init__(self, srv, room_id, nicks):
        self.srv = srv
        self.clients = {}
        for nick in nicks:
            c = srv.login(nick)
            c.send(f"PKR;JoinMsg;{room_id}\n".encode())
            self.clients[nick] = c
        for c in self.clients.values():
            c.send(b"PKR;ReadyMsg\n")
        # skip the lobby msgs (tested in test_lobby.py), the game starts with GameStartMsg
        self.start = {}
        for nick, c in self.clients.items():
            while not (msg := self.next(nick)).startswith("PKR;GameStartMsg;"):
                assert msg == ACK or msg.startswith("PKR;RoomInfoMsg;"), msg
            self.start[nick] = msg

    def next(self, nick):
        """The next msg of the player, PingMsg is skipped."""
        while (msg := self.clients[nick].recv_msg()) == "PKR;PingMsg":
            pass
        return msg

    def all_next(self, nicks=None):
        """The next msg of every player (they must all get the same one)."""
        msgs = {nick: self.next(nick) for nick in (nicks or self.clients)}
        assert len(set(msgs.values())) == 1, msgs
        return next(iter(msgs.values()))

    def send(self, nick, msg):
        self.clients[nick].send(f"PKR;{msg}\n".encode())

    def act(self, nick, action):
        """Sends a valid action, returns the PlayerActionMsg everyone gets."""
        self.send(nick, f"ActionMsg;{action}")
        assert self.next(nick) == ACK
        return self.all_next()


@pytest.fixture
def game(server, tmp_path):
    rooms = tmp_path / "rooms.conf"
    rooms.write_text(ROOMS)

    def start(room_id, nicks, *args, seed=SEED):
        srv = server("--rooms-file", rooms, "--seed", seed, "--hand-pause", "0", *args)
        return Table(srv, room_id, nicks)

    return start


def opening(table, timeout=30):
    """Blinds and the first turn of a heads-up hand with ann as the dealer (seed 7)."""
    assert table.all_next() == "PKR;PlayerActionMsg;ann;SB;10;1990;10"
    assert table.all_next() == "PKR;PlayerActionMsg;bob;BB;20;1980;30"
    assert table.all_next() == f"PKR;YourTurnMsg;ann;10;40;{timeout}"


def test_game_start_deals_own_cards_and_blinds(game):
    t = game(1, ["ann", "bob"])
    # bob (left of the dealer) gets the 1st and 3rd card, ann the 2nd and 4th
    assert t.start["ann"] == "PKR;GameStartMsg;ann;ann:2000,bob:2000;6S,4C"
    assert t.start["bob"] == "PKR;GameStartMsg;ann;ann:2000,bob:2000;5H,QD"
    opening(t)

    # the room is running: listed as GAME, nobody can join
    cid = t.srv.login("cid")
    cid.send(b"PKR;RoomsMsg\n")
    assert cid.recv_msg() == "PKR;RoomListMsg;1:2:2:GAME:2000:10:20,2:0:3:WAIT:2000:10:20"
    cid.send(b"PKR;JoinMsg;1\n")
    assert cid.recv_msg() == "PKR;ErrorMsg;4;game already running"


def test_protocol_example_raise_and_fold(game):
    """The example from protocol.md, section 5."""
    t = game(1, ["ann", "bob"])
    opening(t)
    assert t.act("ann", "RAISE;60") == "PKR;PlayerActionMsg;ann;RAISE;60;1940;80"
    assert t.all_next() == "PKR;YourTurnMsg;bob;40;100;30"
    assert t.act("bob", "FOLD") == "PKR;PlayerActionMsg;bob;FOLD;20;1980;80"
    # the uncalled 40 goes back to ann as a part of her win
    assert t.all_next() == "PKR;HandEndMsg;0;ann:80;"
    # the dealer moves to bob, the stacks are before the blinds
    assert t.next("ann").startswith("PKR;NewHandMsg;bob;ann:2020,bob:1980;")
    assert t.next("bob").startswith("PKR;NewHandMsg;bob;ann:2020,bob:1980;")
    assert t.all_next() == "PKR;PlayerActionMsg;bob;SB;10;1970;10"


def test_invalid_actions(game):
    t = game(1, ["ann", "bob"])
    opening(t)
    # not on turn: the dispatcher rejects it by the state
    t.send("bob", "ActionMsg;CALL")
    assert t.next("bob") == "PKR;ErrorMsg;2;message not allowed in this state"

    # wrong format, then an impossible move (ActionErrorMsg, ann stays on turn)
    t.send("ann", "ActionMsg;CALL;10")
    assert t.next("ann") == "PKR;ErrorMsg;1;invalid message format"
    t.send("ann", "ActionMsg;CHECK")
    assert t.next("ann") == "PKR;ActionErrorMsg;cannot check when there is a bet to call"
    t.act("ann", "CALL")  # a valid msg resets the counter of invalid msgs

    assert t.all_next() == "PKR;YourTurnMsg;bob;0;40;30"
    t.act("bob", "RAISE;40")
    assert t.all_next() == "PKR;YourTurnMsg;ann;20;60;30"
    t.send("ann", "ActionMsg;RAISE")
    assert t.next("ann") == "PKR;ErrorMsg;1;invalid message format"
    t.send("ann", "ActionMsg;RAISE;59")
    assert t.next("ann") == "PKR;ActionErrorMsg;raise is below the minimum"
    # the third invalid msg in a row closes the connection
    t.send("ann", "ActionMsg;RAISE;2001")
    assert t.next("ann") == "PKR;ActionErrorMsg;raise is bigger than your stack"
    assert t.clients["ann"].wait_closed(timeout=2)


def test_check_down_to_showdown(game):
    t = game(1, ["ann", "bob"])
    opening(t)
    t.act("ann", "CALL")
    assert t.all_next() == "PKR;YourTurnMsg;bob;0;40;30"  # the big blind may still raise
    t.act("bob", "CHECK")

    for board in ["5D,JD,AC", "5D,JD,AC,7H", "5D,JD,AC,7H,5C"]:
        assert t.all_next() == f"PKR;BoardMsg;{board}"
        # after the flop the seat after the dealer acts first (heads-up: the big blind)
        assert t.all_next() == "PKR;YourTurnMsg;bob;0;20;30"
        assert t.act("bob", "CHECK") == "PKR;PlayerActionMsg;bob;CHECK;0;1980;40"
        assert t.all_next() == "PKR;YourTurnMsg;ann;0;20;30"
        t.act("ann", "CHECK")

    # bob: three fives, ann: a pair of fives
    assert t.all_next() == "PKR;HandEndMsg;1;bob:40;ann:6S4C,bob:5HQD"
    assert t.next("ann").startswith("PKR;NewHandMsg;bob;ann:1980,bob:2020;")


def test_short_big_blind_still_sets_the_full_bet(game):
    t = game(1, ["ann", "bob"])
    opening(t)
    # hand 1: ann keeps 10 chips and loses the showdown (same cards as above)
    t.act("ann", "RAISE;1990")
    assert t.all_next() == "PKR;YourTurnMsg;bob;1970;3960;30"
    t.act("bob", "CALL")
    for _ in range(3):
        assert t.all_next().startswith("PKR;BoardMsg;")
        assert t.all_next() == "PKR;YourTurnMsg;bob;0;20;30"
        t.act("bob", "CHECK")
        assert t.all_next() == "PKR;YourTurnMsg;ann;0;20;30"
        t.act("ann", "CHECK")
    assert t.all_next() == "PKR;HandEndMsg;1;bob:3980;ann:6S4C,bob:5HQD"
    for nick in t.clients:
        assert t.next(nick).startswith("PKR;NewHandMsg;bob;ann:10,bob:3990;")

    # hand 2: ann posts only 10 as the big blind (all-in), bob must still call the full 20
    assert t.all_next() == "PKR;PlayerActionMsg;bob;SB;10;3980;10"
    assert t.all_next() == "PKR;PlayerActionMsg;ann;BB;10;0;20"
    assert t.all_next() == "PKR;YourTurnMsg;bob;10;40;30"
    assert t.act("bob", "CALL") == "PKR;PlayerActionMsg;bob;CALL;20;3970;30"
    for _ in range(3):
        assert t.all_next().startswith("PKR;BoardMsg;")
    # the uncalled 10 goes back to bob
    assert t.all_next().startswith("PKR;HandEndMsg;1;")


def test_turn_timeout_folds_or_checks(game):
    t = game(1, ["ann", "bob"], "--turn-timeout", "1")
    opening(t, timeout=1)
    # ann has 10 to call: auto fold
    assert t.all_next() == "PKR;PlayerActionMsg;ann;FOLD;10;1990;30"
    assert t.all_next() == "PKR;HandEndMsg;0;bob:30;"
    for nick in t.clients:
        assert t.next(nick).startswith("PKR;NewHandMsg;bob;ann:1990,bob:2010;")
    assert t.all_next() == "PKR;PlayerActionMsg;bob;SB;10;2000;10"
    assert t.all_next() == "PKR;PlayerActionMsg;ann;BB;20;1970;30"
    assert t.all_next() == "PKR;YourTurnMsg;bob;10;40;1"
    t.act("bob", "CALL")
    # ann (big blind) has nothing to call: auto check
    assert t.all_next() == "PKR;YourTurnMsg;ann;0;40;1"
    assert t.all_next() == "PKR;PlayerActionMsg;ann;CHECK;20;1970;40"
    assert t.all_next().startswith("PKR;BoardMsg;")
    t.srv.wait_for_log("'ann' turn timeout")


def test_all_in_runs_out_the_board_and_ends_the_game(game):
    t = game(1, ["ann", "bob"])
    opening(t)
    assert t.act("ann", "RAISE;2000") == "PKR;PlayerActionMsg;ann;RAISE;2000;0;2020"
    assert t.all_next() == "PKR;YourTurnMsg;bob;1980;3980;30"
    # calling more than the stack is not needed, CALL with a smaller stack is an all-in call
    assert t.act("bob", "CALL") == "PKR;PlayerActionMsg;bob;CALL;2000;0;4000"
    # nobody can act: the whole board without YourTurnMsg
    assert t.all_next() == "PKR;BoardMsg;5D,JD,AC"
    assert t.all_next() == "PKR;BoardMsg;5D,JD,AC,7H"
    assert t.all_next() == "PKR;BoardMsg;5D,JD,AC,7H,5C"
    assert t.all_next() == "PKR;HandEndMsg;1;bob:4000;ann:6S4C,bob:5HQD"
    assert t.all_next() == "PKR;GameEndMsg;bob"
    assert t.all_next() == "PKR;GameEndedMsg"

    # back in the lobby without a room, the room is empty and waits
    ann = t.clients["ann"]
    ann.send(b"PKR;RoomsMsg\n")
    assert t.next("ann") == "PKR;RoomListMsg;1:0:2:WAIT:2000:10:20,2:0:3:WAIT:2000:10:20"
    ann.send(b"PKR;JoinMsg;1\n")
    assert t.next("ann") == ACK


def test_leaving_player_loses_the_hand_and_the_game(game):
    t = game(1, ["ann", "bob"])
    opening(t)
    t.clients.pop("bob").close()
    assert t.all_next() == "PKR;PlayerRemovedMsg;bob"
    assert t.all_next() == "PKR;HandEndMsg;0;ann:30;"
    assert t.all_next() == "PKR;GameEndMsg;ann"
    assert t.all_next() == "PKR;GameEndedMsg"
    t.srv.wait_for_log("'bob' removed from the game")


def test_side_pot_and_busted(game):
    t = game(2, ["ann", "bob", "cid"], seed="4")
    nicks = list(t.clients)

    # hand 1, dealer ann, SB bob, BB cid; ann acts first. Cards (seed 4): bob 8S,2S,
    # cid QS,AS, ann 3D,JD; board QH,3H,KD,5S,7H
    t.all_next(), t.all_next()  # blinds
    assert t.all_next() == "PKR;YourTurnMsg;ann;20;40;30"
    t.act("ann", "RAISE;100")
    t.all_next()
    t.act("bob", "FOLD")
    t.all_next()
    t.act("cid", "CALL")
    for _ in range(3):
        t.all_next()  # BoardMsg
        for nick in ["cid", "ann"]:  # bob folded
            assert t.all_next() == f"PKR;YourTurnMsg;{nick};0;20;30"
            t.act(nick, "CHECK")
    # the folded bob does not show his cards
    assert t.all_next() == "PKR;HandEndMsg;1;cid:210;ann:3DJD,cid:QSAS"

    # hand 2, dealer bob, SB cid, BB ann; bob acts first. Cards (2nd deck of seed 4):
    # cid QC,3D, ann 4C,KC, bob 4H,7S; board KS,AC,8H,8C,JC
    for nick in nicks:
        assert t.next(nick).startswith("PKR;NewHandMsg;bob;ann:1900,bob:1990,cid:2110;")
    t.all_next(), t.all_next()  # blinds
    t.all_next()
    t.act("bob", "RAISE;1990")                                                   # all-in
    t.all_next()
    assert t.act("cid", "CALL") == "PKR;PlayerActionMsg;cid;CALL;1990;120;4000"  # has more
    t.all_next()
    assert t.act("ann", "CALL") == "PKR;PlayerActionMsg;ann;CALL;1900;0;5880"    # all-in call
    # only cid can act: no betting, the board is run out
    for _ in range(3):
        assert t.all_next().startswith("PKR;BoardMsg;")

    # main pot 3 x 1900 for everyone: ann (flush); side pot 2 x 90 only for bob and cid:
    # cid (eights, A K Q) beats bob (eights, A K J)
    assert t.all_next() == "PKR;HandEndMsg;1;ann:5700,cid:180;ann:4CKC,bob:4H7S,cid:QC3D"

    # bob has nothing left, ann and cid play on: BustedMsg only to bob, he keeps watching
    assert t.next("bob") == "PKR;BustedMsg"
    for nick in nicks:
        assert t.next(nick).startswith("PKR;NewHandMsg;cid;ann:5700,bob:0,cid:300;")
    # heads-up now: the dealer cid is the small blind and acts first, bob gets it all too
    assert t.all_next() == "PKR;PlayerActionMsg;cid;SB;10;290;10"
    assert t.all_next() == "PKR;PlayerActionMsg;ann;BB;20;5680;30"
    assert t.all_next() == "PKR;YourTurnMsg;cid;10;40;30"
    t.send("bob", "ActionMsg;FOLD")  # GAME_LOST: a spectator cannot play
    assert t.next("bob") == "PKR;ErrorMsg;2;message not allowed in this state"
