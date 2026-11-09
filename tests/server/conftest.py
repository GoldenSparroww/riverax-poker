import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="session")
def binary() -> Path:
    name = "riverax_server.exe" if sys.platform == "win32" else "riverax_server"
    path = ROOT / "app" / "server" / "bin" / name
    assert path.exists(), f"{path} not found - run `make build` first"
    return path
