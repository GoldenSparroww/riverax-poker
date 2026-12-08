"""Client part 1: framing, checking and decoding of msgs from the server."""
import pytest

import protocol
from protocol import (
    InvalidMessage, ProtocolViolation, RoomListing, SeatSnapshot, ServerLineBuffer,
    decode_server_message,
)


def test_lines_are_cut_from_fragments_and_batches():
    buffer = ServerLineBuffer()
    assert buffer.append_received_bytes(b"PKR;Ack") == []
    assert buffer.append_received_bytes(b"Msg\r\nPKR;PingMsg\nPKR;Bu") == ["AckMsg", "PingMsg"]
    assert buffer.append_received_bytes(b"stedMsg\n") == ["BustedMsg"]


@pytest.mark.parametrize("data", [
    b"HELLO\n",                              # no prefix
    b"PKR;AckMsg\x00\n",                     # non-printable
    "PKR;ErrorMsg;1;ž\n".encode(),      # non-ASCII
    b"PKR;" + b"x" * protocol.MAX_SERVER_LINE_LEN,  # too long without '\n'
])
def test_foreign_data_is_a_protocol_violation(data):
    with pytest.raises(ProtocolViolation):
        ServerLineBuffer().append_received_bytes(data)


@pytest.mark.parametrize("line, args", [
    ("AckMsg", ()),
    ("ErrorMsg;4;room is full", (4, "room is full")),
    ("YourTurnMsg;ann;10;40;30", ("ann", 10, 40, 30)),
    ("RoomListMsg;1:0:6:WAIT:2000:10:20", ([RoomListing(1, 0, 6, "WAIT", 2000, 10, 20)],)),
    ("RoomInfoMsg;1;ann:1,bob:0", (1, [("ann", True), ("bob", False)])),
    ("NewHandMsg;bob;ann:1990,bob:0;", ("bob", [("ann", 1990), ("bob", 0)], [])),
    ("HandEndMsg;1;ann:30;ann:ASKD,bob:7C2H",
     (True, [("ann", 30)], [("ann", ["AS", "KD"]), ("bob", ["7C", "2H"])])),
    ("StateMsg;1;10;20;ann;;0;;5H,QD;ann:1990:0:FOLDED,bob:2010:0:DISC",
     (1, 10, 20, "ann", None, 0, [], ["5H", "QD"],
      [SeatSnapshot("ann", 1990, 0, "FOLDED"), SeatSnapshot("bob", 2010, 0, "DISC")])),
])
def test_valid_msgs_are_decoded(line, args):
    message = decode_server_message(line)
    assert message.name == line.split(";")[0]
    assert message.args == args


@pytest.mark.parametrize("line", [
    "HelloMsg",                          # unknown name
    "AckMsg;1",                          # too many arguments
    "YourTurnMsg;ann;10;40",             # too few arguments
    "YourTurnMsg;ann;010;40;30",         # uint with a leading zero
    "YourTurnMsg;a;10;40;30",            # nick too short
    "ErrorMsg;9;what",                   # unknown error code
    "BoardMsg;AS,KD",                    # two cards are not a board
    "BoardMsg;AS,KD,AS",                 # the same card twice
    "PlayerActionMsg;ann;BET;20;1980;30",  # unknown action
    "RoomInfoMsg;1;ann:2",               # bool other than 0 / 1
    "StateMsg;1;10;20;ann;;0;;;ann:1990:0:SLEEPING",  # unknown seat state
])
def test_invalid_msgs_are_rejected(line):
    with pytest.raises(InvalidMessage):
        decode_server_message(line)


def test_client_lines_are_built():
    assert protocol.build_client_line("ActionMsg", "RAISE", 60) == b"PKR;ActionMsg;RAISE;60\n"
    assert protocol.build_client_line("RoomsMsg") == b"PKR;RoomsMsg\n"
