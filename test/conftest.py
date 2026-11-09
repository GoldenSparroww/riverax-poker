import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session")
def binary() -> Path:
    name = "riverax_server.exe" if sys.platform == "win32" else "riverax_server"
    path = ROOT / "bin" / name
    assert path.exists(), f"{path} not found - run `make build` first"
    return path
