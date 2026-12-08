import logging
import queue
import time
from collections import deque
from enum import Enum
from typing import Deque, List, Optional, Tuple

import connection
import protocol
from connection import ConnectionEvent, ServerConnection
from game_model import GameModel
from protocol import InvalidMessage, RoomListing, ServerMessage

log = logging.getLogger("session")

MAX_INVALID_MESSAGES = 3       # the third invalid msg in a row closes the connection
RECOVERY_TIMEOUT_S = 60        # how long a lost connection is being restored automatically
RECOVERY_ATTEMPT_PAUSE_S = 2


class State(Enum):
    """States of the protocol automaton, OFFLINE is its start and end."""
    OFFLINE = "OFFLINE"              # new-pseudo state not in diagram, not even tried to connect (fresh start)
    CONNECTED = "CONNECTED"          # connecting and logging in (started by the user)
    LOBBY_WAITING = "LOBBY_WAITING"  # room_id is None = in no room
    LOBBY_READY = "LOBBY_READY"
    HAND_WAITING = "HAND_WAITING"
    HAND_DECISION = "HAND_DECISION"
    HAND_FOLDED = "HAND_FOLDED"
    HAND_FINISH = "HAND_FINISH"
    GAME_LOST = "GAME_LOST"
    GAME_WON = "GAME_WON"
    DISCONNECTED = "DISCONNECTED"    # lost connection, being restored (also from the lobby)

# all states in the game
IN_GAME_STATES = {
    State.HAND_WAITING, State.HAND_DECISION, State.HAND_FOLDED, State.HAND_FINISH,
    State.GAME_LOST, State.GAME_WON,
}
# states where i just watch, or i am waiting
WATCHING_STATES = {State.HAND_WAITING, State.HAND_FOLDED, State.GAME_LOST}

# Can I send this request in this state? (ReadyMsg only at LOBBY_WAITING)
REQUEST_STATES = {
    protocol.MSG_ROOMS: {State.LOBBY_WAITING},
    protocol.MSG_JOIN: {State.LOBBY_WAITING},
    protocol.MSG_LEAVE: {State.LOBBY_WAITING},
    protocol.MSG_READY: {State.LOBBY_WAITING},
    protocol.MSG_READY_CANCEL: {State.LOBBY_READY},
    protocol.MSG_ACTION: {State.HAND_DECISION},
    protocol.MSG_FORCED_QUIT: IN_GAME_STATES,
    protocol.MSG_CORRECT_QUIT: {State.LOBBY_WAITING},
}

# On which requests can this msg respond? (e.g. RoomListMsg can after RoomsMsg)
REQUESTS_ANSWERED_BY = {
    protocol.MSG_NICKNAME_OK: {protocol.MSG_NICKNAME},
    protocol.MSG_STATE: {protocol.MSG_RECONNECT},
    protocol.MSG_ROOM_LIST: {protocol.MSG_ROOMS},
    protocol.MSG_ACTION_ERROR: {protocol.MSG_ACTION},
    protocol.MSG_ACK: {
        protocol.MSG_JOIN, protocol.MSG_LEAVE, protocol.MSG_READY, protocol.MSG_READY_CANCEL,
        protocol.MSG_ACTION, protocol.MSG_FORCED_QUIT, protocol.MSG_CORRECT_QUIT,
    },
    protocol.MSG_ERROR: {protocol.MSG_NICKNAME, protocol.MSG_RECONNECT, *REQUEST_STATES},
}

# Can this notification came at my state? (e.g. BustedMsg can in HAND_FINISH)
NOTIFICATION_STATES = {
    protocol.MSG_ROOM_INFO: {State.LOBBY_WAITING, State.LOBBY_READY},
    protocol.MSG_GAME_START: {State.LOBBY_READY},
    protocol.MSG_NEW_HAND: {State.HAND_FINISH, State.GAME_LOST},
    protocol.MSG_YOUR_TURN: WATCHING_STATES,
    protocol.MSG_PLAYER_ACTION: WATCHING_STATES | {State.HAND_DECISION},  # my auto action
    protocol.MSG_BOARD: WATCHING_STATES,
    protocol.MSG_HAND_END: WATCHING_STATES | {State.HAND_DECISION},       # the others left
    protocol.MSG_BUSTED: {State.HAND_FINISH},
    protocol.MSG_GAME_END: {State.HAND_FINISH, State.GAME_LOST},
    # HAND_FINISH: everybody with chips left in the pause, there is no winner and no GameEndMsg
    protocol.MSG_GAME_ENDED: {State.GAME_LOST, State.GAME_WON, State.HAND_FINISH},
    protocol.MSG_DISCONNECT: IN_GAME_STATES,
    protocol.MSG_RECONNECTED: IN_GAME_STATES,
    protocol.MSG_PLAYER_REMOVED: IN_GAME_STATES,
}


def find_login_input_error(host: str, port_text: str, nick: str) -> Optional[str]:
    """Checks what the user typed on the connect screen, returns None if it is valid."""
    if not host or any(char.isspace() for char in host):
        return "Enter the IP address or the hostname of the server"
    is_number = port_text.isascii() and port_text.isdigit() and len(port_text) <= 5
    if not is_number or not 1 <= int(port_text) <= 65535:
        return "The port must be a number from 1 to 65535"
    if not protocol.NICK_PATTERN.fullmatch(nick):
        return "The nickname must have 3-16 characters: letters without accents, digits or _"
    return None


class Session:
    """
    The client side of the protocol automaton: the current state, the requests waiting for
    a reply and the recovery of a lost connection. All methods run in the GUI thread.

    - The GUI calls process_connection_events periodically, shows the attributes and sends
      requests by the request_* methods.
    - The state changes only after the reply of the server. Replies come in the order of
      requests (TCP), so a reply always belongs to the oldest pending request.
    """

    def __init__(
        self, silence_timeout_s: float = connection.DEFAULT_SILENCE_TIMEOUT_S,
        recovery_timeout_s: float = RECOVERY_TIMEOUT_S,
    ) -> None:
        self.silence_timeout_s = silence_timeout_s
        self.recovery_timeout_s = recovery_timeout_s

        self.state = State.OFFLINE
        self.nick = ""
        self.notice = ""  # the last important information for the user
        self.rooms: List[RoomListing] = []
        self.room_id: Optional[int] = None
        self.room_members: List[Tuple[str, bool]] = []  # nick, is ready
        self.game: Optional[GameModel] = None

        self.host = ""
        self.port = 0
        self.events: "queue.Queue[ConnectionEvent]" = queue.Queue()
        self.connection: Optional[ServerConnection] = None
        self.pending_requests: Deque[Tuple[str, tuple]] = deque()  # name, arguments
        self.invalid_message_count = 0
        self.login_requests_to_try: List[str] = []

        # valid only in DISCONNECTED
        self.recovery_deadline = 0.0
        self.next_attempt_time = 0.0
        self.was_in_game = False

        self.notification_handlers = {
            protocol.MSG_ROOM_INFO: self.handle_room_info,
            protocol.MSG_GAME_START: self.handle_game_start,
            protocol.MSG_NEW_HAND: self.handle_new_hand,
            protocol.MSG_YOUR_TURN: self.handle_your_turn,
            protocol.MSG_PLAYER_ACTION: self.handle_player_action,
            protocol.MSG_BOARD: self.handle_board,
            protocol.MSG_HAND_END: self.handle_hand_end,
            protocol.MSG_BUSTED: self.handle_busted,
            protocol.MSG_GAME_END: self.handle_game_end,
            protocol.MSG_GAME_ENDED: self.handle_game_ended,
            protocol.MSG_DISCONNECT: self.handle_player_disconnected,
            protocol.MSG_RECONNECTED: self.handle_player_reconnected,
            protocol.MSG_PLAYER_REMOVED: self.handle_player_removed,
        }

    def change_state(self, new_state: State) -> None:
        if new_state != self.state:
            log.info("state %s -> %s", self.state.value, new_state.value)
            self.state = new_state

    # ------------------------------------------------------------ called by the GUI

    # Saves credentials, go from OFFLINE to ONLINE
    def start_login(self, host: str, port: int, nick: str) -> None:
        """The inputs must be already checked by find_login_input_error."""
        if self.state != State.OFFLINE:
            return
        self.host, self.port, self.nick = host, port, nick
        self.notice = ""
        self.change_state(State.CONNECTED)
        # a taken nick can be mine: the client crashed in a game and was started again
        self.open_new_connection([protocol.MSG_NICKNAME, protocol.MSG_RECONNECT])

    def stop_connecting(self) -> None:
        """The user gave up logging in or waiting for a lost connection."""
        if self.state in (State.CONNECTED, State.DISCONNECTED):
            self.go_offline("Connecting was cancelled")

    def can_send_request(self, name: str) -> bool:
        """Only one request at a time, the GUI disables its buttons until the reply comes."""
        if self.pending_requests or self.state not in REQUEST_STATES[name]:
            return False
        if name == protocol.MSG_JOIN:
            return self.room_id is None
        if name in (protocol.MSG_LEAVE, protocol.MSG_READY):
            return self.room_id is not None
        return True

    def request_room_list(self) -> None:
        self.send_player_request(protocol.MSG_ROOMS)

    def request_join_room(self, room_id: int) -> None:
        self.send_player_request(protocol.MSG_JOIN, room_id)

    def request_leave_room(self) -> None:
        self.send_player_request(protocol.MSG_LEAVE)

    def request_ready(self) -> None:
        self.send_player_request(protocol.MSG_READY)

    def request_ready_cancel(self) -> None:
        self.send_player_request(protocol.MSG_READY_CANCEL)

    def request_leave_game(self) -> None:
        self.send_player_request(protocol.MSG_FORCED_QUIT)

    def request_log_out(self) -> None:
        self.send_player_request(protocol.MSG_CORRECT_QUIT)

    def request_action(self, action: str, raise_amount: Optional[int] = None) -> None:
        """raise_amount only for RAISE, already checked by find_raise_amount_error."""
        if self.game is None or action not in self.game.list_my_allowed_actions():
            return
        args = (action,) if raise_amount is None else (action, raise_amount)
        self.send_player_request(protocol.MSG_ACTION, *args)

    def close_for_exit(self) -> None:
        """
        The window is being closed. In the lobby the player logs out, in a game the server sees
        a lost connection, so the player can start the client again and come back.
        """
        if self.can_send_request(protocol.MSG_CORRECT_QUIT):
            self.request_log_out()
        old_connection = self.connection
        self.go_offline("")
        if old_connection is not None:
            old_connection.thread.join(timeout=1)  # lets it send the queued msg

    def process_connection_events(self) -> bool:
        """Called periodically, never waits. Returns True if there is something new to show."""
        has_news = False
        while True:
            try:
                event = self.events.get_nowait()
            except queue.Empty:
                break
            if event.connection is self.connection:  # not an event of an old connection
                self.handle_connection_event(event)
                has_news = True
        return self.continue_recovery() or has_news

    # ------------------------------------------------------------ connection and login

    def open_new_connection(self, login_requests_to_try: List[str]) -> None:
        """
        1. Calls `drop_connection`: closes any old connections, clears `pending_requests`, and resets the invalid message counter.
        2. Saves a list of login messages to be attempted sequentially.
        3. Creates a `ServerConnection` and starts its thread.
        """
        self.drop_connection()
        self.login_requests_to_try = login_requests_to_try
        self.connection = ServerConnection(
            self.host, self.port, self.events, self.silence_timeout_s
        )
        self.connection.start_connecting()

    def drop_connection(self) -> None:
        if self.connection is not None:
            self.connection.close_connection()
        self.connection = None
        self.pending_requests.clear()
        self.invalid_message_count = 0

    def go_offline(self, notice: str) -> None:
        """Ends everything, the user is back on the connect screen."""
        self.drop_connection()
        self.forget_room_and_game()
        self.notice = notice
        self.change_state(State.OFFLINE)

    def forget_room_and_game(self) -> None:
        self.room_id = None
        self.room_members = []
        self.game = None

    def handle_connection_event(self, event: ConnectionEvent) -> None:
        if event.kind == connection.EVENT_CONNECTED:
            self.send_next_login_request()
        elif event.kind == connection.EVENT_MESSAGE:
            self.handle_server_message(event.message)
        elif event.kind == connection.EVENT_INVALID_MESSAGE:
            self.count_invalid_message(event.reason)
        elif event.kind == connection.EVENT_FOREIGN_DATA:
            self.go_offline(f"Disconnected, the server sends invalid data ({event.reason})")
        else:  # EVENT_CONNECT_FAILED, EVENT_LOST
            self.handle_connection_lost(event.reason)

    def send_next_login_request(self) -> None:
        self.send_request(self.login_requests_to_try.pop(0), self.nick)

    def handle_login_refused(self, code: int, text: str) -> None:
        """
        ErrorMsg to NicknameMsg or ReconnectMsg. Only both of them refused mean a failure:
        the nick is used by a living connection (it can be my old one, if the server
        does not know about the outage yet).
        """
        if code != protocol.ERR_SERVER_FULL and self.login_requests_to_try:
            self.send_next_login_request()
        elif self.state == State.DISCONNECTED:
            self.schedule_next_attempt()
        elif code == protocol.ERR_SERVER_FULL:
            self.go_offline("The server is full, try it later")
        elif code in (protocol.ERR_NICK, protocol.ERR_RECONNECT):
            self.go_offline(
                f"The nickname '{self.nick}' is already used. "
                "If it is you after an outage, try it again in a few seconds."
            )
        else:
            self.go_offline(f"The server refused the login: {text}")

    # ------------------------------------------------------------ recovery of a lost connection

    def handle_connection_lost(self, reason: str) -> None:
        if self.state == State.DISCONNECTED:
            self.schedule_next_attempt()
        elif self.state == State.CONNECTED:
            self.go_offline(f"The server is not available ({reason})")
        else:
            self.was_in_game = self.state in IN_GAME_STATES
            self.recovery_deadline = time.monotonic() + self.recovery_timeout_s
            self.drop_connection()
            self.next_attempt_time = time.monotonic()  # the first attempt at once
            self.notice = ""
            self.change_state(State.DISCONNECTED)

    def schedule_next_attempt(self) -> None:
        self.drop_connection()
        self.next_attempt_time = time.monotonic() + RECOVERY_ATTEMPT_PAUSE_S

    def continue_recovery(self) -> bool:
        """Starts the next attempt or gives up. Returns True if the recovery was given up."""
        if self.state != State.DISCONNECTED:
            return False
        now = time.monotonic()
        if now >= self.recovery_deadline:
            self.go_offline(
                "The server has not been available for a long time. Try to connect manually."
            )
            return True
        if self.connection is None and now >= self.next_attempt_time:
            # the other request covers a game that ended (or started) during the outage
            login_requests = [protocol.MSG_NICKNAME, protocol.MSG_RECONNECT]
            if self.was_in_game:
                login_requests.reverse()
            self.open_new_connection(login_requests)
        return False

    @property
    def recovery_seconds_left(self) -> int:
        return max(0, round(self.recovery_deadline - time.monotonic()))

    # ------------------------------------------------------------ requests and replies

    def send_player_request(self, name: str, *args: object) -> None:
        if self.can_send_request(name):
            if name != protocol.MSG_ROOMS:  # sent also automatically, keep the notice visible
                self.notice = ""
            self.send_request(name, *args)

    def send_request(self, name: str, *args: object) -> None:
        self.pending_requests.append((name, args))
        self.connection.send_message(name, *args)

    # what type is it? 1. response for a request (is in REQUESTS_ANSWERED_BY); 2. just notice
    def handle_server_message(self, message: ServerMessage) -> None:
        try:
            if message.name in REQUESTS_ANSWERED_BY:
                self.handle_reply(message)
            else:
                self.handle_notification(message)
        except InvalidMessage as error:
            self.count_invalid_message(f"{message.name}: {error}")
        else:
            self.invalid_message_count = 0

    def count_invalid_message(self, reason: str) -> None:
        self.invalid_message_count += 1
        log.warning(
            "invalid msg in %s (%d/%d): %s",
            self.state.value, self.invalid_message_count, MAX_INVALID_MESSAGES, reason,
        )
        if self.invalid_message_count >= MAX_INVALID_MESSAGES:
            self.go_offline("Disconnected, the server sends invalid messages")

    def handle_reply(self, message: ServerMessage) -> None:
        if not self.pending_requests:
            raise InvalidMessage("a reply without a request")
        request_name, request_args = self.pending_requests[0]
        if request_name not in REQUESTS_ANSWERED_BY[message.name]:
            raise InvalidMessage(f"not a reply to {request_name}")

        if message.name == protocol.MSG_STATE:
            self.handle_state_snapshot(*message.args)  # can still be invalid
        self.pending_requests.popleft()

        if message.name == protocol.MSG_ACK:
            self.handle_request_confirmed(request_name, request_args)
        elif message.name == protocol.MSG_ERROR:
            self.handle_request_refused(request_name, *message.args)
        elif message.name == protocol.MSG_ACTION_ERROR:
            self.notice = f"Invalid action: {message.args[0]}"
            if request_args[0] == "RAISE":  # the amount was checked, so raising is closed for me
                self.game.is_raise_open_for_me = False
        elif message.name == protocol.MSG_ROOM_LIST:
            self.rooms = message.args[0]
        elif message.name == protocol.MSG_NICKNAME_OK:
            self.handle_logged_in()

    def handle_request_confirmed(self, request_name: str, request_args: tuple) -> None:
        """AckMsg"""
        if request_name == protocol.MSG_JOIN:
            self.room_id = request_args[0]
        elif request_name == protocol.MSG_READY:
            self.change_state(State.LOBBY_READY)
        elif request_name == protocol.MSG_READY_CANCEL:
            self.change_state(State.LOBBY_WAITING)
        elif request_name == protocol.MSG_ACTION:
            self.leave_decision_state(request_args[0])
        elif request_name == protocol.MSG_CORRECT_QUIT:
            self.go_offline("You have been logged out")
        else:  # LeaveMsg, ForcedQuitMsg
            self.enter_lobby_without_room()

    def handle_request_refused(self, request_name: str, code: int, text: str) -> None:
        """ErrorMsg"""
        if request_name in (protocol.MSG_NICKNAME, protocol.MSG_RECONNECT):
            self.handle_login_refused(code, text)
            return
        if code != protocol.ERR_STATE:  # that one only means that the game was faster than me
            self.notice = f"The server refused the request: {text}"
        if self.room_id is None and request_name != protocol.MSG_ROOMS:
            self.request_room_list()  # e.g. the room is full, show its current state

    def handle_logged_in(self) -> None:
        """NicknameOkMsg, the first login or a login after an outage."""
        if self.state == State.DISCONNECTED:
            self.notice = "The connection is restored, you are in the lobby"
            if self.was_in_game:
                self.notice = "The connection is restored, but your game is already over"
        self.enter_lobby_without_room()

    def enter_lobby_without_room(self) -> None:
        self.forget_room_and_game()
        self.change_state(State.LOBBY_WAITING)
        self.request_room_list()

    def handle_state_snapshot(
        self, room_id, small_blind, big_blind, dealer, nick_on_turn, pot, board, cards, seats
    ) -> None:
        """StateMsg, back in the game after an outage or a crash of the client."""
        game = GameModel(self.nick, room_id, small_blind, big_blind)
        if self.game is not None:
            game.event_log = self.game.event_log
        game.restore_from_snapshot(dealer, nick_on_turn, pot, board, cards, seats)

        self.game = game
        self.room_id = room_id
        self.notice = ""
        if game.me.state == "OUT":
            self.change_state(State.GAME_LOST)
        elif pot == 0:
            self.change_state(State.HAND_FINISH)  # the pause between hands
        elif game.me.state == "FOLDED":
            self.change_state(State.HAND_FOLDED)
        else:
            self.change_state(State.HAND_WAITING)  # YourTurnMsg follows if I am on turn

    # ------------------------------------------------------------ notifications

    def handle_notification(self, message: ServerMessage) -> None:
        if self.state not in NOTIFICATION_STATES[message.name]:
            raise InvalidMessage(f"not allowed in {self.state.value}")
        self.notification_handlers[message.name](*message.args)

    def handle_room_info(self, room_id: int, members: List[Tuple[str, bool]]) -> None:
        if room_id != self.room_id:
            raise InvalidMessage(f"info about room {room_id}, but I am in {self.room_id}")
        self.room_members = members
        for room in self.rooms:  # the list is not sent again after every change
            if room.room_id == room_id:
                room.player_count = len(members)

    def handle_game_start(self, dealer, stacks, cards) -> None:
        blinds = [(r.small_blind, r.big_blind) for r in self.rooms if r.room_id == self.room_id]
        small_blind, big_blind = blinds[0] if blinds else (0, 0)
        game = GameModel(self.nick, self.room_id, small_blind, big_blind)
        game.start_new_hand(dealer, stacks, cards)
        self.game = game
        self.notice = ""
        self.change_state(State.HAND_WAITING)

    def handle_new_hand(self, dealer, stacks, cards) -> None:
        self.game.start_new_hand(dealer, stacks, cards)
        if self.state != State.GAME_LOST:  # a spectator stays a spectator
            self.change_state(State.HAND_WAITING)

    def handle_your_turn(self, nick, to_call, min_raise, timeout_s) -> None:
        if nick == self.nick and self.state != State.HAND_WAITING:
            raise InvalidMessage(f"my turn in {self.state.value}")
        self.game.start_turn(nick, to_call, min_raise, timeout_s)
        if nick == self.nick:
            self.notice = ""
            self.change_state(State.HAND_DECISION)

    def handle_player_action(self, nick, action, amount, stack, pot) -> None:
        self.game.apply_player_action(nick, action, amount, stack, pot)
        if nick == self.nick:
            if self.state == State.HAND_DECISION:  # without my request
                self.notice = f"Your time is up, the server played {action} for you"
            self.leave_decision_state(action)

    def leave_decision_state(self, action: str) -> None:
        """My action was confirmed, or the server played for me after the timeout."""
        if self.state == State.HAND_DECISION:
            self.change_state(State.HAND_FOLDED if action == "FOLD" else State.HAND_WAITING)

    def handle_board(self, board) -> None:
        self.game.show_board(board)

    def handle_hand_end(self, _is_showdown, wins, shown_hands) -> None:
        self.game.finish_hand(wins, shown_hands)
        if self.state != State.GAME_LOST:
            self.change_state(State.HAND_FINISH)

    def handle_busted(self) -> None:
        self.game.mark_me_busted()
        self.change_state(State.GAME_LOST)

    def handle_game_end(self, winner) -> None:
        self.game.winner = self.game.find_player(winner).nick
        self.change_state(State.GAME_WON if winner == self.nick else State.GAME_LOST)

    def handle_game_ended(self) -> None:
        if self.game.winner is None:
            self.notice = "Game over, all players with chips left"
        elif self.game.winner == self.nick:
            self.notice = "Game over, you won!"
        else:
            self.notice = f"Game over, the winner is {self.game.winner}"
        self.enter_lobby_without_room()

    def handle_player_disconnected(self, nick) -> None:
        self.game.mark_player_disconnected(nick)

    def handle_player_reconnected(self, nick) -> None:
        self.game.mark_player_reconnected(nick)

    def handle_player_removed(self, nick) -> None:
        self.game.mark_player_left(nick)
