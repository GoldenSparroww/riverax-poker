"""Part 1: command-line arguments and the rooms file."""
import pytest


def test_help_exits_zero(run_server):
    r = run_server("--help")
    assert r.returncode == 0
    assert "--port" in r.stdout


def test_default_config(run_server):
    r = run_server("--check-config")
    assert r.returncode == 0
    assert "0.0.0.0:10000" in r.stdout
    assert "rooms: 1 (built-in defaults)" in r.stdout
    assert "configuration OK" in r.stdout


def test_custom_arguments_are_applied(run_server):
    r = run_server("--check-config", "--ip4", "127.0.0.1", "--port", "12345",
                   "--max-players", "8", "--turn-timeout", "2", "--seed", "7")
    assert r.returncode == 0
    assert "127.0.0.1:12345" in r.stdout
    assert "player limit: 8" in r.stdout
    assert "turn 2 s" in r.stdout
    assert "shuffle seed: 7" in r.stdout


@pytest.mark.parametrize("args", [
    ["--port", "0"],
    ["--port", "70000"],
    ["--port", "abc"],
    ["--port"],
    ["--ip4", "999.1.1.1"],
    ["--ip4", "localhost"],
    ["--max-players", "0"],
    ["--ping-interval", "10", "--silence-timeout", "10"],
    ["--unknown"],
])
def test_invalid_arguments_fail(run_server, args):
    r = run_server("--check-config", *args)
    assert r.returncode != 0
    assert "[ERROR]" in r.stderr


def test_rooms_file_is_loaded(run_server, tmp_path):
    f = tmp_path / "rooms.conf"
    f.write_text("# comment\n\n  \n  # indented comment\n2000 6 10 20\n  1000 2 5 10  \r\n")
    r = run_server("--check-config", "--rooms-file", f)
    assert r.returncode == 0
    assert "rooms: 2" in r.stdout
    assert "room 1: buy_in=2000 max_players=6 sb=10 bb=20" in r.stdout
    assert "room 2: buy_in=1000 max_players=2 sb=5 bb=10" in r.stdout


@pytest.mark.parametrize("content", [
    "",                       # no room
    "# comment only\n",
    "2000 6 10\n",            # missing number
    "2000 6 10 20 5\n",       # extra number
    "2000 six 10 20\n",       # not a number
    "0x7d0 6 10 20\n",        # not decimal
    "2000 1 10 20\n",         # max_players < MIN_ROOM_PLAYERS
    "2000 10 10 20\n",        # max_players > MAX_ROOM_PLAYERS
    "2000 6 20 20\n",         # sb >= bb
    "2000 6 0 20\n",          # sb < MIN_SB
    "1000 6 10 20\n",         # buy_in != BUY_IN_BB * bb
    "2000 6 10 20\nbad line\n",
])
def test_invalid_rooms_file_fails(run_server, tmp_path, content):
    f = tmp_path / "rooms.conf"
    f.write_text(content)
    r = run_server("--check-config", "--rooms-file", f)
    assert r.returncode != 0
    assert "[ERROR]" in r.stderr


def test_missing_rooms_file_fails(run_server, tmp_path):
    r = run_server("--check-config", "--rooms-file", tmp_path / "missing.conf")
    assert r.returncode != 0
    assert "cannot open rooms file" in r.stderr


def test_too_many_rooms_fails(run_server, tmp_path):
    f = tmp_path / "rooms.conf"
    f.write_text("2000 6 10 20\n" * 101)
    r = run_server("--check-config", "--rooms-file", f)
    assert r.returncode != 0
    assert "too many rooms" in r.stderr


def test_log_file_is_written(run_server, tmp_path):
    log = tmp_path / "server.log"
    r = run_server("--check-config", "--log-file", log)
    assert r.returncode == 0
    content = log.read_text()
    assert "configuration OK" in content
    assert "[INFO]" in content
