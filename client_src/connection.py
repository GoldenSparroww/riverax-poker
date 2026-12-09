import logging
import queue
import socket
import threading
import time
from dataclasses import dataclass
from typing import Optional

import protocol

log = logging.getLogger("connection")

RECV_POLL_S = 0.1  # how often the thread looks at the queue to send and the stop flag
CONNECT_TIMEOUT_S = 5
DEFAULT_SILENCE_TIMEOUT_S = 15


@dataclass
class ConnectionEvent:
    """
    Something that happened on a connection, passed from the network thread to the GUI thread.

    kind is one of the EVENT_* constants. The session compares `connection` with its current
    connection and ignores events of an old (already replaced) connection.
    """
    connection: "ServerConnection"
    kind: str
    message: Optional[protocol.ServerMessage] = None    # EVENT_MESSAGE
    reason: str = ""                                    # the other events except EVENT_CONNECTED


EVENT_CONNECTED = "connected"
EVENT_MESSAGE = "message"                  # a valid msg from the server
EVENT_INVALID_MESSAGE = "invalid_message"  # a protocol line with a wrong format, to be counted
EVENT_CONNECT_FAILED = "connect_failed"    # the connection was not established at all
EVENT_LOST = "lost"                        # an established connection is gone
EVENT_FOREIGN_DATA = "foreign_data"        # closed by us, the other side does not speak the protocol


class ServerConnection:
    def __init__(
        self, host: str, port: int, events: "queue.Queue[ConnectionEvent]",
        silence_timeout_s: float = DEFAULT_SILENCE_TIMEOUT_S,
    ) -> None:
        self.host = host
        self.port = port
        self.events = events
        self.silence_timeout_s = silence_timeout_s
        self.lines_to_send: "queue.Queue[bytes]" = queue.Queue()    # queue for network thread
        self.stop_requested = threading.Event()                     # set by the main thread (GUI) to stop the network thread
        self.thread = threading.Thread(target=self.run_network_thread, daemon=True)

    def start_connecting(self) -> None:
        self.thread.start()

    def send_message(self, name: str, *args: object) -> None:
        """Queues a msg for sending, never blocks."""
        self.lines_to_send.put(protocol.build_client_line(name, *args))

    def close_connection(self) -> None:
        """Stops the network thread, it closes the socket (after sending what is queued)."""
        self.stop_requested.set()

    # ------------------------------------------------------------ network thread only

    def report_event(self, kind: str, **fields) -> None:
        self.events.put(ConnectionEvent(self, kind, **fields))

    def run_network_thread(self) -> None:
        try:
            sock = socket.create_connection((self.host, self.port), timeout=CONNECT_TIMEOUT_S)
        except (OSError, UnicodeError) as error:  # UnicodeError: a malformed hostname
            log.info("connecting to %s:%d failed: %s", self.host, self.port, error)
            self.report_event(EVENT_CONNECT_FAILED, reason=str(error))
            return

        log.info("connected to %s:%d", self.host, self.port)
        self.report_event(EVENT_CONNECTED)
        sock.settimeout(RECV_POLL_S) # recv will wait at max 0,1 secs then socket.timeout
        try:
            # kinda "main loop" of the network thread
            lost_reason = self.exchange_lines_until_stopped(sock)
        except protocol.ProtocolViolation as violation:
            log.warning("foreign data from the server: %s", violation)
            self.report_event(EVENT_FOREIGN_DATA, reason=str(violation))
            return
        finally:
            sock.close()
        if lost_reason is None:
            log.info("connection closed by the client")
        else:
            log.info("connection lost: %s", lost_reason)
            self.report_event(EVENT_LOST, reason=lost_reason)

    def exchange_lines_until_stopped(self, sock: socket.socket) -> Optional[str]:
        """
        Returns None after close_connection, otherwise why the connection was lost.
        Raises ProtocolViolation on foreign data.
        """
        line_buffer = protocol.ServerLineBuffer()
        last_line_time = time.monotonic()

        while True:
            try:
                # get lines from lines_to_send and send them until empty
                self.send_queued_lines(sock)
            except OSError as error:
                return f"send failed: {error}"
            if self.stop_requested.is_set():
                return None

            try:
                # more ways of recv ending:
                data = sock.recv(4096)
            except socket.timeout:
                # 1. timeout, if last line is older than 15s, server is silent 
                if time.monotonic() - last_line_time > self.silence_timeout_s:
                    return "server is silent"
                continue
            except OSError as error:
                # 2. sock err
                return f"receive failed: {error}"
            if not data:
                # 3. no data
                return "closed by the server"

            # 4. got data, no error, append bytes to buffer
            lines = line_buffer.append_received_bytes(data)
            # if any lines are full, reset last time, and decode each line via handler
            if lines:
                last_line_time = time.monotonic()
            for line in lines:
                self.handle_received_line(line)

    def send_queued_lines(self, sock: socket.socket) -> None:
        while True:
            try:
                line = self.lines_to_send.get_nowait()
            except queue.Empty:
                return
            # log every line except pong 
            if not line.startswith(b"PKR;PongMsg"):
                log.info("sent: %s", line.decode("ascii").rstrip("\n"))
            sock.sendall(line)

    def handle_received_line(self, line: str) -> None:
        try:
            message = protocol.decode_server_message(line)
        except protocol.InvalidMessage as error:
            log.warning("received invalid msg '%s': %s", line, error)
            self.report_event(EVENT_INVALID_MESSAGE, reason=f"{error} (in '{line}')")
            return

        if message.name == protocol.MSG_PING:
            self.send_message(protocol.MSG_PONG)
            return
        log.info("received: %s", line)
        self.report_event(EVENT_MESSAGE, message=message)
