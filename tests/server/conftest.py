import socket
import subprocess
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="session")
def binary() -> Path:
    path = ROOT / "app" / "server" / "bin" / "riverax_server"
    assert path.exists(), f"{path} not found - run `make build` first"
    return path


@pytest.fixture
def run_server(binary):
    """Runs the server with the given arguments and waits for it to finish."""

    def run(*args, timeout=10):
        return subprocess.run(
            [str(binary), *map(str, args)],
            capture_output=True,
            text=True,
            timeout=timeout,
        )

    return run


class Client:
    """Msg-oriented TCP client for talking to the server."""

    def __init__(self, port: int):
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=5)
        self.buf = b""

    def send(self, data: bytes) -> None:
        self.sock.sendall(data)

    def recv_msg(self, timeout: float = 5) -> "str | None":
        """Returns one msg without the newline, None if the server closed the connection."""
        self.sock.settimeout(timeout)
        while b"\n" not in self.buf:
            try:
                chunk = self.sock.recv(4096)
            except ConnectionResetError:
                return None
            if not chunk:
                return None
            self.buf += chunk
        msg, self.buf = self.buf.split(b"\n", 1)
        return msg.decode("ascii")

    def wait_closed(self, timeout: float) -> bool:
        """Reads (and drops) data until the server closes the connection or timeout expires."""
        deadline = time.monotonic() + timeout
        while (left := deadline - time.monotonic()) > 0:
            self.sock.settimeout(left)
            try:
                if not self.sock.recv(4096):
                    return True
            except ConnectionResetError:
                return True
            except socket.timeout:
                return False
        return False

    def close(self) -> None:
        self.sock.close()


class Server:
    def __init__(self, proc: subprocess.Popen, port: int, log: Path):
        self.proc = proc
        self.port = port
        self.log = log

    def connect(self) -> Client:
        return Client(self.port)

    def log_text(self) -> str:
        return self.log.read_text()

    def wait_for_log(self, text: str, timeout: float = 5) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.log.exists() and text in self.log_text():
                return
            time.sleep(0.02)
        raise AssertionError(f"'{text}' not found in the server log")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def server(binary, tmp_path):
    """Starts a running server with the given extra arguments, stops it after the test."""
    procs = []

    def start(*args) -> Server:
        port = _free_port()
        log = tmp_path / f"server{len(procs)}.log"
        proc = subprocess.Popen(
            [str(binary), "--ip4", "127.0.0.1", "--port", str(port),
             "--log-file", str(log), *map(str, args)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        procs.append(proc)
        srv = Server(proc, port, log)
        srv.wait_for_log("listening on")
        return srv

    yield start

    for proc in procs:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=5)
