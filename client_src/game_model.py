import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from protocol import InvalidMessage, SeatSnapshot


@dataclass
class Player:
    nick: str
    stack: int
    bet: int = 0  # in the current betting round
    state: str = "ACTIVE"  # ACTIVE, FOLDED, ALLIN, OUT, or LEFT (removed from the game)
    is_disconnected: bool = False
    shown_cards: List[str] = field(default_factory=list)  # at the showdown


class GameModel:
    """
    What the player sees on the table. It changes only by msgs from the server,
    never by the player's own click. It knows neither the network nor the GUI.

    A msg about somebody who does not sit at the table raises InvalidMessage
    (before anything is changed).
    """

    def __init__(self, my_nick: str, room_id: int, small_blind: int, big_blind: int) -> None:
        self.my_nick = my_nick
        self.room_id = room_id
        self.small_blind = small_blind
        self.big_blind = big_blind
        self.players: Dict[str, Player] = {}  # in the order of seats
        self.dealer = ""
        self.my_cards: List[str] = []
        self.board: List[str] = []
        self.pot = 0
        self.winner: Optional[str] = None  # of the whole game
        self.event_log: List[str] = []  # texts for the user

        self.nick_on_turn: Optional[str] = None
        self.turn_deadline: Optional[float] = None  # time.monotonic(), None = no timer runs
        self.turn_count = 0  # lets the GUI recognize a new turn
        self.to_call = 0
        self.min_raise = 0
        # False after my action until somebody makes a full raise (a short all-in is not one)
        self.is_raise_open_for_me = True

    @property
    def me(self) -> Player:
        return self.players[self.my_nick]

    def find_player(self, nick: str) -> Player:
        if nick not in self.players:
            raise InvalidMessage(f"'{nick}' does not play this game")
        return self.players[nick]

    # ------------------------------------------------------------ msgs from the server

    def start_new_hand(self, dealer: str, stacks: List[Tuple[str, int]], cards: List[str]) -> None:
        """GameStartMsg and NewHandMsg."""
        nicks = [nick for nick, _ in stacks]
        if self.my_nick not in nicks or dealer not in nicks:
            raise InvalidMessage("the dealer or this player is missing in the new hand")

        old_players = self.players
        self.players = {}
        for nick, stack in stacks:
            player = Player(nick, stack, state="ACTIVE" if stack > 0 else "OUT")
            if nick in old_players:
                player.is_disconnected = old_players[nick].is_disconnected
                if old_players[nick].state == "LEFT":
                    player.state = "LEFT"
            self.players[nick] = player

        self.dealer = dealer
        self.my_cards = cards
        self.board = []
        self.pot = 0
        self.is_raise_open_for_me = True
        self.clear_turn()
        self.event_log.append(f"--- New hand, dealer {dealer} ---")

    def restore_from_snapshot(
        self, dealer: str, nick_on_turn: Optional[str], pot: int, board: List[str],
        cards: List[str], seats: List[SeatSnapshot],
    ) -> None:
        """StateMsg. If somebody is on turn, the time left is not known."""
        nicks = [seat.nick for seat in seats]
        if self.my_nick not in nicks or dealer not in nicks:
            raise InvalidMessage("the dealer or this player is missing in the game state")
        if nick_on_turn is not None and nick_on_turn not in nicks:
            raise InvalidMessage("the player on turn is missing in the game state")

        self.players = {}
        for seat in seats:
            player = Player(seat.nick, seat.stack, seat.bet, seat.state)
            if seat.state == "DISC":  # it hides the state in the hand, guess it from the stack
                player.is_disconnected = True
                player.state = "ACTIVE" if seat.stack > 0 else "ALLIN"
            self.players[seat.nick] = player

        self.dealer = dealer
        self.my_cards = cards
        self.board = board
        self.pot = pot
        self.clear_turn()
        self.nick_on_turn = nick_on_turn
        self.event_log.append("You are back in the game")

    def start_turn(self, nick: str, to_call: int, min_raise: int, timeout_s: int) -> None:
        """YourTurnMsg, for me or for somebody else."""
        player = self.find_player(nick)
        self.nick_on_turn = nick
        self.to_call = to_call
        self.min_raise = min_raise
        self.turn_count += 1
        # the server does not measure the time of a disconnected player
        self.turn_deadline = None if player.is_disconnected else time.monotonic() + timeout_s

    def apply_player_action(
        self, nick: str, action: str, amount: int, stack: int, pot: int
    ) -> None:
        """PlayerActionMsg, amount is the whole bet of the player in this round."""
        player = self.find_player(nick)
        player.bet = amount
        player.stack = stack
        self.pot = pot
        if action == "FOLD":
            player.state = "FOLDED"
        elif stack == 0:
            player.state = "ALLIN"

        if action not in ("SB", "BB"):
            if nick == self.my_nick:
                self.is_raise_open_for_me = False
            elif action == "RAISE" and amount >= self.min_raise:
                self.is_raise_open_for_me = True

        self.clear_turn()
        amount_text = "" if action in ("FOLD", "CHECK") else f" {amount}"
        all_in_text = " (all-in)" if player.state == "ALLIN" else ""
        self.event_log.append(f"{nick}: {action}{amount_text}{all_in_text}")

    def show_board(self, board: List[str]) -> None:
        """BoardMsg, a new betting round starts."""
        if board[:len(self.board)] != self.board:
            raise InvalidMessage("the new board does not continue the old one")
        self.board = board
        self.is_raise_open_for_me = True
        for player in self.players.values():
            player.bet = 0
        self.clear_turn()
        self.event_log.append(f"Board: {' '.join(board)}")

    def finish_hand(
        self, wins: List[Tuple[str, int]], shown_hands: List[Tuple[str, List[str]]]
    ) -> None:
        """HandEndMsg."""
        for nick, _ in [*wins, *shown_hands]:
            self.find_player(nick)

        for nick, cards in shown_hands:
            self.players[nick].shown_cards = cards
            self.event_log.append(f"{nick} shows {' '.join(cards)}")
        for nick, amount in wins:
            self.players[nick].stack += amount
            self.event_log.append(f"{nick} wins {amount}")
        for player in self.players.values():
            player.bet = 0
        self.pot = 0
        self.clear_turn()

    def mark_player_disconnected(self, nick: str) -> None:
        self.find_player(nick).is_disconnected = True
        if nick == self.nick_on_turn:
            self.turn_deadline = None  # the game waits for the player
        self.event_log.append(f"{nick} lost the connection")

    def mark_player_reconnected(self, nick: str) -> None:
        self.find_player(nick).is_disconnected = False
        self.event_log.append(f"{nick} is back")

    def mark_player_left(self, nick: str) -> None:
        player = self.find_player(nick)
        player.state = "LEFT"
        player.is_disconnected = False
        player.stack = 0
        if nick == self.nick_on_turn:
            self.clear_turn()
        self.event_log.append(f"{nick} left the game")

    def mark_me_busted(self) -> None:
        self.me.state = "OUT"
        self.event_log.append("You have no chips left, you can watch the rest of the game")

    def clear_turn(self) -> None:
        self.nick_on_turn = None
        self.turn_deadline = None

    # ------------------------------------------------------------ what I can play

    @property
    def my_all_in_amount(self) -> int:
        """The biggest possible amount of RAISE: my bet in this round + the whole stack."""
        return self.me.bet + self.me.stack

    @property
    def my_lowest_raise(self) -> int:
        """Less than the minimum raise is allowed only as all-in."""
        return min(self.min_raise, self.my_all_in_amount)

    def list_my_allowed_actions(self) -> List[str]:
        if self.nick_on_turn != self.my_nick:
            return []
        actions = ["FOLD", "CHECK" if self.to_call == 0 else "CALL"]
        has_opponent_to_raise = any(
            player.state == "ACTIVE" for player in self.players.values() if player is not self.me
        )
        can_bet_more_than_call = self.me.stack > self.to_call
        if self.is_raise_open_for_me and has_opponent_to_raise and can_bet_more_than_call:
            actions.append("RAISE")
        return actions

    def find_raise_amount_error(self, amount_text: str) -> Optional[str]:
        """Checks what the user typed as the amount of RAISE, returns None if it is valid."""
        lowest, highest = self.my_lowest_raise, self.my_all_in_amount
        is_number = amount_text.isascii() and amount_text.isdigit() and len(amount_text) <= 9
        if not is_number or not lowest <= int(amount_text) <= highest:
            if lowest == highest:
                return f"You can raise only all-in, to {highest}"
            return f"Raise to a whole number from {lowest} to {highest}"
        return None
