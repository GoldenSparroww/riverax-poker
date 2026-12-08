"""
Text protocol of the poker server: msg names, line framing, checking and decoding of msgs.
Three features: making oubound msgs, inbound bytes to lines, converting lines to msgs
"""
import re
from dataclasses import dataclass
from typing import Callable, List, Optional, Tuple

MSG_PREFIX = "PKR;"
MAX_SERVER_LINE_LEN = 4096  # including '\n'
MAX_CLIENT_LINE_LEN = 512   # including '\n'
NICK_PATTERN = re.compile(r"[A-Za-z0-9_]{3,16}")
UINT_PATTERN = re.compile(r"0|[1-9][0-9]{0,8}")
CARD_PATTERN = re.compile(r"[2-9TJQKA][SHDC]")

# client -> server
MSG_NICKNAME = "NicknameMsg"
MSG_RECONNECT = "ReconnectMsg"
MSG_ROOMS = "RoomsMsg"
MSG_JOIN = "JoinMsg"
MSG_LEAVE = "LeaveMsg"
MSG_READY = "ReadyMsg"
MSG_READY_CANCEL = "ReadyCancelMsg"
MSG_ACTION = "ActionMsg"
MSG_FORCED_QUIT = "ForcedQuitMsg"
MSG_CORRECT_QUIT = "CorrectQuitMsg"
MSG_PONG = "PongMsg"

# server -> client
MSG_ACK = "AckMsg"
MSG_ERROR = "ErrorMsg"
MSG_ACTION_ERROR = "ActionErrorMsg"
MSG_NICKNAME_OK = "NicknameOkMsg"
MSG_ROOM_LIST = "RoomListMsg"
MSG_ROOM_INFO = "RoomInfoMsg"
MSG_GAME_START = "GameStartMsg"
MSG_NEW_HAND = "NewHandMsg"
MSG_YOUR_TURN = "YourTurnMsg"
MSG_PLAYER_ACTION = "PlayerActionMsg"
MSG_BOARD = "BoardMsg"
MSG_HAND_END = "HandEndMsg"
MSG_GAME_END = "GameEndMsg"
MSG_GAME_ENDED = "GameEndedMsg"
MSG_DISCONNECT = "DisconnectMsg"
MSG_RECONNECTED = "ReconnectedMsg"
MSG_PLAYER_REMOVED = "PlayerRemovedMsg"
MSG_BUSTED = "BustedMsg"
MSG_STATE = "StateMsg"
MSG_PING = "PingMsg"

# ErrorMsg codes
ERR_FORMAT = 1
ERR_STATE = 2
ERR_NICK = 3
ERR_ROOM = 4
ERR_SERVER_FULL = 5
ERR_RECONNECT = 6

# player actions (ActionMsg), PlayerActionMsg has the blinds on top
ACTIONS = ("FOLD", "CHECK", "CALL", "RAISE")
ANNOUNCED_ACTIONS = ACTIONS + ("SB", "BB")
SEAT_STATES = ("ACTIVE", "FOLDED", "ALLIN", "DISC", "OUT")
ROOM_STATES = ("WAIT", "GAME")


class ProtocolViolation(Exception):
    """Foreign data from the server (not our protocol at all), the connection is closed."""


class InvalidMessage(Exception):
    """A protocol line with a wrong name, number or type of arguments, it is counted."""


@dataclass
class ServerMessage:
    name: str
    args: tuple  # decoded values, see SERVER_MESSAGE_FORMATS


@dataclass
class RoomListing:
    room_id: int
    player_count: int
    max_players: int
    state: str  # WAIT / GAME
    buy_in: int
    small_blind: int
    big_blind: int


@dataclass
class SeatSnapshot:
    """One player of StateMsg."""
    nick: str
    stack: int
    bet: int
    state: str  # one of SEAT_STATES


# ---------------------------------------------------------------- line framing


class ServerLineBuffer:
    """Collects received bytes and cuts them into complete lines (without "\\r\\n")."""

    def __init__(self) -> None:
        self.pending = b""

    def append_received_bytes(self, data: bytes) -> List[str]:
        """Returns the complete lines, raises ProtocolViolation on foreign data."""
        self.pending += data
        lines = []
        while b"\n" in self.pending:
            raw_line, self.pending = self.pending.split(b"\n", 1)
            if len(raw_line) + 1 > MAX_SERVER_LINE_LEN:
                raise ProtocolViolation("line too long")
            lines.append(check_server_line(raw_line))
        if len(self.pending) >= MAX_SERVER_LINE_LEN:
            raise ProtocolViolation("line too long")
        return lines


# b"PKR;AckMsg\r" → "AckMsg"
def check_server_line(raw_line: bytes) -> str:
    """Checks one line without '\\n' and returns it as text without "\\r" and the prefix."""
    if raw_line.endswith(b"\r"):
        raw_line = raw_line[:-1]
    if any(byte < 0x20 or byte > 0x7E for byte in raw_line):
        raise ProtocolViolation("non-printable or non-ASCII characters")
    line = raw_line.decode("ascii")
    if not line.startswith(MSG_PREFIX):
        raise ProtocolViolation("missing prefix PKR;")
    return line[len(MSG_PREFIX):]


# ---------------------------------------------------------------- argument decoders
# Each decoder takes one argument (text) and returns its value or raises InvalidMessage.


def decode_text(text: str) -> str:
    return text


def decode_nick(text: str) -> str:
    if not NICK_PATTERN.fullmatch(text):
        raise InvalidMessage(f"invalid nick '{text}'")
    return text


def decode_nick_or_empty(text: str) -> Optional[str]:
    return None if text == "" else decode_nick(text)


def decode_uint(text: str) -> int:
    if not UINT_PATTERN.fullmatch(text):
        raise InvalidMessage(f"invalid uint '{text}'")
    return int(text)


def decode_bool(text: str) -> bool:
    if text not in ("0", "1"):
        raise InvalidMessage(f"invalid bool '{text}'")
    return text == "1"


def decode_error_code(text: str) -> int:
    code = decode_uint(text)
    if not ERR_FORMAT <= code <= ERR_RECONNECT:
        raise InvalidMessage(f"unknown error code {code}")
    return code


def decode_announced_action(text: str) -> str:
    if text not in ANNOUNCED_ACTIONS:
        raise InvalidMessage(f"unknown action '{text}'")
    return text


def decode_list_items(text: str, part_count: int) -> List[List[str]]:
    """Splits "a:b,c:d" into [[a, b], [c, d]], every item must have part_count parts."""
    if text == "":
        return []
    items = [item.split(":") for item in text.split(",")]
    if any(len(parts) != part_count for parts in items):
        raise InvalidMessage(f"list item without {part_count} parts in '{text}'")
    return items


def decode_cards(text: str, allowed_counts: Tuple[int, ...]) -> List[str]:
    """Decodes "AS,KD" (or "" for no cards) and checks the number of cards."""
    cards = [] if text == "" else text.split(",")
    if len(cards) not in allowed_counts:
        raise InvalidMessage(f"wrong number of cards in '{text}'")
    if any(not CARD_PATTERN.fullmatch(card) for card in cards) or len(set(cards)) != len(cards):
        raise InvalidMessage(f"invalid cards '{text}'")
    return cards


def decode_hole_cards(text: str) -> List[str]:
    return decode_cards(text, (0, 2))  # empty for a spectator


def decode_flop_turn_or_river(text: str) -> List[str]:
    return decode_cards(text, (3, 4, 5))


def decode_board_or_empty(text: str) -> List[str]:
    return decode_cards(text, (0, 3, 4, 5))


def decode_room_list(text: str) -> List[RoomListing]:
    rooms = []
    for room_id, players, max_players, state, buy_in, sb, bb in decode_list_items(text, 7):
        if state not in ROOM_STATES:
            raise InvalidMessage(f"unknown room state '{state}'")
        rooms.append(RoomListing(
            decode_uint(room_id), decode_uint(players), decode_uint(max_players), state,
            decode_uint(buy_in), decode_uint(sb), decode_uint(bb),
        ))
    return rooms


def decode_room_members(text: str) -> List[Tuple[str, bool]]:
    return [(decode_nick(nick), decode_bool(ready)) for nick, ready in decode_list_items(text, 2)]


def decode_nick_amounts(text: str) -> List[Tuple[str, int]]:
    """"nick:amount,..." as in the player stacks of NewHandMsg and the wins of HandEndMsg."""
    return [(decode_nick(nick), decode_uint(amount)) for nick, amount in decode_list_items(text, 2)]


def decode_nonempty_nick_amounts(text: str) -> List[Tuple[str, int]]:
    items = decode_nick_amounts(text)
    if not items:
        raise InvalidMessage("empty list of players")
    return items


def decode_shown_hands(text: str) -> List[Tuple[str, List[str]]]:
    """"nick:ASKD,..." (cards glued together) of HandEndMsg."""
    return [
        (decode_nick(nick), decode_cards(f"{cards[:2]},{cards[2:]}", (2,)))
        for nick, cards in decode_list_items(text, 2)
    ]


def decode_seat_snapshots(text: str) -> List[SeatSnapshot]:
    seats = []
    for nick, stack, bet, state in decode_list_items(text, 4):
        if state not in SEAT_STATES:
            raise InvalidMessage(f"unknown seat state '{state}'")
        seats.append(SeatSnapshot(decode_nick(nick), decode_uint(stack), decode_uint(bet), state))
    if not seats:
        raise InvalidMessage("empty list of players")
    return seats


# ---------------------------------------------------------------- msgs from the server

Decoder = Callable[[str], object]

# msg name -> decoders of its arguments (their count is the required number of arguments)
SERVER_MESSAGE_FORMATS = {
    MSG_ACK: (),
    MSG_ERROR: (decode_error_code, decode_text),
    MSG_ACTION_ERROR: (decode_text,),
    MSG_NICKNAME_OK: (),
    MSG_ROOM_LIST: (decode_room_list,),
    MSG_ROOM_INFO: (decode_uint, decode_room_members),
    # dealer; nick:stack,...; own cards
    MSG_GAME_START: (decode_nick, decode_nonempty_nick_amounts, decode_hole_cards),
    MSG_NEW_HAND: (decode_nick, decode_nonempty_nick_amounts, decode_hole_cards),
    # nick; toCall; minRaise; timeout
    MSG_YOUR_TURN: (decode_nick, decode_uint, decode_uint, decode_uint),
    # nick; action; amount; stack; pot
    MSG_PLAYER_ACTION: (decode_nick, decode_announced_action, decode_uint, decode_uint, decode_uint),
    MSG_BOARD: (decode_flop_turn_or_river,),
    # showdown; wins; shown cards
    MSG_HAND_END: (decode_bool, decode_nick_amounts, decode_shown_hands),
    MSG_GAME_END: (decode_nick,),
    MSG_GAME_ENDED: (),
    MSG_DISCONNECT: (decode_nick,),
    MSG_RECONNECTED: (decode_nick,),
    MSG_PLAYER_REMOVED: (decode_nick,),
    MSG_BUSTED: (),
    # roomId; sb; bb; dealer; on turn; pot; board; own cards; nick:stack:bet:state,...
    MSG_STATE: (
        decode_uint, decode_uint, decode_uint, decode_nick, decode_nick_or_empty, decode_uint,
        decode_board_or_empty, decode_hole_cards, decode_seat_snapshots,
    ),
    MSG_PING: (),
}


def decode_server_message(line: str) -> ServerMessage:
    """Decodes a checked line (without the prefix), raises InvalidMessage."""
    name, *args = line.split(";")
    decoders = SERVER_MESSAGE_FORMATS.get(name)
    if decoders is None:
        raise InvalidMessage(f"unknown msg '{name}'")
    if len(args) != len(decoders):
        raise InvalidMessage(f"{name} has {len(args)} arguments instead of {len(decoders)}")
    return ServerMessage(name, tuple(decode(arg) for decode, arg in zip(decoders, args)))


# ---------------------------------------------------------------- msgs to the server


def build_client_line(name: str, *args: object) -> bytes:
    """Builds a whole line ready for sending, e.g. ("JoinMsg", 1) -> b"PKR;JoinMsg;1\\n"."""
    line = ";".join([MSG_PREFIX + name, *map(str, args)]) + "\n"
    return line.encode("ascii")
