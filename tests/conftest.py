import os
import socket
import subprocess
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

# `make test-valgrind`: every server runs under valgrind, memory errors and leaks fail the test
VALGRIND = os.environ.get("VALGRIND") == "1"
VALGRIND_ERROR = 99  # exit code of valgrind when it found an error


def server_cmd(binary: Path, args, vg_log: Path) -> list:
    cmd = [str(binary), *map(str, args)]
    if VALGRIND:
        cmd = ["valgrind", "--leak-check=full", f"--error-exitcode={VALGRIND_ERROR}",
               f"--log-file={vg_log}", *cmd]
    return cmd


def check_valgrind(returncode: int, vg_log: Path) -> None:
    if VALGRIND and returncode == VALGRIND_ERROR:
        pytest.fail(f"valgrind found errors:\n{vg_log.read_text()}")


@pytest.fixture(scope="session")
def binary() -> Path:
    path = ROOT / "app" / "server" / "bin" / "riverax_server"
    assert path.exists(), f"{path} not found - run `make build` first"
    return path


@pytest.fixture
def run_server(binary, tmp_path):
    """Runs the server with the given arguments and waits for it to finish."""

    def run(*args, timeout=10):
        vg_log = tmp_path / "valgrind.log"
        result = subprocess.run(
            server_cmd(binary, args, vg_log),
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        check_valgrind(result.returncode, vg_log)
        return result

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

    def login(self, nick: str) -> Client:
        """Connects and logs in, the client is then in LOBBY_WAITING."""
        c = self.connect()
        c.send(f"PKR;NicknameMsg;{nick}\n".encode())
        assert c.recv_msg() == "PKR;NicknameOkMsg"
        return c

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
        vg_log = tmp_path / f"valgrind{len(procs)}.log"
        proc = subprocess.Popen(
            server_cmd(binary, ["--ip4", "127.0.0.1", "--port", port, "--log-file", log, *args], vg_log),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        procs.append((proc, vg_log))
        srv = Server(proc, port, log)
        srv.wait_for_log("listening on")
        return srv

    yield start

    for proc, vg_log in procs:
        if proc.poll() is None:
            proc.terminate()
        check_valgrind(proc.wait(timeout=10), vg_log)
