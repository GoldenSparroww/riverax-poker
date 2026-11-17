import subprocess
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
