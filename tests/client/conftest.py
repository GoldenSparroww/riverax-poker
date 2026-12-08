import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CLIENT_DIR = ROOT / "app" / "client"

# client modules import each other by plain names (import protocol), as when run from its folder
sys.path.insert(0, str(CLIENT_DIR))


@pytest.fixture(scope="session")
def client_script() -> Path:
    path = ROOT / "app" / "client" / "main.py"
    assert path.exists(), f"{path} not found"
    return path


@pytest.fixture(scope="session")
def python() -> str:
    return sys.executable
